from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import bindparam
from sqlalchemy import create_engine
from sqlalchemy import text


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_ROOT / ".env")
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from risk_skills import province_router
from risk_skills.ens_weather_feature import get_last_table as get_shared_ens_weather_table
from risk_skills.ens_weather_feature import load_ens_weather_features
from risk_skills.risk_query_skill import all_day_hours, display_timepoint, normalize_date, normalize_hour


NINGXIA_ENS_AREA_CODE = "30"
NINGXIA_CITY_CODES = ("640000", "640100", "640200", "640300", "640400", "640500")
ENS_FEATURE_PREFIXES = {
    "ws200m": "weather_wind_speed",
    "ssrd": "shortwave_radiation",
    "tp": "precipitation",
}
ENS_TABLES = (
    "weather_feature_ec_ens15_12_part",
    "weather_feature_ec_ens15_00_part",
    "weather_feature_ec_ens_00_part",
)
ENS15_4_TABLE = "weather_feature_ec_ens15_4"
ENS15_4_METRIC_CASE = """
    CASE
      WHEN wf.description LIKE '%new_ws200%' THEN 'weather_wind_speed'
      WHEN wf.description LIKE '%ssrd%' THEN 'shortwave_radiation'
      WHEN wf.description LIKE '%tp%' THEN 'precipitation'
      ELSE ''
    END
"""
ENS15_4_FEATURE_FILTER = """
    wf.source_type = 6
    AND wf.class_name = 'ens15'
    AND wf.deleted = 0
    AND (
      (wf.detail_name LIKE '风速_平均_200米_省内_%' AND wf.description LIKE '%new_ws200%')
      OR (wf.detail_name LIKE '地表短波辐射_平均_10米_省内_%' AND wf.description LIKE '%ssrd%')
      OR (wf.detail_name LIKE '地表总降水_平均_x米_省内_%' AND wf.description LIKE '%tp%')
    )
"""
_WEATHER_ENGINE = None


def _is_shandong(province: str) -> bool:
    return str(province or "").strip() in {"山东", "山东省"}


def _is_hebei_south(province: str) -> bool:
    return str(province or "").strip() in {"河北南网", "河北", "河北省", "冀南"}


def _is_gansu(province: str) -> bool:
    return str(province or "").strip() in {"甘肃", "甘肃省"}


def _is_xinjiang(province: str) -> bool:
    return str(province or "").strip() in {"新疆", "新疆维吾尔自治区"}


def _market_engine(province: str):
    return province_router.get_adapter(province).get_engine()


def _weather_engine():
    global _WEATHER_ENGINE
    if _WEATHER_ENGINE is not None:
        return _WEATHER_ENGINE
    uri = os.getenv("WEATHER_DB_URI")
    if not uri:
        host = os.getenv("WEATHER_DB_HOST")
        user = os.getenv("WEATHER_DB_USER")
        password = os.getenv("WEATHER_DB_PASSWORD")
        database = os.getenv("WEATHER_DB_NAME")
        port = os.getenv("WEATHER_DB_PORT", "3306")
        timeout = os.getenv("WEATHER_DB_CONNECT_TIMEOUT", "10")
        if not all([host, user, password, database]):
            return None
        uri = (
            f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
            f"?charset=utf8mb4&connect_timeout={timeout}"
        )
    _WEATHER_ENGINE = create_engine(uri, pool_pre_ping=True, pool_recycle=300, future=True)
    return _WEATHER_ENGINE


@lru_cache(maxsize=1)
def _ens15_4_mapping() -> tuple[int, dict[int, str]]:
    engine = _weather_engine()
    if engine is None:
        raise RuntimeError("ENS 气象数据库未配置")
    metric_case = ENS15_4_METRIC_CASE.replace("wf.", "")
    feature_filter = ENS15_4_FEATURE_FILTER.replace("wf.", "")
    with engine.connect() as conn:
        province_row = conn.execute(
            text(
                """
                SELECT id
                FROM province
                WHERE deleted = 0
                  AND (province LIKE '%宁夏%' OR province_code = '64')
                ORDER BY id
                LIMIT 1
                """
            )
        ).mappings().first()
        if not province_row:
            raise RuntimeError("province 表未找到宁夏 province_id")
        feature_rows = conn.execute(
            text(
                f"""
                SELECT id, {metric_case} AS metric
                FROM weather_feature
                WHERE {feature_filter}
                HAVING metric <> ''
                """
            )
        ).mappings().all()
    mapping = {int(row["id"]): str(row["metric"]) for row in feature_rows}
    if not mapping:
        raise RuntimeError("weather_feature 表未找到 ENS15 风速/短波辐射/降水 feature_id")
    return int(province_row["id"]), mapping


