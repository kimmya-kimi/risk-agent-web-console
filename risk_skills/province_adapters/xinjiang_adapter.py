from __future__ import annotations

import hashlib
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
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


PROVINCE = "新疆"

RULES: dict[str, dict[str, Any]] = {
    "A": {
        "rule_id": "A",
        "rule_name": "A 新疆：同月+竞价空间优先",
        "date_scope": "same_month",
        "holiday_mode": "split",
        "primary_factor": "bidding_space",
        "secondary_factor": "renewable",
        "fallback_policy": "relax_bidding_space_first",
    },
    "B": {
        "rule_id": "B",
        "rule_name": "B 新疆：同季+竞价空间优先",
        "date_scope": "same_quarter",
        "holiday_mode": "none",
        "primary_factor": "bidding_space",
        "secondary_factor": "renewable",
        "fallback_policy": "relax_bidding_space_first",
    },
    "C": {
        "rule_id": "C",
        "rule_name": "C 新疆：近90天+竞价空间",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "bidding_space",
        "secondary_factor": None,
        "fallback_policy": "relax_bidding_space_first",
    },
    "D": {
        "rule_id": "D",
        "rule_name": "D 新疆：同月+新能源优先",
        "date_scope": "same_month",
        "holiday_mode": "split",
        "primary_factor": "renewable",
        "secondary_factor": "bidding_space",
        "fallback_policy": "relax_renewable_first",
    },
    "E": {
        "rule_id": "E",
        "rule_name": "E 新疆：近90天+ENS气象相似",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.75, 1.0, 1.35, 1.8),
    },
    "E1": {
        "rule_id": "E1",
        "rule_name": "E1 新疆：近90天+ENS气象相似-严格",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.45, 0.60, 0.80, 1.10),
    },
    "E2": {
        "rule_id": "E2",
        "rule_name": "E2 新疆：近90天+ENS气象相似-中等",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.75, 1.0, 1.35, 1.8),
    },
    "E3": {
        "rule_id": "E3",
        "rule_name": "E3 新疆：近90天+ENS气象相似-宽松",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (1.10, 1.45, 1.90, 2.50),
    },
}

CONFIG_PATHS = (
    Path("/Users/kimiya/Desktop/Project/lambda/configs/.env.yaml"),
    Path("/Users/kimiya/Desktop/Project/lambda/lambda/configs/.env.yaml"),
)

PRICE_DAYAHEAD_TABLE = "t_pub_clearing_price_weightavg_dayahead"
PRICE_REALTIME_TABLE = "t_pub_clearing_price_weightavg_realtime"
RENEWABLE_TABLE = "t_pub_ne_power_dayahead"
NONMARKET_TABLE = "t_pub_nonmarket_genunit_power_dayahead"
EXCHANGE_TABLE = "t_pub_exchangesch_power_dayahead"
LOAD_TABLE = "t_pub_intraprov_load_dayahead"

_ENGINE = None
_LAST_ERROR = ""
_LAST_LOGS: list[dict[str, str]] = []
_DATASET_CACHE: dict[tuple[str, int, bool, int, bool, int], tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]] = {}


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


def _mysql_uri_from_lambda_config() -> str | None:
    for path in CONFIG_PATHS:
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        block = re.search(r"\n  mysql_xinjiang:\n(?P<body>(?:    .+\n)+)", content)
        if not block:
            continue
        values: dict[str, str] = {}
        for line in block.group("body").splitlines():
            match = re.match(r"\s*(host|port|user|db|passwd|charset|connect_timeout):\s*(.*)", line)
            if match:
                values[match.group(1)] = match.group(2).strip().strip("'\"")
        required = ("host", "port", "user", "db", "passwd")
        if all(values.get(key) for key in required):
            charset = values.get("charset") or "utf8mb4"
            timeout = values.get("connect_timeout") or "10"
            return (
                f"mysql+pymysql://{values['user']}:{values['passwd']}"
                f"@{values['host']}:{values['port']}/{values['db']}"
                f"?charset={charset}&connect_timeout={timeout}"
            )
    return None


def _db_uris() -> list[str]:
    explicit = os.getenv("XINJIANG_RISK_DB_URI") or os.getenv("XJ_RISK_DB_URI")
    if explicit:
        return [explicit]
    config_uri = _mysql_uri_from_lambda_config()
    return [config_uri] if config_uri else []


