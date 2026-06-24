from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import bindparam, create_engine, text


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / "backend" / ".env")

ENS_TABLES = (
    "weather_feature_ec_ens15_12_part",
    "weather_feature_ec_ens15_00_part",
    "weather_feature_ec_ens_00_part",
)
ENS15_4_TABLE = "weather_feature_ec_ens15_4"

NINGXIA_ENS_AREA_CODE = "30"
NINGXIA_CITY_CODES = (
    "640000",  # 宁夏
    "640100",  # 银川
    "640200",  # 石嘴山
    "640300",  # 吴忠
    "640400",  # 固原
    "640500",  # 中卫
)

ENS_FEATURE_PREFIXES = {
    "ens_weather_wind_speed": "ws200m",
    "ens_shortwave_radiation": "ssrd",
    "ens_precipitation": "tp",
}

ENS_WEATHER_COLUMNS = tuple(ENS_FEATURE_PREFIXES.keys())

ENS_WEATHER_SCALES = {
    "ens_weather_wind_speed": 2.0,
    "ens_shortwave_radiation": 180.0,
    "ens_precipitation": 3.0,
}

ENS15_4_METRIC_CASE = """
    CASE
      WHEN wf.description LIKE '%new_ws100%' THEN 'ens_weather_wind_speed'
      WHEN wf.description LIKE '%new_ws200%' THEN 'ens_weather_wind_speed'
      WHEN wf.description LIKE '%ssrd%' THEN 'ens_shortwave_radiation'
      WHEN wf.description LIKE '%tp%' THEN 'ens_precipitation'
      ELSE ''
    END
"""

_WEATHER_ENGINE = None
_LAST_ERROR = ""
_LAST_TABLE = ""
_RANGE_CACHE: list[tuple[str, int | None, pd.Timestamp, pd.Timestamp, pd.DataFrame]] = []


def get_last_error() -> str:
    return _LAST_ERROR


def get_last_table() -> str:
    return _LAST_TABLE


def _set_error(message: str) -> None:
    global _LAST_ERROR
    _LAST_ERROR = message


def _set_table(table: str) -> None:
    global _LAST_TABLE
    _LAST_TABLE = table


def _weather_uri() -> str:
    host = os.getenv("WEATHER_DB_HOST")
    port = os.getenv("WEATHER_DB_PORT", "3306")
    user = os.getenv("WEATHER_DB_USER")
    password = os.getenv("WEATHER_DB_PASS") or os.getenv("WEATHER_DB_PASSWORD")
    db = os.getenv("WEATHER_DB_NAME") or os.getenv("WEATHER_DB_DB")
    charset = os.getenv("WEATHER_DB_CHARSET", "utf8mb4")
    timeout = os.getenv("WEATHER_DB_CONNECT_TIMEOUT", "10")
    if not all([host, user, password, db]):
        raise RuntimeError("ENS 气象数据库环境变量不完整")
    return (
        f"mysql+pymysql://{user}:{password}@{host}:{port}/{db}"
        f"?charset={charset}&connect_timeout={timeout}"
    )


def _get_weather_engine():
    global _WEATHER_ENGINE
    if _WEATHER_ENGINE is None:
        _WEATHER_ENGINE = create_engine(_weather_uri(), pool_pre_ping=True, pool_recycle=300, future=True)
    return _WEATHER_ENGINE


def _wind_height_for_province(province: str) -> tuple[str, str]:
    province_text = str(province or "宁夏").strip()
    if province_text in {"山东", "山东省"}:
        return "100", "new_ws100"
    if province_text in {"河北南网", "河北", "河北省", "冀南"}:
        return "100", "new_ws100"
    if province_text in {"甘肃", "甘肃省"}:
        return "100", "new_ws100"
    if province_text in {"新疆", "新疆维吾尔自治区"}:
        return "100", "new_ws100"
    return "200", "new_ws200"