def _time_to_hour_expr(column: str) -> str:
    return f"""
        CASE
          WHEN {column} = '24:00' THEN 24
          WHEN LOCATE(':', {column}) > 0 THEN CAST(SUBSTRING_INDEX({column}, ':', 1) AS UNSIGNED)
          ELSE CAST({column} AS UNSIGNED)
        END
    """


def _time_96_to_hour_expr(column: str) -> str:
    return f"""
        CASE
          WHEN {column} = '24:00' THEN 24
          WHEN LOCATE(':', {column}) > 0
               AND CAST(SUBSTRING_INDEX({column}, ':', -1) AS UNSIGNED) = 0
            THEN
              CASE
                WHEN CAST(SUBSTRING_INDEX({column}, ':', 1) AS UNSIGNED) = 0 THEN 24
                ELSE CAST(SUBSTRING_INDEX({column}, ':', 1) AS UNSIGNED)
              END
          WHEN LOCATE(':', {column}) > 0
            THEN LEAST(CAST(SUBSTRING_INDEX({column}, ':', 1) AS UNSIGNED) + 1, 24)
          ELSE CAST({column} AS UNSIGNED)
        END
    """


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _weather_timepoint(value: Any) -> str:
    text_value = str(value)
    hour = int(text_value.split(":", 1)[0]) if ":" in text_value else int(float(text_value))
    return "00:00" if hour == 0 or hour == 24 else f"{hour:02d}:00"


def _merge_by_timepoint(base: dict[str, dict[str, Any]], rows: list[dict[str, Any]], source: str) -> None:
    for row in rows:
        if row.get("timepoint"):
            timepoint = str(row["timepoint"])
        else:
            hour = int(row.get("hour") or 0)
            if hour not in set(all_day_hours()):
                continue
            timepoint = display_timepoint(hour)
        target = base.setdefault(timepoint, {"timepoint": timepoint})
        for key, value in row.items():
            if key in {"hour", "timepoint"}:
                continue
            target[key] = _float_or_none(value)
        sources = target.setdefault("data_sources", [])
        if source not in sources:
            sources.append(source)


