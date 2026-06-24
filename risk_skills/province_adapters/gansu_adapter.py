from __future__ import annotations

import hashlib
import os
import time
import uuid
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import bindparam, create_engine, text

from ..ens_weather_feature import (
    ENS_WEATHER_COLUMNS,
    get_last_error as get_ens_weather_last_error,
    get_last_table as get_ens_weather_last_table,
    load_ens_weather_features,
)
from ..normalizer import normalize_risk_result
from .ningxia_adapter import (
    RealEmptyError,
    RiskSkillError,
    _build_raw_item,
    _classify_day_type,
    _filter_by_rule,
    _quarter,
    all_day_hours,
    display_timepoint,
    normalize_date,
    normalize_hour,
)


PROVINCE = "甘肃"
PROVINCE_ID = 28
BIDDING_SPACE_ALG_ID = 432
BIDDING_SPACE_FORECAST_TYPE = 2
WIND_ALG_ID = 259
SOLAR_ALG_ID = 263
WIND_FORECAST_TYPE = 1
SOLAR_FORECAST_TYPE = 2
RENEWABLE_SCALE = 0.001
PRICE_AREA_PRIORITY = (
    "统一结算点价格(结算)",
    "统一结算点价格",
    "统一结算点价格(出清)",
)

RULES: dict[str, dict[str, Any]] = {
    "A": {
        "rule_id": "A",
        "rule_name": "A 甘肃：同季+竞价空间优先",
        "date_scope": "same_quarter",
        "holiday_mode": "none",
        "primary_factor": "bidding_space",
        "secondary_factor": None,
        "fallback_policy": "relax_bidding_space_first",
    },
    "B": {
        "rule_id": "B",
        "rule_name": "B 甘肃：同月+竞价空间优先",
        "date_scope": "same_month",
        "holiday_mode": "split",
        "primary_factor": "bidding_space",
        "secondary_factor": None,
        "fallback_policy": "relax_bidding_space_first",
    },
    "C": {
        "rule_id": "C",
        "rule_name": "C 甘肃：近90天+竞价空间",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "bidding_space",
        "secondary_factor": None,
        "fallback_policy": "relax_bidding_space_first",
    },
    "D": {
        "rule_id": "D",
        "rule_name": "D 甘肃：同季+新能源优先",
        "date_scope": "same_quarter",
        "holiday_mode": "none",
        "primary_factor": "renewable",
        "secondary_factor": "bidding_space",
        "fallback_policy": "relax_renewable_first",
    },
    "E": {
        "rule_id": "E",
        "rule_name": "E 甘肃：近90天+ENS气象相似",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.75, 1.0, 1.35, 1.8),
    },
    "E1": {
        "rule_id": "E1",
        "rule_name": "E1 甘肃：近90天+ENS气象相似-严格",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.45, 0.60, 0.80, 1.10),
    },
    "E2": {
        "rule_id": "E2",
        "rule_name": "E2 甘肃：近90天+ENS气象相似-中等",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.75, 1.0, 1.35, 1.8),
    },
    "E3": {
        "rule_id": "E3",
        "rule_name": "E3 甘肃：近90天+ENS气象相似-宽松",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (1.10, 1.45, 1.90, 2.50),
    },
}

DEFAULT_GANSU_DB_URIS = [
    (
        "mysql+pymysql://yn_read:fI0ncGTY"
        "@rr-2ze4676ydyl6yr103ko.mysql.rds.aliyuncs.com:3306/db_gssd"
        "?charset=utf8mb4&connect_timeout=5"
    )
]
DEFAULT_RESEARCH_DB_URIS = [
    (
        "mysql+pymysql://algo_research_w:yclZctVI9ah2"
        "@rm-2ze9171i0ue6n49qxgo.mysql.rds.aliyuncs.com:3306/db_research"
        "?charset=utf8mb4&connect_timeout=5"
    )
]

_GANSU_ENGINE = None
_RESEARCH_ENGINE = None
_LAST_ERROR = ""
_LAST_LOGS: list[dict[str, str]] = []
_DATASET_CACHE: dict[tuple[str, int, bool, int], tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]] = {}