def get_engine():
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    last_error = ""
    for uri in _db_uris():
        try:
            engine = create_engine(uri, pool_pre_ping=True, pool_recycle=300, future=True)
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            _ENGINE = engine
            _log("Risk DB", f"{PROVINCE}数据库连接成功：{uri.split('@')[-1].split('?')[0]}")
            return _ENGINE
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            _log("Risk DB", f"{PROVINCE}数据库候选连接失败：{last_error}", "pending")
    _set_error(last_error or "未找到 XINJIANG_RISK_DB_URI，也未能从 lambda 配置读取 mysql_xinjiang")
    raise RiskSkillError(f"{PROVINCE}数据库连接失败：{_LAST_ERROR}")


def check_available() -> bool:
    _reset_logs()
    try:
        get_engine()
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


def _load_96_table(
    conn,
    table_name: str,
    value_column: str,
    out_column: str,
    start_date: str,
    end_date: str,
    *,
    hour_filter: int | None = None,
) -> pd.DataFrame:
    time_96_values = _time_96_values_for_hour(hour_filter)
    time_filter = "AND timeperiod_96 IN :time_96_values" if time_96_values else ""
    sql = text(
        f"""
        SELECT
          target_date AS date,
          timeperiod_96,
          AVG({value_column}) AS value
        FROM {table_name}
        WHERE target_date BETWEEN :start_date AND :end_date
          {time_filter}
        GROUP BY target_date, timeperiod_96
        ORDER BY target_date, timeperiod_96
        """
    )
    if time_96_values:
        sql = sql.bindparams(bindparam("time_96_values", expanding=True))
    params: dict[str, Any] = {"start_date": start_date, "end_date": end_date}
    if time_96_values:
        params["time_96_values"] = time_96_values
    rows = pd.read_sql(sql, conn, params=params)
    if rows.empty:
        return pd.DataFrame(columns=["date", "hour", out_column])
    rows["hour"] = rows["timeperiod_96"].map(_hour_from_time_96)
    rows = rows.dropna(subset=["hour"])
    rows["hour"] = rows["hour"].astype(int)
    rows["value"] = pd.to_numeric(rows["value"], errors="coerce")
    grouped = rows.groupby(["date", "hour"], as_index=False)["value"].mean()
    return grouped.rename(columns={"value": out_column})


def _load_prices(conn, start_date: str, end_date: str, *, hour_filter: int | None = None) -> pd.DataFrame:
    dayahead = _load_96_table(
        conn,
        PRICE_DAYAHEAD_TABLE,
        "clearing_price_weightavg",
        "dayahead_price",
        start_date,
        end_date,
        hour_filter=hour_filter,
    )
    realtime = _load_96_table(
        conn,
        PRICE_REALTIME_TABLE,
        "clearing_price_weightavg",
        "realtime_price",
        start_date,
        end_date,
        hour_filter=hour_filter,
    )
    return dayahead.merge(realtime, on=["date", "hour"], how="outer").sort_values(["date", "hour"])


def _load_raw_factors(conn, start_date: str, end_date: str, *, hour_filter: int | None = None) -> pd.DataFrame:
    load = _load_96_table(conn, LOAD_TABLE, "intraprov_load", "ahead_load", start_date, end_date, hour_filter=hour_filter)
    renewable = _load_96_table(conn, RENEWABLE_TABLE, "ne_power", "ahead_renewable", start_date, end_date, hour_filter=hour_filter)
    nonmarket = _load_96_table(
        conn,
        NONMARKET_TABLE,
        "power_genunit_nonmarket",
        "ahead_nomarket",
        start_date,
        end_date,
        hour_filter=hour_filter,
    )
    exchange = _load_96_table(
        conn,
        EXCHANGE_TABLE,
        "exchangesch_power",
        "ahead_interchange",
        start_date,
        end_date,
        hour_filter=hour_filter,
    )
    frame = load.merge(renewable, on=["date", "hour"], how="outer")
    frame = frame.merge(nonmarket, on=["date", "hour"], how="outer")
    frame = frame.merge(exchange, on=["date", "hour"], how="outer")
    return _finalize_factor_frame(frame)


def _factor_day(conn, table_name: str, value_column: str, out_column: str, day: str, hour_filter: int | None) -> pd.DataFrame:
    return _load_96_table(conn, table_name, value_column, out_column, day, day, hour_filter=hour_filter)


def _with_date(frame: pd.DataFrame, target_date: str) -> pd.DataFrame:
    if not frame.empty:
        frame = frame.copy()
        frame["date"] = pd.Timestamp(target_date).date()
    return frame