def _load_supply_rows(conn, target_date: str, province: str) -> list[dict[str, Any]]:
    if _is_shandong(province):
        return _load_shandong_supply_rows(conn, target_date)
    if _is_hebei_south(province):
        return _load_hebei_south_supply_rows(conn, target_date)
    if _is_gansu(province):
        return _load_gansu_supply_rows(conn, target_date)
    if _is_xinjiang(province):
        return _load_xinjiang_supply_rows(target_date)
    sql = text(
        f"""
        SELECT
          {_time_to_hour_expr('time_period')} AS hour,
          AVG(load_power_dayahead) AS load_forecast_mw,
          AVG(ne_power_dayahead) AS new_energy_forecast_mw,
          AVG(interchange_forecast_power_dayahead) AS interchange_forecast_mw,
          AVG(nonmarket_genunit_power_dayahead) AS nonmarket_genunit_mw,
          AVG(hydro_pumpedstorage_power_dayahead) AS hydro_pumpedstorage_mw,
          AVG(
            load_power_dayahead
            - ne_power_dayahead
            + interchange_forecast_power_dayahead
            - nonmarket_genunit_power_dayahead
            - hydro_pumpedstorage_power_dayahead
          ) AS bidding_space_mw
        FROM t_pub_bidding_space_dayahead
        WHERE target_date = :target_date
          AND province = :province
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in conn.execute(sql, {"target_date": target_date, "province": province}).mappings().all()]


def _load_shandong_supply_rows(conn, target_date: str) -> list[dict[str, Any]]:
    sql = text(
        f"""
        WITH load_info AS (
          SELECT
            {_time_96_to_hour_expr('time_96')} AS hour,
            AVG(CASE WHEN type = '全网负荷' THEN value END) AS whole_load_mw,
            AVG(CASE WHEN type = '直调负荷' THEN value END) AS direct_load_mw,
            AVG(CASE WHEN type = '联络线' THEN value END) AS tie_line_mw,
            AVG(CASE WHEN type = '地方电厂' THEN value END) AS local_plant_mw,
            AVG(CASE WHEN type = '风电' THEN value END) AS wind_dayahead_mw,
            AVG(CASE WHEN type = '光伏' THEN value END) AS photovoltaic_dayahead_mw
          FROM t_public_load_dayahead_info
          WHERE date = :target_date
            AND deleted = 0
            AND type IN ('全网负荷', '直调负荷', '联络线', '地方电厂', '风电', '光伏')
          GROUP BY hour
          HAVING hour BETWEEN 1 AND 24
        ),
        new_energy AS (
          SELECT
            {_time_96_to_hour_expr('time_period')} AS hour,
            AVG(wind_power_total_output_foreast) AS wind_forecast_mw,
            AVG(central_photovoltaic_total_output_forecast) AS photovoltaic_forecast_mw,
            AVG(distribute_photovoltaic_total_output_forecast) AS distributed_pv_mw
          FROM n_pub_newablegen_total_output_forecast_day
          WHERE target_date = :target_date
          GROUP BY hour
          HAVING hour BETWEEN 1 AND 24
        ),
        hours AS (
          SELECT hour FROM load_info
          UNION
          SELECT hour FROM new_energy
        )
        SELECT
          h.hour,
          l.whole_load_mw,
          l.direct_load_mw,
          l.tie_line_mw,
          l.local_plant_mw,
          COALESCE(n.wind_forecast_mw, l.wind_dayahead_mw) AS wind_power_forecast_mw,
          COALESCE(n.photovoltaic_forecast_mw, l.photovoltaic_dayahead_mw) AS photovoltaic_power_forecast_mw,
          COALESCE(n.distributed_pv_mw, 0) AS distributed_pv_mw
        FROM hours h
        LEFT JOIN load_info l ON l.hour = h.hour
        LEFT JOIN new_energy n ON n.hour = h.hour
        ORDER BY h.hour
        """
    )
    rows = []
    for row in conn.execute(sql, {"target_date": target_date}).mappings().all():
        item = dict(row)
        load = item.get("whole_load_mw") if item.get("whole_load_mw") is not None else item.get("direct_load_mw")
        tie_line = item.get("tie_line_mw") or 0
        local_plant = item.get("local_plant_mw") or 0
        wind = item.get("wind_power_forecast_mw") or 0
        photovoltaic = item.get("photovoltaic_power_forecast_mw") or 0
        distributed_pv = item.get("distributed_pv_mw") or 0
        item["load_forecast_mw"] = load
        item["interchange_forecast_mw"] = tie_line
        item["new_energy_forecast_mw"] = wind + photovoltaic + distributed_pv
        item["bidding_space_mw"] = None if load is None else load - tie_line - local_plant - wind - photovoltaic - distributed_pv
        item["data_note"] = "山东报告供需使用 t_public_load_dayahead_info 与 n_pub_newablegen_total_output_forecast_day，分布式光伏缺失时按0处理"
        rows.append(item)
    return rows


def _load_gansu_research_rows(
    conn,
    *,
    table_name: str,
    alg_id: int,
    forecast_type: int,
    target_date: str,
    out_key: str,
    scale: float = 1.0,
) -> list[dict[str, Any]]:
    sql = text(
        f"""
        SELECT
          {_time_96_to_hour_expr('t.time_96')} AS hour,
          AVG(t.value) * :scale AS {out_key}
        FROM {table_name} t
        JOIN (
          SELECT info_date, time_96, MAX(forecast_date) AS forecast_date
          FROM {table_name}
          WHERE province_id = 28
            AND alg_id = :alg_id
            AND forecast_type = :forecast_type
            AND info_date = :target_date
            AND forecast_date <= info_date
            AND deleted = 0
          GROUP BY info_date, time_96
        ) latest
          ON latest.info_date = t.info_date
         AND latest.time_96 = t.time_96
         AND latest.forecast_date = t.forecast_date
        WHERE t.province_id = 28
          AND t.alg_id = :alg_id
          AND t.forecast_type = :forecast_type
          AND t.info_date = :target_date
          AND t.deleted = 0
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [
        dict(row)
        for row in conn.execute(
            sql,
            {
                "alg_id": alg_id,
                "forecast_type": forecast_type,
                "target_date": target_date,
                "scale": scale,
            },
        )
        .mappings()
        .all()
    ]


def _load_gansu_load_rows(conn, target_date: str) -> list[dict[str, Any]]:
    sql = text(
        f"""
        SELECT
          {_time_96_to_hour_expr('time_part')} AS hour,
          AVG(prov_load_dayahead) AS load_forecast_mw
        FROM t_pub_week_system_load_forecast
        WHERE target_date = :target_date
          AND forecast_date = (
            SELECT MAX(forecast_date)
            FROM t_pub_week_system_load_forecast
            WHERE target_date = :target_date
              AND forecast_date <= target_date
          )
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in conn.execute(sql, {"target_date": target_date}).mappings().all()]


def _load_gansu_tieline_rows(conn, target_date: str) -> list[dict[str, Any]]:
    sql = text(
        f"""
        SELECT
          {_time_96_to_hour_expr('info_time')} AS hour,
          SUM(power) AS interchange_forecast_mw
        FROM t_public_interface_transmission_power_forecast
        WHERE info_date = :target_date
          AND deleted = '0'
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in conn.execute(sql, {"target_date": target_date}).mappings().all()]


def _load_gansu_supply_rows(market_conn, target_date: str) -> list[dict[str, Any]]:
    adapter = province_router.get_adapter("甘肃")
    research_engine = adapter.get_research_engine()
    with research_engine.connect() as research_conn:
        factor_rows = [
            _load_gansu_research_rows(
                research_conn,
                table_name="forecast_load_forecast_quarterly",
                alg_id=432,
                forecast_type=2,
                target_date=target_date,
                out_key="bidding_space_mw",
            ),
            _load_gansu_research_rows(
                research_conn,
                table_name="forecast_power_forecast_quarterly",
                alg_id=259,
                forecast_type=1,
                target_date=target_date,
                out_key="wind_power_forecast_mw",
                scale=0.001,
            ),
            _load_gansu_research_rows(
                research_conn,
                table_name="forecast_power_forecast_quarterly",
                alg_id=263,
                forecast_type=2,
                target_date=target_date,
                out_key="photovoltaic_power_forecast_mw",
                scale=0.001,
            ),
        ]
    factor_rows.extend([_load_gansu_load_rows(market_conn, target_date), _load_gansu_tieline_rows(market_conn, target_date)])

    by_hour: dict[int, dict[str, Any]] = {}
    for rows in factor_rows:
        _merge_hour_rows(by_hour, rows)

    output = []
    for hour in sorted(by_hour):
        item = by_hour[hour]
        wind = item.get("wind_power_forecast_mw") or 0
        photovoltaic = item.get("photovoltaic_power_forecast_mw") or 0
        item["new_energy_forecast_mw"] = wind + photovoltaic
        item["data_note"] = (
            "甘肃报告供需使用 db_research 野马泉竞价空间预测；"
            "竞价空间口径=负荷+联络线-水电-新能源，风电/光伏按甘风前/甘光前算法读取"
        )
        output.append(item)
    return output


def _load_xinjiang_supply_rows(target_date: str) -> list[dict[str, Any]]:
    adapter = province_router.get_adapter("新疆")
    rows = adapter.report_supply_rows(target_date)
    for item in rows:
        item["data_note"] = "新疆供需使用 db_xj 日前边界条件；竞价空间=省内负荷-非市场机组-外送电-新能源"
    return rows


def _load_hebei_forecast_rows(
    conn,
    *,
    table_name: str,
    alg_id: int,
    forecast_type: int,
    target_date: str,
    out_key: str,
    scale: float = 1.0,
) -> list[dict[str, Any]]:
    sql = text(
        f"""
        SELECT
          {_time_96_to_hour_expr('t.time_96')} AS hour,
          AVG(t.value) * :scale AS {out_key}
        FROM {table_name} t
        JOIN (
          SELECT info_date, time_96, MAX(forecast_date) AS forecast_date
          FROM {table_name}
          WHERE province_id = 130
            AND alg_id = :alg_id
            AND forecast_type = :forecast_type
            AND info_date = :target_date
            AND forecast_date <= info_date
            AND deleted = 0
          GROUP BY info_date, time_96
        ) latest
          ON latest.info_date = t.info_date
         AND latest.time_96 = t.time_96
         AND latest.forecast_date = t.forecast_date
        WHERE t.province_id = 130
          AND t.alg_id = :alg_id
          AND t.forecast_type = :forecast_type
          AND t.info_date = :target_date
          AND t.deleted = 0
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [
        dict(row)
        for row in conn.execute(
            sql,
            {
                "alg_id": alg_id,
                "forecast_type": forecast_type,
                "target_date": target_date,
                "scale": scale,
            },
        )
        .mappings()
        .all()
    ]


def _load_hebei_nonmarket_rows(market_conn, research_conn, target_date: str) -> list[dict[str, Any]]:
    rows = _load_hebei_forecast_rows(
        research_conn,
        table_name="forecast_power_forecast_quarterly",
        alg_id=715,
        forecast_type=8,
        target_date=target_date,
        out_key="nonmarket_genunit_mw",
    )
    if rows:
        return rows
    sql = text(
        f"""
        SELECT
          {_time_96_to_hour_expr('timeperiod')} AS hour,
          AVG(energy) AS nonmarket_genunit_mw
        FROM t_pub_nonmarket_genunit_output_dayahead
        WHERE target_date = :target_date
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in market_conn.execute(sql, {"target_date": target_date}).mappings().all()]


def _merge_hour_rows(target: dict[int, dict[str, Any]], rows: list[dict[str, Any]]) -> None:
    for row in rows:
        hour = int(row.get("hour") or 0)
        if hour not in set(all_day_hours()):
            continue
        item = target.setdefault(hour, {"hour": hour})
        for key, value in row.items():
            if key != "hour":
                item[key] = value


def _load_hebei_south_supply_rows(market_conn, target_date: str) -> list[dict[str, Any]]:
    adapter = province_router.get_adapter("河北南网")
    research_engine = adapter.get_research_engine()
    with research_engine.connect() as research_conn:
        factor_rows = [
            _load_hebei_forecast_rows(
                research_conn,
                table_name="forecast_load_forecast_quarterly",
                alg_id=652,
                forecast_type=1,
                target_date=target_date,
                out_key="load_forecast_mw",
            ),
            _load_hebei_forecast_rows(
                research_conn,
                table_name="forecast_power_forecast_quarterly",
                alg_id=650,
                forecast_type=1,
                target_date=target_date,
                out_key="wind_power_forecast_mw",
                scale=0.001,
            ),
            _load_hebei_forecast_rows(
                research_conn,
                table_name="forecast_power_forecast_quarterly",
                alg_id=651,
                forecast_type=2,
                target_date=target_date,
                out_key="photovoltaic_power_forecast_mw",
                scale=0.001,
            ),
            _load_hebei_forecast_rows(
                research_conn,
                table_name="forecast_power_forecast_quarterly",
                alg_id=673,
                forecast_type=4,
                target_date=target_date,
                out_key="interchange_forecast_mw",
            ),
            _load_hebei_nonmarket_rows(market_conn, research_conn, target_date),
        ]

    by_hour: dict[int, dict[str, Any]] = {}
    for rows in factor_rows:
        _merge_hour_rows(by_hour, rows)

    output = []
    for hour in sorted(by_hour):
        item = by_hour[hour]
        load = item.get("load_forecast_mw")
        wind = item.get("wind_power_forecast_mw") or 0
        photovoltaic = item.get("photovoltaic_power_forecast_mw") or 0
        tieline = item.get("interchange_forecast_mw") or 0
        nonmarket = item.get("nonmarket_genunit_mw") or 0
        item["new_energy_forecast_mw"] = wind + photovoltaic
        item["bidding_space_mw"] = None if load is None else load - wind - photovoltaic - tieline - nonmarket
        item["data_note"] = "河北南网报告供需使用 db_research 预测表；竞价空间=全网负荷预测-新能源预测-联络线预测-非市场机组预测"
        output.append(item)
    return output


def _load_weather_rows(conn, target_date: str, province: str) -> list[dict[str, Any]]:
    if _is_shandong(province) or _is_hebei_south(province) or _is_gansu(province) or _is_xinjiang(province):
        return []
    sql = text(
        f"""
        SELECT
          {_time_to_hour_expr('time_period')} AS hour,
          AVG(wind_speed) AS weather_wind_speed,
          AVG(solar_radiation) AS shortwave_radiation
        FROM t_pub_weather_info
        WHERE target_date = :target_date
          AND province = :province
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in conn.execute(sql, {"target_date": target_date, "province": province}).mappings().all()]


def _ens_feature_codes() -> tuple[str, ...]:
    return tuple(
        f"{prefix}_{NINGXIA_ENS_AREA_CODE}_{city_code}_mean"
        for prefix in ENS_FEATURE_PREFIXES
        for city_code in NINGXIA_CITY_CODES
    )


def _load_ens_weather_rows(target_date: str, province: str) -> tuple[list[dict[str, Any]], str]:
    try:
        frame = load_ens_weather_features(target_date, target_date, province=province)
    except Exception:  # noqa: BLE001
        frame = None
    if frame is not None and not frame.empty:
        rows = []
        for _, row in frame.iterrows():
            rows.append(
                {
                    "timepoint": display_timepoint(int(row["hour"])),
                    "weather_wind_speed": _float_or_none(row.get("ens_weather_wind_speed")),
                    "shortwave_radiation": _float_or_none(row.get("ens_shortwave_radiation")),
                    "precipitation": _float_or_none(row.get("ens_precipitation")),
                }
            )
        return rows, get_shared_ens_weather_table()

    engine = _weather_engine()
    if engine is None or _is_shandong(province) or _is_hebei_south(province) or _is_gansu(province) or _is_xinjiang(province):
        return [], ""
    codes = _ens_feature_codes()
    metric_case = " ".join(
        f"WHEN feature_code LIKE '{prefix}_%' THEN '{metric}'"
        for prefix, metric in ENS_FEATURE_PREFIXES.items()
    )
    with engine.connect() as conn:
        conn.execute(text("SET SESSION MAX_EXECUTION_TIME=5000"))
        try:
            ens15_4_province_id, ens15_4_feature_mapping = _ens15_4_mapping()
        except Exception:  # noqa: BLE001
            ens15_4_province_id, ens15_4_feature_mapping = 0, {}
        ens15_4_feature_ids = tuple(ens15_4_feature_mapping.keys())
        ens15_4_sql = text(
            f"""
            SELECT
              e.time_24,
              e.feature_id,
              AVG(e.value) AS value
            FROM {ENS15_4_TABLE} e
            JOIN (
              SELECT e2.info_date, e2.province_id, MAX(e2.forecast_date) AS forecast_date
              FROM {ENS15_4_TABLE} e2
              WHERE e2.info_date = :target_date
                AND e2.deleted = 0
                AND e2.forecast_date <= e2.info_date
                AND e2.province_id = :province_id
                AND e2.feature_id IN :feature_ids
              GROUP BY e2.info_date, e2.province_id
            ) latest
              ON latest.info_date = e.info_date
             AND latest.province_id = e.province_id
             AND latest.forecast_date = e.forecast_date
            WHERE e.info_date = :target_date
              AND e.deleted = 0
              AND e.province_id = :province_id
              AND e.feature_id IN :feature_ids
            GROUP BY e.time_24, e.feature_id
            ORDER BY e.time_24, e.feature_id
            """
        ).bindparams(bindparam("feature_ids", expanding=True))
        rows = []
        if ens15_4_feature_ids:
            rows = conn.execute(
                ens15_4_sql,
                {
                    "target_date": target_date,
                    "province_id": ens15_4_province_id,
                    "feature_ids": ens15_4_feature_ids,
                },
            ).mappings().all()
        if rows:
            by_timepoint: dict[str, dict[str, Any]] = {}
            for row in rows:
                timepoint = _weather_timepoint(row["time_24"])
                metric = ens15_4_feature_mapping.get(int(row["feature_id"]), "")
                if not metric:
                    continue
                by_timepoint.setdefault(timepoint, {"timepoint": timepoint})[metric] = _convert_ens_value(metric, row["value"])
            return list(by_timepoint.values()), ENS15_4_TABLE

        for table in ENS_TABLES:
            sql = text(
                f"""
                SELECT
                  time_24,
                  CASE {metric_case} ELSE '' END AS metric,
                  AVG(value) AS value
                FROM {table}
                WHERE info_date = :target_date
                  AND forecast_date = (
                    SELECT MAX(forecast_date)
                    FROM {table}
                    WHERE info_date = :target_date
                      AND forecast_date <= :target_date
                      AND feature_code IN :codes
                  )
                  AND feature_code IN :codes
                GROUP BY time_24, metric
                HAVING metric <> ''
                ORDER BY time_24, metric
                """
            )
            rows = conn.execute(sql, {"target_date": target_date, "codes": codes}).mappings().all()
            if not rows:
                continue
            by_timepoint: dict[str, dict[str, Any]] = {}
            for row in rows:
                timepoint = _weather_timepoint(row["time_24"])
                metric = str(row["metric"])
                by_timepoint.setdefault(timepoint, {"timepoint": timepoint})[metric] = _convert_ens_value(metric, row["value"])
            return list(by_timepoint.values()), table
    return [], ""


def _convert_ens_value(metric: str, value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if metric == "precipitation" and 0 <= number < 1:
        return round(number * 1000, 3)
    return round(number, 3)


def _load_wind_rows(conn, target_date: str) -> list[dict[str, Any]]:
    sql = text(
        f"""
        SELECT
          {_time_to_hour_expr('time_part')} AS hour,
          AVG(unit_power) AS wind_power_forecast_mw
        FROM n_pub_wind_power_total_output_forecast_day
        WHERE target_date = :target_date
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in conn.execute(sql, {"target_date": target_date}).mappings().all()]


def _load_photovoltaic_rows(conn, target_date: str) -> list[dict[str, Any]]:
    sql = text(
        f"""
        SELECT
          {_time_to_hour_expr('time_part')} AS hour,
          AVG(unit_power) AS photovoltaic_power_forecast_mw
        FROM n_pub_photovoltaic_total_output_forecast_day
        WHERE target_date = :target_date
        GROUP BY hour
        HAVING hour BETWEEN 1 AND 24
        ORDER BY hour
        """
    )
    return [dict(row) for row in conn.execute(sql, {"target_date": target_date}).mappings().all()]


def _select_timepoints(timepoint: str | None, selected_timepoint: str | None) -> list[str]:
    if selected_timepoint:
        return [selected_timepoint]
    normalized_hour = normalize_hour(timepoint or "all")
    if normalized_hour is None:
        return [display_timepoint(hour) for hour in all_day_hours()]
    return [display_timepoint(normalized_hour)]


def _daily_summary(factors: dict[str, dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    fields = [
        "bidding_space_mw",
        "load_forecast_mw",
        "new_energy_forecast_mw",
        "interchange_forecast_mw",
        "wind_power_forecast_mw",
        "photovoltaic_power_forecast_mw",
        "weather_wind_speed",
        "shortwave_radiation",
        "precipitation",
    ]
    for field in fields:
        values = [item.get(field) for item in factors.values() if item.get(field) is not None]
        if values:
            summary[f"{field}_avg"] = round(sum(values) / len(values), 3)
            summary[f"{field}_max"] = round(max(values), 3)
            summary[f"{field}_min"] = round(min(values), 3)
    return summary


def _report_data_quality(
    province: str,
    selected_timepoints: list[str],
    factors: dict[str, dict[str, Any]],
    availability: dict[str, str],
) -> dict[str, Any]:
    selected_slots = [factors.get(timepoint, {"timepoint": timepoint, "data_sources": []}) for timepoint in selected_timepoints]
    missing_slots = [
        str(item.get("timepoint"))
        for item in selected_slots
        if not item.get("data_sources")
    ]
    warnings: list[str] = []
    mismatches: list[str] = []
    if missing_slots:
        warnings.append(f"以下时点边界条件暂未完整返回：{'、'.join(missing_slots[:8])}")

    source_provinces = {
        "weather_source_province": province if availability.get("ens_weather") == "available" or availability.get("weather") == "available" else "",
        "bidding_space_source_province": province if availability.get("supply") == "available" else "",
        "renewable_source_province": province if availability.get("wind_power") == "available" or availability.get("photovoltaic_power") == "available" else "",
        "load_source_province": province if availability.get("supply") == "available" else "",
    }
    for key, value in source_provinces.items():
        if value and value != province:
            mismatches.append(f"{key}={value}，与选择省份{province}不一致")

    status = "error" if mismatches else "warning" if warnings else "ok"
    return {
        "status": status,
        "selected_province": province,
        "report_province": province,
        **source_provinces,
        "slot_count": len([item for item in selected_slots if item.get("data_sources")]),
        "missing_slots": missing_slots,
        "warnings": warnings,
        "mismatches": mismatches,
    }


def load_report_context(params: dict[str, Any]) -> dict[str, Any]:
    province = params.get("province") or "宁夏"
    target_date = normalize_date(params.get("target_date"))
    timepoint = params.get("timepoint") or "all"
    selected_timepoint = params.get("selected_timepoint")
    selected_timepoints = _select_timepoints(timepoint, selected_timepoint)

    factors: dict[str, dict[str, Any]] = {
        display_timepoint(hour): {"timepoint": display_timepoint(hour), "data_sources": []}
        for hour in all_day_hours()
    }
    availability = {
        "supply": "missing",
        "weather": "missing",
        "ens_weather": "missing",
        "wind_power": "missing",
        "photovoltaic_power": "missing",
    }

    engine = _market_engine(province)
    with engine.connect() as conn:
        supply_rows = _load_supply_rows(conn, target_date, province)
        weather_rows = _load_weather_rows(conn, target_date, province)
        wind_rows = [] if _is_shandong(province) or _is_hebei_south(province) or _is_gansu(province) or _is_xinjiang(province) else _load_wind_rows(conn, target_date)
        photovoltaic_rows = [] if _is_shandong(province) or _is_hebei_south(province) or _is_gansu(province) or _is_xinjiang(province) else _load_photovoltaic_rows(conn, target_date)
    ens_weather_rows, ens_weather_source = _load_ens_weather_rows(target_date, province)

    if supply_rows:
        availability["supply"] = "available"
        supply_source = "t_public_load_actual_info" if _is_shandong(province) else "t_pub_bidding_space_dayahead"
        if _is_hebei_south(province):
            supply_source = "db_research.forecast_load_forecast_quarterly / forecast_power_forecast_quarterly"
        if _is_gansu(province):
            supply_source = "db_research.forecast_load_forecast_quarterly / forecast_power_forecast_quarterly"
        if _is_xinjiang(province):
            supply_source = "db_xj 日前边界条件表"
        _merge_by_timepoint(factors, supply_rows, supply_source)
        if _is_shandong(province) or _is_hebei_south(province) or _is_gansu(province) or _is_xinjiang(province):
            availability["wind_power"] = "available"
            availability["photovoltaic_power"] = "available"
    if weather_rows:
        availability["weather"] = "available"
        _merge_by_timepoint(factors, weather_rows, "t_pub_weather_info")
    if ens_weather_rows:
        availability["ens_weather"] = "available"
        _merge_by_timepoint(factors, ens_weather_rows, ens_weather_source)
    if wind_rows:
        availability["wind_power"] = "available"
        _merge_by_timepoint(factors, wind_rows, "n_pub_wind_power_total_output_forecast_day")
    if photovoltaic_rows:
        availability["photovoltaic_power"] = "available"
        _merge_by_timepoint(factors, photovoltaic_rows, "n_pub_photovoltaic_total_output_forecast_day")

    selected_factors = [factors.get(item, {"timepoint": item, "data_sources": []}) for item in selected_timepoints]
    data_quality = _report_data_quality(province, selected_timepoints, factors, availability)
    return {
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "selected_timepoint": selected_timepoint,
        "factors_by_timepoint": factors,
        "selected_factors": selected_factors,
        "daily_summary": _daily_summary(factors),
        "availability": availability,
        "data_quality": data_quality,
    }