def _log(actor: str, message: str, status: str = "done") -> dict[str, str]:
    item = {
        "id": f"log-{uuid.uuid4().hex[:10]}",
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "actor": actor,
        "message": message,
        "status": status,
    }
    _LAST_LOGS.append(item)
    return item


def get_last_logs() -> list[dict[str, str]]:
    return list(_LAST_LOGS)


def get_last_error() -> str:
    return _LAST_ERROR


def _reset_logs() -> None:
    _LAST_LOGS.clear()


def _set_error(message: str) -> None:
    global _LAST_ERROR
    _LAST_ERROR = message


def _market_db_uris() -> list[str]:
    explicit = os.getenv("GANSU_RISK_DB_URI") or os.getenv("GS_RISK_DB_URI")
    return [explicit] if explicit else DEFAULT_GANSU_DB_URIS


def _research_db_uris() -> list[str]:
    explicit = os.getenv("GANSU_RESEARCH_DB_URI") or os.getenv("GS_RESEARCH_DB_URI")
    return [explicit] if explicit else DEFAULT_RESEARCH_DB_URIS


def _engine_from_candidates(candidates: list[str], label: str):
    last_error = ""
    for uri in candidates:
        try:
            engine = create_engine(uri, pool_pre_ping=True, pool_recycle=300, future=True)
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            _log("Risk DB", f"{PROVINCE}{label}数据库连接成功：{uri.split('@')[-1].split('?')[0]}")
            return engine
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            _log("Risk DB", f"{PROVINCE}{label}数据库候选连接失败：{last_error}", "pending")
    _set_error(last_error or f"无可用{label}数据库连接")
    raise RiskSkillError(f"{PROVINCE}{label}数据库连接失败：{last_error}")


def get_engine():
    global _GANSU_ENGINE
    if _GANSU_ENGINE is None:
        _GANSU_ENGINE = _engine_from_candidates(_market_db_uris(), "市场")
    return _GANSU_ENGINE


def get_research_engine():
    global _RESEARCH_ENGINE
    if _RESEARCH_ENGINE is None:
        _RESEARCH_ENGINE = _engine_from_candidates(_research_db_uris(), "预测")
    return _RESEARCH_ENGINE


def check_available() -> bool:
    _reset_logs()
    try:
        get_engine()
        get_research_engine()
        return True
    except Exception as exc:  # noqa: BLE001
        _set_error(str(exc))
        return False


def _hour_from_time_96(value: Any) -> int | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text_value = str(value).strip()
    if ":" in text_value:
        hour_text, minute_text = text_value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    else:
        numeric = float(text_value)
        hour = int(numeric)
        minute = int(round((numeric - hour) * 60))
    if hour >= 24:
        return 24
    if hour == 0 and minute == 0:
        return 24
    if minute == 0:
        return hour
    return min(hour + 1, 24)


def _parse_price_values(raw: Any) -> list[float]:
    if raw is None:
        return [np.nan] * 96
    values: list[float] = []
    for part in str(raw).split(","):
        text_value = part.strip()
        if not text_value:
            values.append(np.nan)
            continue
        try:
            values.append(float(text_value))
        except ValueError:
            values.append(np.nan)
    if len(values) < 96:
        values.extend([np.nan] * (96 - len(values)))
    return values[:96]