def _ens15_4_feature_filter(province: str) -> str:
    wind_height, wind_var = _wind_height_for_province(province)
    return f"""
        source_type = 6
        AND class_name = 'ens15'
        AND deleted = 0
        AND (
          (detail_name LIKE '风速_平均_{wind_height}米_省内_%' AND description LIKE '%{wind_var}%')
          OR (detail_name LIKE '地表短波辐射_平均_10米_省内_%' AND description LIKE '%ssrd%')
          OR (detail_name LIKE '地表总降水_平均_x米_省内_%' AND description LIKE '%tp%')
        )
    """


@lru_cache(maxsize=8)
def _ens15_4_mapping(province: str = "宁夏") -> tuple[int, dict[int, str]]:
    metric_case = ENS15_4_METRIC_CASE.replace("wf.", "")
    feature_filter = _ens15_4_feature_filter(province)
    province_text = str(province or "宁夏").strip()
    province_code_map = {
        "宁夏": "64",
        "宁夏回族自治区": "64",
        "山东": "37",
        "山东省": "37",
        "甘肃": "62",
        "甘肃省": "62",
        "河北南网": "13",
        "河北": "13",
        "河北省": "13",
        "冀南": "13",
        "新疆": "65",
        "新疆维吾尔自治区": "65",
    }
    province_code = province_code_map.get(province_text, "")
    with _get_weather_engine().connect() as conn:
        province_row = conn.execute(
            text(
                """
                SELECT id
                FROM province
                WHERE deleted = 0
                  AND (
                    province LIKE :province_like
                    OR province = :province_text
                    OR (:province_code <> '' AND province_code = :province_code)
                  )
                ORDER BY id
                LIMIT 1
                """
            ),
            {
                "province_like": f"%{province_text.replace('省', '').replace('回族自治区', '')}%",
                "province_text": province_text,
                "province_code": province_code,
            },
        ).mappings().first()
        if not province_row:
            raise RuntimeError(f"province 表未找到{province_text} province_id")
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
    province_id = int(province_row["id"])
    if province_text in {"河北南网", "河北", "河北省", "冀南"}:
        province_id = 13
    return province_id, mapping


def _feature_codes() -> tuple[str, ...]:
    return tuple(
        f"{prefix}_{NINGXIA_ENS_AREA_CODE}_{city_code}_mean"
        for prefix in ENS_FEATURE_PREFIXES.values()
        for city_code in NINGXIA_CITY_CODES
    )


def _metric_from_feature_code(feature_code: str) -> str | None:
    for metric, prefix in ENS_FEATURE_PREFIXES.items():
        if feature_code.startswith(f"{prefix}_{NINGXIA_ENS_AREA_CODE}_"):
            return metric
    return None


def _hour_from_time_24(value: Any) -> int | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if hasattr(value, "total_seconds"):
        hour = int(value.total_seconds() // 3600)
        return 24 if hour == 0 else hour
    text_value = str(value).strip()
    if ":" in text_value:
        hour = int(text_value.split(":", 1)[0])
    else:
        hour = int(float(text_value))
    return 24 if hour == 0 else hour


def _convert_value(metric: str, value: Any) -> float | None:
    if value is None:
        return None
    numeric = pd.to_numeric(value, errors="coerce")
    if pd.isna(numeric):
        return None
    result = float(numeric)
    if metric == "ens_precipitation" and 0 <= result < 1:
        return result * 1000
    return result


def _empty_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=["date", "hour", *ENS_WEATHER_COLUMNS])


def _time_24_value_for_hour(hour_filter: int | None) -> str | None:
    if hour_filter is None:
        return None
    hour = int(hour_filter)
    if hour == 24:
        return "00:00:00"
    return f"{hour:02d}:00:00"