def _zero_like(reference: pd.DataFrame, out_column: str, target_date: str) -> pd.DataFrame:
    base = reference[["hour"]].drop_duplicates().copy() if not reference.empty else pd.DataFrame({"hour": all_day_hours()})
    base["date"] = pd.Timestamp(target_date).date()
    base[out_column] = 0.0
    return base[["date", "hour", out_column]]


def _last_available_day(
    conn,
    table_name: str,
    value_column: str,
    out_column: str,
    target_date: str,
    hour_filter: int | None,
) -> pd.DataFrame:
    target_ts = pd.Timestamp(target_date)
    start = (target_ts - pd.Timedelta(days=8)).strftime("%Y-%m-%d")
    end = (target_ts - pd.Timedelta(days=2)).strftime("%Y-%m-%d")
    frame = _load_96_table(conn, table_name, value_column, out_column, start, end, hour_filter=hour_filter)
    if frame.empty:
        return frame
    frame["date"] = pd.to_datetime(frame["date"]).dt.date
    last_day = max(frame["date"])
    return _with_date(frame.loc[frame["date"] == last_day].copy(), target_date)


def _load_target_factors_with_fallback(conn, target_date: str, *, hour_filter: int | None = None) -> pd.DataFrame:
    renewable = _factor_day(conn, RENEWABLE_TABLE, "ne_power", "ahead_renewable", target_date, hour_filter)
    if renewable.empty:
        return pd.DataFrame(columns=["date", "hour", "bidding_space", "new_energy"])

    load = _factor_day(conn, LOAD_TABLE, "intraprov_load", "ahead_load", target_date, hour_filter)
    if load.empty:
        fallback_date = (pd.Timestamp(target_date) - pd.Timedelta(days=2)).strftime("%Y-%m-%d")
        load = _with_date(_factor_day(conn, LOAD_TABLE, "intraprov_load", "ahead_load", fallback_date, hour_filter), target_date)
    if load.empty:
        return pd.DataFrame(columns=["date", "hour", "bidding_space", "new_energy"])

    exchange = _factor_day(conn, EXCHANGE_TABLE, "exchangesch_power", "ahead_interchange", target_date, hour_filter)
    if exchange.empty:
        exchange = _last_available_day(conn, EXCHANGE_TABLE, "exchangesch_power", "ahead_interchange", target_date, hour_filter)
    if exchange.empty:
        exchange = _zero_like(renewable, "ahead_interchange", target_date)

    nonmarket = _factor_day(conn, NONMARKET_TABLE, "power_genunit_nonmarket", "ahead_nomarket", target_date, hour_filter)
    if nonmarket.empty:
        nonmarket = _last_available_day(
            conn,
            NONMARKET_TABLE,
            "power_genunit_nonmarket",
            "ahead_nomarket",
            target_date,
            hour_filter,
        )
    if nonmarket.empty:
        nonmarket = _zero_like(renewable, "ahead_nomarket", target_date)

    frame = load.merge(renewable, on=["date", "hour"], how="outer")
    frame = frame.merge(nonmarket, on=["date", "hour"], how="outer")
    frame = frame.merge(exchange, on=["date", "hour"], how="outer")
    return _finalize_factor_frame(frame)


def _finalize_factor_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["date", "hour", "bidding_space", "new_energy"])
    result = frame.copy()
    for column in ("ahead_load", "ahead_renewable", "ahead_nomarket", "ahead_interchange"):
        result[column] = pd.to_numeric(result.get(column), errors="coerce")
    result["bidding_space"] = (
        result["ahead_load"] - result["ahead_nomarket"] - result["ahead_interchange"] - result["ahead_renewable"]
    )
    result["new_energy"] = result["ahead_renewable"]
    return result[
        [
            "date",
            "hour",
            "ahead_load",
            "ahead_renewable",
            "ahead_nomarket",
            "ahead_interchange",
            "bidding_space",
            "new_energy",
        ]
    ]