def _price_rows_to_frame(rows: pd.DataFrame) -> pd.DataFrame:
    if rows.empty:
        return pd.DataFrame(columns=["date", "hour", "dayahead_price", "realtime_price"])
    frame = rows.copy()
    frame["area_rank"] = frame["area"].map({area: index for index, area in enumerate(PRICE_AREA_PRIORITY)}).fillna(99)
    frame["business_date"] = pd.to_datetime(frame.get("business_date"), errors="coerce")
    frame["update_time"] = pd.to_datetime(frame.get("update_time"), errors="coerce")
    frame = frame.sort_values(
        ["date", "name", "area_rank", "business_date", "update_time"],
        ascending=[True, True, True, False, False],
    )
    frame = frame.drop_duplicates(["date", "name"], keep="first")

    records: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        values = _parse_price_values(row.get("data"))
        for index, value in enumerate(values):
            hour = min(index // 4 + 1, 24)
            records.append(
                {
                    "date": row["date"],
                    "hour": hour,
                    "name": row["name"],
                    "value": value,
                    "price_area": row["area"],
                }
            )
    expanded = pd.DataFrame(records)
    expanded["value"] = pd.to_numeric(expanded["value"], errors="coerce")
    grouped = expanded.groupby(["date", "hour", "name"], as_index=False)["value"].mean()
    pivot = grouped.pivot_table(index=["date", "hour"], columns="name", values="value", aggfunc="mean").reset_index()
    return pivot.rename(columns={"日前": "dayahead_price", "实时": "realtime_price"})


def _load_prices(conn, start_date: str, end_date: str) -> pd.DataFrame:
    area_values = tuple(PRICE_AREA_PRIORITY)
    sql = text(
        """
        SELECT
          time AS date,
          area,
          name,
          data,
          business_date,
          update_time
        FROM tb_public_rqhssfqjg
        WHERE time BETWEEN :start_date AND :end_date
          AND name IN ('日前', '实时')
          AND area IN :area_values
        """
    ).bindparams(bindparam("area_values", expanding=True))
    rows = pd.read_sql(
        sql,
        conn,
        params={"start_date": start_date, "end_date": end_date, "area_values": area_values},
    )
    if rows.empty:
        sql_all = text(
            """
            SELECT
              time AS date,
              area,
              name,
              data,
              NULL AS business_date,
              update_time
            FROM tb_public_rqhssfqjg_all_data
            WHERE time BETWEEN :start_date AND :end_date
              AND deleted = '0'
              AND name IN ('日前', '实时')
              AND area IN :area_values
            """
        ).bindparams(bindparam("area_values", expanding=True))
        rows = pd.read_sql(
            sql_all,
            conn,
            params={"start_date": start_date, "end_date": end_date, "area_values": area_values},
        )
    return _price_rows_to_frame(rows).sort_values(["date", "hour"])


def _load_forecast_factor(
    conn,
    *,
    table_name: str,
    alg_id: int,
    forecast_type: int,
    start_date: str,
    end_date: str,
    out_column: str,
    scale: float = 1.0,
    time_96_values: tuple[str, ...] | None = None,
) -> pd.DataFrame:
    time_filter = "AND time_96 IN :time_96_values" if time_96_values else ""
    sql = text(
        f"""
        SELECT
          info_date AS date,
          forecast_date,
          time_96,
          value,
          version,
          update_time
        FROM {table_name}
        WHERE province_id = :province_id
          AND alg_id = :alg_id
          AND forecast_type = :forecast_type
          AND info_date BETWEEN :start_date AND :end_date
          AND forecast_date <= info_date
          AND forecast_date >= DATE_SUB(:start_date, INTERVAL 20 DAY)
          AND deleted = 0
          {time_filter}
        """
    )
    if time_96_values:
        sql = sql.bindparams(bindparam("time_96_values", expanding=True))
    params = {
        "province_id": PROVINCE_ID,
        "alg_id": alg_id,
        "forecast_type": forecast_type,
        "start_date": start_date,
        "end_date": end_date,
    }
    if time_96_values:
        params["time_96_values"] = time_96_values
    rows = pd.read_sql(
        sql,
        conn,
        params=params,
    )
    if rows.empty:
        return pd.DataFrame(columns=["date", "hour", out_column])
    rows["date"] = pd.to_datetime(rows["date"])
    rows["forecast_date"] = pd.to_datetime(rows["forecast_date"])
    rows["version"] = pd.to_numeric(rows["version"], errors="coerce").fillna(0)
    rows["value"] = pd.to_numeric(rows["value"], errors="coerce") * float(scale)
    rows = rows.sort_values(["date", "time_96", "forecast_date", "version", "update_time"])
    rows = rows.drop_duplicates(["date", "time_96"], keep="last")
    rows["hour"] = rows["time_96"].map(_hour_from_time_96)
    rows = rows.dropna(subset=["hour"])
    rows["hour"] = rows["hour"].astype(int)
    grouped = rows.groupby(["date", "hour"], as_index=False)["value"].mean()
    grouped["date"] = grouped["date"].dt.date
    return grouped.rename(columns={"value": out_column})


def _time_96_values_for_hour(hour: int | None) -> tuple[str, ...] | None:
    if hour is None:
        return None
    value = int(hour)
    if value == 24:
        return ("23:15", "23:30", "23:45", "24:00")
    start_hour = value - 1
    return (
        f"{start_hour:02d}:15",
        f"{start_hour:02d}:30",
        f"{start_hour:02d}:45",
        f"{value:02d}:00",
    )


def _load_gansu_factors(
    research_conn,
    start_date: str,
    end_date: str,
    *,
    hour_filter: int | None = None,
    load_renewable: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    time_96_values = _time_96_values_for_hour(hour_filter)
    bidding = _load_forecast_factor(
        research_conn,
        table_name="forecast_load_forecast_quarterly",
        alg_id=BIDDING_SPACE_ALG_ID,
        forecast_type=BIDDING_SPACE_FORECAST_TYPE,
        start_date=start_date,
        end_date=end_date,
        out_column="bidding_space",
        time_96_values=time_96_values,
    )
    if load_renewable:
        wind = _load_forecast_factor(
            research_conn,
            table_name="forecast_power_forecast_quarterly",
            alg_id=WIND_ALG_ID,
            forecast_type=WIND_FORECAST_TYPE,
            start_date=start_date,
            end_date=end_date,
            out_column="wind_forecast",
            scale=RENEWABLE_SCALE,
            time_96_values=time_96_values,
        )
        solar = _load_forecast_factor(
            research_conn,
            table_name="forecast_power_forecast_quarterly",
            alg_id=SOLAR_ALG_ID,
            forecast_type=SOLAR_FORECAST_TYPE,
            start_date=start_date,
            end_date=end_date,
            out_column="solar_forecast",
            scale=RENEWABLE_SCALE,
            time_96_values=time_96_values,
        )
        frame = bidding.merge(wind, on=["date", "hour"], how="outer")
        frame = frame.merge(solar, on=["date", "hour"], how="outer")
    else:
        frame = bidding.copy()
        frame["wind_forecast"] = np.nan
        frame["solar_forecast"] = np.nan
    if frame.empty:
        return pd.DataFrame(columns=["date", "hour", "bidding_space", "new_energy"]), {
            "forecast_rows_loaded": 0,
        }
    frame["wind_forecast"] = pd.to_numeric(frame.get("wind_forecast"), errors="coerce")
    frame["solar_forecast"] = pd.to_numeric(frame.get("solar_forecast"), errors="coerce")
    if load_renewable:
        frame["new_energy"] = frame["wind_forecast"].fillna(0.0) + frame["solar_forecast"].fillna(0.0)
    else:
        frame["new_energy"] = np.nan
    meta = {
        "forecast_rows_loaded": int(len(frame)),
        "bidding_space_formula": "甘肃已落库竞价空间：负荷 + 联络线 - 水电 - 新能源；来源为野马泉算法预测结果",
        "bidding_space_source_table": "db_research.forecast_load_forecast_quarterly",
        "bidding_space_alg_id": BIDDING_SPACE_ALG_ID,
        "wind_alg_id": WIND_ALG_ID,
        "solar_alg_id": SOLAR_ALG_ID,
        "renewable_scale": RENEWABLE_SCALE,
        "time_96_filter": list(time_96_values) if time_96_values else [],
        "renewable_loaded": bool(load_renewable),
    }
    return frame, meta


def _load_dataset(
    target_date: str,
    lookback_days: int = 365,
    *,
    load_ens_weather: bool = False,
    ens_lookback_days: int = 100,
    hour_filter: int | None = None,
    load_renewable: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    cache_key = (
        target_date,
        int(lookback_days),
        bool(load_ens_weather),
        int(ens_lookback_days),
        int(hour_filter or 0),
        bool(load_renewable),
    )
    cached = _DATASET_CACHE.get(cache_key)
    if cached:
        hist_cached, target_cached, meta_cached = cached
        return hist_cached.copy(), target_cached.copy(), dict(meta_cached)

    target_ts = pd.Timestamp(target_date)
    start_date = (target_ts - pd.Timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    history_end_date = (target_ts - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    end_date = target_ts.strftime("%Y-%m-%d")

    with get_engine().connect() as market_conn, get_research_engine().connect() as research_conn:
        prices = _load_prices(market_conn, start_date, end_date)
        factors, factor_meta = _load_gansu_factors(
            research_conn,
            start_date,
            end_date,
            hour_filter=hour_filter,
            load_renewable=load_renewable,
        )

    ens_weather = pd.DataFrame()
    if load_ens_weather:
        ens_start_date = (target_ts - pd.Timedelta(days=min(int(lookback_days), int(ens_lookback_days)))).strftime("%Y-%m-%d")
        ens_weather = load_ens_weather_features(ens_start_date, end_date, province=PROVINCE, hour_filter=hour_filter)

    if prices.empty:
        raise RealEmptyError(f"{PROVINCE}真实数据库日前/实时价格数据为空")
    prices["date"] = pd.to_datetime(prices["date"]).dt.date
    if not factors.empty:
        factors["date"] = pd.to_datetime(factors["date"]).dt.date

    hist = prices.dropna(subset=["dayahead_price", "realtime_price"]).copy()
    hist = hist.loc[pd.to_datetime(hist["date"]) < target_ts].copy()
    hist = hist.merge(
        factors.rename(columns={"bidding_space": "bidding_space_hist", "new_energy": "new_energy_hist"}),
        on=["date", "hour"],
        how="left",
    )
    hist["delta_p"] = pd.to_numeric(hist["dayahead_price"], errors="coerce") - pd.to_numeric(
        hist["realtime_price"], errors="coerce"
    )
    hist["month"] = pd.to_datetime(hist["date"]).dt.month
    hist["quarter"] = hist["month"].map(_quarter)
    hist["day_type"] = pd.to_datetime(hist["date"]).dt.date.map(_classify_day_type)
    hist["bidding_space_hist"] = pd.to_numeric(hist.get("bidding_space_hist"), errors="coerce")
    hist["new_energy_hist"] = pd.to_numeric(hist.get("new_energy_hist"), errors="coerce")
    if not ens_weather.empty:
        ens_weather["date"] = pd.to_datetime(ens_weather["date"]).dt.date
        hist = hist.merge(ens_weather, on=["date", "hour"], how="left")
    else:
        for column in ENS_WEATHER_COLUMNS:
            hist[column] = np.nan

    target = prices.loc[pd.to_datetime(prices["date"]) == target_ts].copy()
    if target.empty:
        target = pd.DataFrame({"date": [target_ts.date()] * 24, "hour": all_day_hours()})
    target = target.merge(
        factors.rename(columns={"bidding_space": "bidding_space_tgt", "new_energy": "new_energy_tgt"}),
        on=["date", "hour"],
        how="left",
    )
    if not ens_weather.empty:
        target = target.merge(ens_weather, on=["date", "hour"], how="left")
    else:
        for column in ENS_WEATHER_COLUMNS:
            target[column] = np.nan
    target["month"] = target_ts.month
    target["quarter"] = _quarter(target_ts.month)
    target["day_type"] = _classify_day_type(target_ts.date())
    if "dayahead_price" not in target:
        target["dayahead_price"] = np.nan
    if "realtime_price" not in target:
        target["realtime_price"] = np.nan
    target["bidding_space_tgt"] = pd.to_numeric(target.get("bidding_space_tgt"), errors="coerce")
    target["new_energy_tgt"] = pd.to_numeric(target.get("new_energy_tgt"), errors="coerce")

    meta = {
        "start_date": start_date,
        "end_date": end_date,
        "history_start_date": start_date,
        "history_end_date": history_end_date,
        "sample_window_mode": "rolling_365_days",
        "actual_history_days_loaded": int(pd.Series(hist["date"]).nunique()) if not hist.empty else 0,
        "actual_sample_count_before_filter": int(len(hist)),
        "ens_weather_available": bool(not ens_weather.empty),
        "ens_weather_source_table": get_ens_weather_last_table(),
        "ens_weather_last_error": get_ens_weather_last_error() if load_ens_weather else "",
        "hour_filter": hour_filter,
        **factor_meta,
    }
    _DATASET_CACHE[cache_key] = (hist.copy(), target.copy(), dict(meta))
    if len(_DATASET_CACHE) > 20:
        _DATASET_CACHE.pop(next(iter(_DATASET_CACHE)))
    return hist, target, meta


def _resolve_rule(rule_version: str | None) -> dict[str, Any]:
    text_value = str(rule_version or "auto")
    for rule_id, rule in sorted(RULES.items(), key=lambda item: len(item[0]), reverse=True):
        if text_value == rule_id or text_value.startswith(rule_id):
            return rule
    return RULES["A"]


def query_risk(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    started = time.perf_counter()
    target_date = normalize_date(params.get("target_date") or datetime.now().strftime("%Y-%m-%d"))
    requested_hour = normalize_hour(params.get("timepoint") or "all")
    rule = _resolve_rule(params.get("rule_version"))
    if rule.get("date_scope") == "recent_90_days":
        default_lookback_days = 100
    else:
        default_lookback_days = 180 if requested_hour is None else 365
    lookback_days = int(params.get("lookback_days") or default_lookback_days)
    _log(
        "Risk Skill",
        f"query_risk started province={PROVINCE}, target_date={target_date}, timepoint={params.get('timepoint')}, rule={rule['rule_id']}",
        "running",
    )

    needs_ens_weather = rule.get("primary_factor") == "ens_weather" or rule.get("secondary_factor") == "ens_weather"
    needs_renewable = rule.get("primary_factor") == "renewable" or rule.get("secondary_factor") == "renewable"
    hist, target, meta = _load_dataset(
        target_date,
        lookback_days=lookback_days,
        load_ens_weather=needs_ens_weather,
        ens_lookback_days=int(params.get("ens_lookback_days") or 100),
        hour_filter=requested_hour,
        load_renewable=needs_renewable,
    )
    _log("Risk Skill", f"{PROVINCE}样本窗口：{meta.get('history_start_date')} 至 {meta.get('history_end_date')}（滚动{lookback_days}天）")
    if hist.empty:
        raise RealEmptyError(f"{PROVINCE}真实 Risk Skill 已执行，但历史样本为空")

    hours = [requested_hour] if requested_hour is not None else all_day_hours()
    raw_items: list[dict[str, Any]] = []
    for hour in hours:
        row_df = target.loc[target["hour"] == int(hour)].copy()
        if row_df.empty:
            row_df = pd.DataFrame(
                [
                    {
                        "date": pd.Timestamp(target_date).date(),
                        "hour": hour,
                        "month": pd.Timestamp(target_date).month,
                        "quarter": _quarter(pd.Timestamp(target_date).month),
                        "day_type": _classify_day_type(pd.Timestamp(target_date).date()),
                    }
                ]
            )
        target_row = row_df.iloc[0]
        selected, counts = _filter_by_rule(hist, target_row, rule)
        raw_item = _build_raw_item(
            province=PROVINCE,
            target_date=target_date,
            target_row=target_row,
            selected=selected,
            counts=counts,
            rule=rule,
            meta=meta,
        )
        raw_item["diagnostics"]["sample_window_mode"] = meta.get("sample_window_mode")
        raw_item["diagnostics"]["sample_window_start_date"] = meta.get("history_start_date")
        raw_item["diagnostics"]["sample_window_end_date"] = meta.get("history_end_date")
        raw_item["diagnostics"]["bidding_space_formula"] = meta.get("bidding_space_formula")
        raw_item["diagnostics"]["bidding_space_source_table"] = meta.get("bidding_space_source_table")
        raw_item["diagnostics"]["bidding_space_alg_id"] = meta.get("bidding_space_alg_id")
        raw_item["diagnostics"]["wind_alg_id"] = meta.get("wind_alg_id")
        raw_item["diagnostics"]["solar_alg_id"] = meta.get("solar_alg_id")
        raw_item["diagnostics"]["forecast_rows_loaded"] = meta.get("forecast_rows_loaded")
        raw_item["diagnostics"]["target_bidding_space_mw"] = (
            None if pd.isna(target_row.get("bidding_space_tgt")) else round(float(target_row.get("bidding_space_tgt")), 3)
        )
        raw_item["diagnostics"]["target_new_energy_mw"] = (
            None if pd.isna(target_row.get("new_energy_tgt")) else round(float(target_row.get("new_energy_tgt")), 3)
        )
        raw_items.append(raw_item)
        _log("Risk Skill", f"{display_timepoint(int(hour))} 执行完成，样本数={raw_item['sample_count']}", "done")

    source = "real_empty" if all(item["sample_count"] == 0 for item in raw_items) else "real"
    elapsed = time.perf_counter() - started
    request_key = f"{PROVINCE}-{target_date}-{params.get('timepoint')}-{rule['rule_id']}"
    raw = {
        "request_id": f"risk-query-{hashlib.sha1(request_key.encode()).hexdigest()[:12]}",
        "province": PROVINCE,
        "target_date": target_date,
        "rule_version": rule["rule_name"],
        "selected_rule_version": rule["rule_name"],
        "source": source,
        "status": "done",
        "effective_sample_window": {
            "mode": meta.get("sample_window_mode"),
            "start_date": meta.get("history_start_date"),
            "end_date": meta.get("history_end_date"),
            "rule": rule,
        },
        "actual_history_days_loaded": meta.get("actual_history_days_loaded"),
        "actual_sample_count_before_filter": meta.get("actual_sample_count_before_filter"),
        "used_full_history": False,
        "items": raw_items,
        "logs": [*_LAST_LOGS, _log("Risk Skill", f"query_risk finished source={source}, elapsed={elapsed:.2f}s")],
    }
    return normalize_risk_result(raw, {"province": PROVINCE, "target_date": target_date, "rule_version": rule["rule_name"]})


def diagnose_risk(params: dict[str, Any]) -> dict[str, Any]:
    response = query_risk(params)
    timepoint = params.get("timepoint")
    item = response["items"][0] if response["items"] else None
    if timepoint and str(timepoint).lower() not in {"all", "全日"}:
        normalized_timepoint = display_timepoint(normalize_hour(timepoint) or 24)
        item = next((candidate for candidate in response["items"] if candidate["timepoint"] == normalized_timepoint), item)
    diagnostics = item["diagnostics"] if item else {}
    return {
        "province": response["province"],
        "target_date": response["target_date"],
        "timepoint": item["timepoint"] if item else str(timepoint or ""),
        "source": response["source"],
        "diagnostics": diagnostics,
        "logs": response.get("logs", []),
    }


def actual_direction(params: dict[str, Any]) -> dict[str, Any]:
    target_date = normalize_date(params.get("target_date"))
    hour = normalize_hour(params.get("timepoint"))
    if hour is None:
        raise RiskSkillError("actual_direction 需要单时点")
    actuals = actual_directions_for_date(target_date)
    result = actuals.get(display_timepoint(hour))
    if not result:
        raise RealEmptyError(f"缺少{PROVINCE}真实日前/实时价格，无法计算实际方向")
    return result


def actual_directions_for_date(target_date: str) -> dict[str, dict[str, Any]]:
    target_date = normalize_date(target_date)
    with get_engine().connect() as conn:
        prices = _load_prices(conn, target_date, target_date)
    results: dict[str, dict[str, Any]] = {}
    if prices.empty:
        return results
    for _, row in prices.dropna(subset=["dayahead_price", "realtime_price"]).iterrows():
        hour = int(row["hour"])
        dayahead = float(row["dayahead_price"])
        realtime = float(row["realtime_price"])
        spread = dayahead - realtime
        if spread > 0:
            direction = "positive"
        elif spread < 0:
            direction = "negative"
        else:
            direction = "neutral"
        results[display_timepoint(hour)] = {
            "target_date": target_date,
            "timepoint": display_timepoint(hour),
            "dayahead_price": dayahead,
            "realtime_price": realtime,
            "spread": spread,
            "actual_direction": direction,
        }
    return results