def _query_table(table: str, start_date: str, end_date: str, hour_filter: int | None = None) -> pd.DataFrame:
    feature_codes = _feature_codes()
    time_24_value = _time_24_value_for_hour(hour_filter)
    time_filter = "AND time_24 = :time_24_value" if time_24_value else ""
    sql = text(
        f"""
        SELECT
          info_date,
          time_24,
          feature_code,
          value
        FROM {table}
        WHERE info_date BETWEEN :start_date AND :end_date
          AND forecast_date = DATE_SUB(info_date, INTERVAL 1 DAY)
          AND feature_code IN :feature_codes
          {time_filter}
        """
    ).bindparams(bindparam("feature_codes", expanding=True))
    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
        "feature_codes": feature_codes,
    }
    if time_24_value:
        params["time_24_value"] = time_24_value
    with _get_weather_engine().connect() as conn:
        rows = pd.read_sql(
            sql,
            conn,
            params=params,
        )
        loaded_dates = set(pd.to_datetime(rows["info_date"]).dt.strftime("%Y-%m-%d")) if not rows.empty else set()
        if end_date not in loaded_dates:
            latest_time_filter = "AND time_24 = :time_24_value" if time_24_value else ""
            latest_sql = text(
                f"""
                SELECT
                  info_date,
                  time_24,
                  feature_code,
                  value
                FROM {table}
                WHERE info_date = :target_date
                  AND forecast_date = (
                    SELECT MAX(forecast_date)
                    FROM {table}
                    WHERE info_date = :target_date
                      AND forecast_date <= :target_date
                      AND feature_code IN :feature_codes
                  )
                  AND feature_code IN :feature_codes
                  {latest_time_filter}
                """
            ).bindparams(bindparam("feature_codes", expanding=True))
            latest_rows = pd.read_sql(
                latest_sql,
                conn,
                params={
                    "target_date": end_date,
                    "feature_codes": feature_codes,
                    **({"time_24_value": time_24_value} if time_24_value else {}),
                },
            )
            if not latest_rows.empty:
                rows = pd.concat([rows, latest_rows], ignore_index=True)
        return rows


def _query_ens15_4_table(
    start_date: str,
    end_date: str,
    province: str = "宁夏",
    hour_filter: int | None = None,
) -> pd.DataFrame:
    province_id, feature_mapping = _ens15_4_mapping(province)
    feature_ids = tuple(feature_mapping.keys())
    time_24_value = _time_24_value_for_hour(hour_filter)
    time_filter_e2 = "AND e2.time_24 = :time_24_value" if time_24_value else ""
    time_filter_e = "AND e.time_24 = :time_24_value" if time_24_value else ""
    sql = text(
        f"""
        SELECT
          e.info_date,
          e.time_24,
          e.feature_id,
          e.value
        FROM {ENS15_4_TABLE} e
        JOIN (
          SELECT e2.info_date, e2.province_id, MAX(e2.forecast_date) AS forecast_date
          FROM {ENS15_4_TABLE} e2
          WHERE e2.info_date BETWEEN :start_date AND :end_date
            AND e2.deleted = 0
            AND e2.forecast_date <= e2.info_date
            AND e2.province_id = :province_id
            AND e2.feature_id IN :feature_ids
            {time_filter_e2}
          GROUP BY e2.info_date, e2.province_id
        ) latest
          ON latest.info_date = e.info_date
         AND latest.province_id = e.province_id
         AND latest.forecast_date = e.forecast_date
        WHERE e.info_date BETWEEN :start_date AND :end_date
          AND e.deleted = 0
          AND e.province_id = :province_id
          AND e.feature_id IN :feature_ids
          {time_filter_e}
        """
    ).bindparams(bindparam("feature_ids", expanding=True))
    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
        "province_id": province_id,
        "feature_ids": feature_ids,
    }
    if time_24_value:
        params["time_24_value"] = time_24_value
    with _get_weather_engine().connect() as conn:
        rows = pd.read_sql(
            sql,
            conn,
            params=params,
        )
    if not rows.empty:
        rows["metric"] = rows["feature_id"].map(feature_mapping)
        rows = rows.drop(columns=["feature_id"])
    return rows