def _load_dataset(
    target_date: str,
    lookback_days: int = 365,
    *,
    load_ens_weather: bool = False,
    ens_lookback_days: int = 100,
    hour_filter: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    cache_key = (
        target_date,
        int(lookback_days),
        bool(load_ens_weather),
        int(ens_lookback_days),
        int(hour_filter or 0),
        True,
    )
    cached = _DATASET_CACHE.get(cache_key)
    if cached:
        hist_cached, target_cached, meta_cached = cached
        return hist_cached.copy(), target_cached.copy(), dict(meta_cached)

    target_ts = pd.Timestamp(target_date)
    start_date = (target_ts - pd.Timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    history_end_date = (target_ts - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    end_date = target_ts.strftime("%Y-%m-%d")
    with get_engine().connect() as conn:
        prices = _load_prices(conn, start_date, end_date, hour_filter=hour_filter)
        factors = _load_raw_factors(conn, start_date, end_date, hour_filter=hour_filter)
        target_factors = _load_target_factors_with_fallback(conn, target_date, hour_filter=hour_filter)

    if prices.empty:
        raise RealEmptyError(f"{PROVINCE}真实数据库日前/实时价格数据为空")
    prices["date"] = pd.to_datetime(prices["date"]).dt.date
    if not factors.empty:
        factors["date"] = pd.to_datetime(factors["date"]).dt.date
    if not target_factors.empty:
        target_factors["date"] = pd.to_datetime(target_factors["date"]).dt.date
        factors = factors.loc[pd.to_datetime(factors["date"]) != target_ts].copy() if not factors.empty else factors
        factors = pd.concat([factors, target_factors], ignore_index=True) if not factors.empty else target_factors

    ens_weather = pd.DataFrame()
    if load_ens_weather:
        ens_start = (target_ts - pd.Timedelta(days=min(int(lookback_days), int(ens_lookback_days)))).strftime("%Y-%m-%d")
        ens_weather = load_ens_weather_features(ens_start, end_date, province=PROVINCE, hour_filter=hour_filter)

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
        "bidding_space_formula": "新疆竞价空间=省内负荷-非市场机组-外送电-新能源",
        "bidding_space_source_table": (
            f"{LOAD_TABLE} / {NONMARKET_TABLE} / {EXCHANGE_TABLE} / {RENEWABLE_TABLE}"
        ),
        "price_source_table": f"{PRICE_DAYAHEAD_TABLE} / {PRICE_REALTIME_TABLE}",
        "target_factor_rows_loaded": int(len(target_factors)),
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
    hist, target, meta = _load_dataset(
        target_date,
        lookback_days=lookback_days,
        load_ens_weather=needs_ens_weather,
        ens_lookback_days=int(params.get("ens_lookback_days") or 100),
        hour_filter=requested_hour,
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
        diagnostics = raw_item["diagnostics"]
        diagnostics["sample_window_mode"] = meta.get("sample_window_mode")
        diagnostics["sample_window_start_date"] = meta.get("history_start_date")
        diagnostics["sample_window_end_date"] = meta.get("history_end_date")
        diagnostics["bidding_space_formula"] = meta.get("bidding_space_formula")
        diagnostics["bidding_space_source_table"] = meta.get("bidding_space_source_table")
        diagnostics["price_source_table"] = meta.get("price_source_table")
        diagnostics["target_bidding_space_mw"] = (
            None if pd.isna(target_row.get("bidding_space_tgt")) else round(float(target_row.get("bidding_space_tgt")), 3)
        )
        diagnostics["target_new_energy_mw"] = (
            None if pd.isna(target_row.get("new_energy_tgt")) else round(float(target_row.get("new_energy_tgt")), 3)
        )
        diagnostics["target_load_mw"] = (
            None if pd.isna(target_row.get("ahead_load")) else round(float(target_row.get("ahead_load")), 3)
        )
        diagnostics["target_nonmarket_mw"] = (
            None if pd.isna(target_row.get("ahead_nomarket")) else round(float(target_row.get("ahead_nomarket")), 3)
        )
        diagnostics["target_interchange_mw"] = (
            None if pd.isna(target_row.get("ahead_interchange")) else round(float(target_row.get("ahead_interchange")), 3)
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


def report_supply_rows(target_date: str) -> list[dict[str, Any]]:
    target_date = normalize_date(target_date)
    with get_engine().connect() as conn:
        factors = _load_target_factors_with_fallback(conn, target_date)
    if factors.empty:
        return []
    rows = []
    for _, row in factors.iterrows():
        rows.append(
            {
                "hour": int(row["hour"]),
                "load_forecast_mw": row.get("ahead_load"),
                "new_energy_forecast_mw": row.get("ahead_renewable"),
                "interchange_forecast_mw": row.get("ahead_interchange"),
                "nonmarket_genunit_mw": row.get("ahead_nomarket"),
                "bidding_space_mw": row.get("bidding_space"),
            }
        )
    return rows