def _normalize_rows(rows: pd.DataFrame) -> pd.DataFrame:
    if rows.empty:
        return _empty_frame()
    normalized = rows.copy()
    if "metric" not in normalized.columns:
        normalized["metric"] = normalized["feature_code"].map(_metric_from_feature_code)
    normalized = normalized.dropna(subset=["metric"])
    normalized = normalized.loc[normalized["metric"].isin(ENS_WEATHER_COLUMNS)].copy()
    if normalized.empty:
        return _empty_frame()
    normalized["date"] = pd.to_datetime(normalized["info_date"]).dt.date
    normalized["hour"] = normalized["time_24"].map(_hour_from_time_24)
    normalized = normalized.dropna(subset=["hour"])
    normalized["hour"] = normalized["hour"].astype(int)
    normalized["value"] = normalized.apply(lambda row: _convert_value(row["metric"], row["value"]), axis=1)
    normalized = normalized.dropna(subset=["value"])
    if normalized.empty:
        return _empty_frame()
    grouped = (
        normalized.groupby(["date", "hour", "metric"], as_index=False)["value"]
        .mean()
        .pivot(index=["date", "hour"], columns="metric", values="value")
        .reset_index()
    )
    for column in ENS_WEATHER_COLUMNS:
        if column not in grouped.columns:
            grouped[column] = np.nan
    return grouped[["date", "hour", *ENS_WEATHER_COLUMNS]]


@lru_cache(maxsize=64)
def _load_ens_weather_features_cached(
    start_date: str,
    end_date: str,
    province: str = "宁夏",
    hour_filter: int | None = None,
) -> pd.DataFrame:
    last_error = ""
    province_text = str(province or "宁夏").strip()
    try:
        rows = _query_ens15_4_table(start_date, end_date, province_text, hour_filter)
        features = _normalize_rows(rows)
        if not features.empty:
            _set_error("")
            _set_table(ENS15_4_TABLE)
            return features
        last_error = f"{ENS15_4_TABLE} 未返回{province_text} ENS 气象特征"
    except Exception as exc:  # noqa: BLE001
        last_error = f"{ENS15_4_TABLE}: {type(exc).__name__}: {exc}"

    if province_text not in {"宁夏", "宁夏回族自治区"}:
        _set_table("")
        _set_error(last_error or f"{province_text} ENS 气象特征为空")
        return _empty_frame()

    for table in ENS_TABLES:
        try:
            rows = _query_table(table, start_date, end_date, hour_filter)
            features = _normalize_rows(rows)
            if not features.empty:
                _set_error("")
                _set_table(table)
                return features
            last_error = f"{table} 未返回 ENS 气象特征"
        except Exception as exc:  # noqa: BLE001
            last_error = f"{table}: {type(exc).__name__}: {exc}"
    _set_table("")
    _set_error(last_error or "ENS 气象特征为空")
    return _empty_frame()


def load_ens_weather_features(
    start_date: str,
    end_date: str,
    province: str = "宁夏",
    hour_filter: int | None = None,
) -> pd.DataFrame:
    start_ts = pd.Timestamp(start_date)
    end_ts = pd.Timestamp(end_date)
    province_text = str(province or "宁夏").strip()
    normalized_hour = int(hour_filter) if hour_filter is not None else None
    for cached_province, cached_hour, cached_start, cached_end, cached_frame in _RANGE_CACHE:
        if (
            cached_province == province_text
            and cached_hour == normalized_hour
            and cached_start <= start_ts
            and cached_end >= end_ts
        ):
            frame = cached_frame.copy()
            mask = (pd.to_datetime(frame["date"]) >= start_ts) & (pd.to_datetime(frame["date"]) <= end_ts)
            return frame.loc[mask].copy()

    frame = _load_ens_weather_features_cached(start_date, end_date, province_text, normalized_hour).copy()
    if not frame.empty:
        _RANGE_CACHE.append((province_text, normalized_hour, start_ts, end_ts, frame.copy()))
        if len(_RANGE_CACHE) > 8:
            _RANGE_CACHE.pop(0)
    return frame
