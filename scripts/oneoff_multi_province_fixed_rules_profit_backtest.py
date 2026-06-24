#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import signal
import sys
import traceback
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.oneoff_multi_province_auto_best_profit_backtest import (  # noqa: E402
    DEFAULT_RULE,
    PROVINCE_SLUGS,
    RuleSelection,
    actual_fields,
    build_trade_record,
    choose_provinces,
    choose_timepoints,
    date_range,
    direction_accuracy,
    empty_record,
    field_label,
    mean,
    parse_date,
    profit_factor,
    query_prediction_batch,
    safe_float,
    subtract_months,
    summarize_records,
    value_label,
    win_rate,
    write_csv,
    write_json,
)
from risk_skills.risk_query_skill import actual_directions_for_date  # noqa: E402
from risk_skills import province_router  # noqa: E402


FIXED_RULES = ["A", "B", "C", "D", "E"]
PNL_MODE = "direction_spread"
PNL_CAVEAT = "本次收益为方向收益代理指标，公式为 方向收益 = 预测方向系数 × 实际价差，不代表最终真实交易结算收益。"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="一次性离线生成多省份 A/B/C/D/E 固定规则方向收益与方向准确率。")
    parser.add_argument("--province", default="all", help="all / 宁夏 / 新疆 / 山东 / 甘肃 / 河北南网")
    parser.add_argument("--start-date", default="2026-03-01", help="YYYY-MM-DD")
    parser.add_argument("--end-date", default="2026-05-31", help="YYYY-MM-DD")
    parser.add_argument("--timepoint", default="all", help="all 或 14:00")
    parser.add_argument("--rules", default="A,B,C,D,E", help="逗号分隔规则 ID，默认 A,B,C,D,E")
    parser.add_argument("--query-timeout-seconds", type=int, default=30, help="单日单规则查询超时秒数，默认 30")
    parser.add_argument("--day-timeout-seconds", type=int, default=180, help="单日多规则子进程硬超时秒数，默认 180")
    parser.add_argument(
        "--run-ens-rule",
        action="store_true",
        help="实际执行 E/ENS 气象规则。默认不执行，以避免离线批量任务被 ENS 气象库慢查询拖死。",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "outputs" / "multi_province_fixed_rules_profit_backtest"),
    )
    return parser.parse_args()


class QueryTimeoutError(TimeoutError):
    pass


def _timeout_handler(signum, frame):  # noqa: ARG001
    raise QueryTimeoutError("单日单规则查询超过超时限制")


def query_prediction_batch_with_timeout(
    province: str,
    day: str,
    timepoints: list[str],
    selection: RuleSelection,
    timeout_seconds: int,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    previous = signal.signal(signal.SIGALRM, _timeout_handler)
    signal.alarm(max(1, int(timeout_seconds)))
    try:
        return query_prediction_batch(province, day, timepoints, selection)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def find_available_end_date(province: str, latest: date) -> date | None:
    for offset in range(0, 180):
        candidate = latest.fromordinal(latest.toordinal() - offset)
        try:
            actuals = actual_directions_for_date(candidate.strftime("%Y-%m-%d"), province)
        except Exception:
            continue
        if actuals:
            return candidate
    return None


def display_timepoint(hour: Any) -> str:
    try:
        return f"{int(hour):02d}:00"
    except (TypeError, ValueError):
        return str(hour or "")


def bulk_actuals_by_date(province: str, start_date: str, end_date: str) -> tuple[dict[str, dict[str, dict[str, Any]]], list[str]]:
    warnings: list[str] = []
    try:
        adapter = province_router.get_adapter(province)
        with adapter.get_engine().connect() as conn:
            prices = adapter._load_prices(conn, start_date, end_date)  # noqa: SLF001
        if prices.empty:
            return {}, [f"{province} {start_date}~{end_date} 批量真实价格读取为空"]
        out: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for _, row in prices.dropna(subset=["dayahead_price", "realtime_price"]).iterrows():
            day = str(row["date"])
            if " " in day:
                day = day.split(" ", 1)[0]
            timepoint = display_timepoint(row["hour"])
            dayahead = safe_float(row["dayahead_price"])
            realtime = safe_float(row["realtime_price"])
            if dayahead is None or realtime is None:
                continue
            spread = dayahead - realtime
            if spread > 0:
                actual_direction = "positive"
            elif spread < 0:
                actual_direction = "negative"
            else:
                actual_direction = "neutral"
            out[day][timepoint] = {
                "target_date": day,
                "timepoint": timepoint,
                "dayahead_price": dayahead,
                "realtime_price": realtime,
                "spread": spread,
                "actual_direction": actual_direction,
            }
        return dict(out), warnings
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"{province} {start_date}~{end_date} 批量真实价格读取失败：{type(exc).__name__}: {exc}")
        return {}, warnings


def load_actuals_window(province: str, days: list[str]) -> tuple[dict[str, dict[str, dict[str, Any]]], list[str]]:
    if not days:
        return {}, []
    actuals, warnings = bulk_actuals_by_date(province, days[0], days[-1])
    missing_days = [day for day in days if day not in actuals]
    if len(missing_days) <= max(3, len(days) // 10):
        for day in missing_days:
            try:
                actuals[day] = actual_directions_for_date(day, province)
            except Exception as exc:  # noqa: BLE001
                actuals[day] = {}
                warnings.append(f"{day} 真实日前/实时价格读取失败：{type(exc).__name__}: {exc}")
    elif missing_days:
        warnings.append(f"批量真实价格缺失日期较多：{len(missing_days)}/{len(days)}，不再逐日补读以避免连接风暴。")
        for day in missing_days:
            actuals.setdefault(day, {})
    return actuals, warnings


def normalize_rules(value: str) -> list[str]:
    rules = [part.strip().upper() for part in str(value or "").split(",") if part.strip()]
    return rules or FIXED_RULES


def _trade_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        r
        for r in records
        if r.get("predicted_direction") in {"positive", "negative"} and r.get("strategy_pnl") is not None
    ]


def _pnl_values(records: list[dict[str, Any]]) -> list[float]:
    return [float(r["strategy_pnl"]) for r in _trade_records(records) if safe_float(r.get("strategy_pnl")) is not None]


def summarize_scope(
    province: str,
    selected_rule: str,
    records: list[dict[str, Any]],
    start_date: str,
    end_date: str,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    warnings = warnings or []
    total = len(records)
    trades = _trade_records(records)
    pnl_values = _pnl_values(records)
    actual_missing_rate = round(sum(1 for r in records if r.get("actual_missing") is True) / total, 6) if total else 1.0
    zero_spread_rate = round(sum(1 for r in records if r.get("zero_spread") is True) / total, 6) if total else 0.0
    insufficient_sample_rate = (
        round(sum(1 for r in records if r.get("predicted_direction") == "insufficient") / total, 6) if total else None
    )
    if not records or not trades or actual_missing_rate >= 1.0:
        result_status = "unavailable"
        status_reason = "无可交易方向记录，或真实价格全部缺失。"
    elif actual_missing_rate >= 0.3 or zero_spread_rate >= 0.2 or (insufficient_sample_rate or 0) >= 0.5:
        result_status = "partial"
        status_reason = "可形成部分收益回看，但存在价格缺失、0 价差或样本不足问题。"
    else:
        result_status = "available"
        status_reason = "数据基本可用，能形成方向收益回看结论。"
    return {
        "province": province,
        "selected_rule": selected_rule,
        "rule_source": "fixed",
        "result_status": result_status,
        "status_reason": status_reason,
        "start_date": start_date,
        "end_date": end_date,
        "pnl_mode": PNL_MODE,
        "total_pnl": round(sum(pnl_values), 6) if pnl_values else None,
        "direction_accuracy": direction_accuracy(records),
        "win_rate": win_rate(records),
        "trade_count": len(trades),
        "avg_pnl_per_trade": mean(pnl_values),
        "max_gain": round(max(pnl_values), 6) if pnl_values else None,
        "max_loss": round(min(pnl_values), 6) if pnl_values else None,
        "profit_factor": profit_factor(records),
        "insufficient_sample_rate": insufficient_sample_rate,
        "actual_missing_rate": actual_missing_rate,
        "zero_spread_rate": zero_spread_rate,
        "warning_summary": "；".join(sorted(set(warnings))),
    }


def monthly_rows(province: str, selected_rule: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        target_date = str(record.get("target_date") or "")
        grouped[target_date[:7] if len(target_date) >= 7 else "-"].append(record)
    rows = []
    for month, scoped in sorted(grouped.items()):
        dates = sorted({str(r.get("target_date") or "") for r in scoped if r.get("target_date")})
        row = summarize_scope(
            province,
            selected_rule,
            scoped,
            dates[0] if dates else "",
            dates[-1] if dates else "",
        )
        row["month"] = month
        rows.append(row)
    return rows


def write_summary_md(path: Path, total_rows: list[dict[str, Any]], monthly: list[dict[str, Any]], args: argparse.Namespace) -> None:
    lines = [
        "# 多省份 A/B/C/D/E 固定规则方向收益与方向准确率",
        "",
        f"- 回测窗口：{args.start_date} 至 {args.end_date}",
        f"- 省份：{args.province}",
        f"- 规则：{args.rules}",
        f"- {PNL_CAVEAT}",
        "- 本结果用于离线汇报对比，不新增前端页面，不修改线上 Risk Skill、Harness 或收益公式。",
        "",
        "## 总回测期结果",
        "",
        "| 省份 | 规则 | 状态 | 策略收益 | 方向准确率 | 交易次数 | 样本不足率 | 零价差率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in total_rows:
        lines.append(
            f"| {row['province']} | {row['selected_rule']} | {value_label('result_status', row['result_status'])} | "
            f"{row['total_pnl']} | {row['direction_accuracy']} | {row['trade_count']} | "
            f"{row['insufficient_sample_rate']} | {row['zero_spread_rate']} |"
        )
    lines.extend(
        [
            "",
            "## 月度结果",
            "",
            "| 省份 | 月份 | 规则 | 策略收益 | 方向准确率 | 交易次数 | 状态 |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in monthly:
        lines.append(
            f"| {row['province']} | {row['month']} | {row['selected_rule']} | {row['total_pnl']} | "
            f"{row['direction_accuracy']} | {row['trade_count']} | {value_label('result_status', row['result_status'])} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


TOTAL_FIELDS = [
    "province",
    "selected_rule",
    "rule_source",
    "result_status",
    "status_reason",
    "start_date",
    "end_date",
    "pnl_mode",
    "total_pnl",
    "direction_accuracy",
    "win_rate",
    "trade_count",
    "avg_pnl_per_trade",
    "max_gain",
    "max_loss",
    "profit_factor",
    "insufficient_sample_rate",
    "actual_missing_rate",
    "zero_spread_rate",
    "warning_summary",
]

MONTHLY_FIELDS = [
    "province",
    "month",
    "selected_rule",
    "rule_source",
    "result_status",
    "start_date",
    "end_date",
    "total_pnl",
    "direction_accuracy",
    "win_rate",
    "trade_count",
    "avg_pnl_per_trade",
    "max_gain",
    "max_loss",
    "profit_factor",
    "insufficient_sample_rate",
    "actual_missing_rate",
    "zero_spread_rate",
]

TRADE_FIELDS = [
    "province",
    "target_date",
    "timepoint",
    "selected_rule",
    "rule_source",
    "prob_positive",
    "prob_negative",
    "direction_level",
    "predicted_direction",
    "actual_dayahead_price",
    "actual_realtime_price",
    "actual_spread",
    "actual_direction",
    "strategy_pnl",
    "is_profitable",
    "sample_count",
    "source",
    "fallback_reason",
    "actual_missing",
    "zero_spread",
    "diagnostics_summary",
]


def run_province_rule(
    province: str,
    rule_id: str,
    days: list[str],
    timepoints: list[str],
    actuals_by_date: dict[str, dict[str, dict[str, Any]]],
    timeout_seconds: int,
    run_ens_rule: bool,
) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    selection = RuleSelection(rule_id, "fixed", f"固定规则 {rule_id} 对比回测")
    records: list[dict[str, Any]] = []
    if rule_id.upper().startswith("E") and not run_ens_rule:
        reason = "E 规则依赖 ENS 气象相似查询；当前离线批量任务默认不执行 ENS 慢查询，已标记为不可用。使用 --run-ens-rule 可强制执行。"
        warnings.append(reason)
        for day in days:
            actuals = actuals_by_date.get(day) or {}
            for timepoint in timepoints:
                records.append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), reason))
        return records, warnings

    for day_index, day in enumerate(days):
        actuals = actuals_by_date.get(day) or {}
        try:
            response, items_by_timepoint = query_prediction_batch_with_timeout(
                province,
                day,
                timepoints,
                selection,
                timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
            warnings.append(f"{day} rule={rule_id} 查询失败：{error}")
            for timepoint in timepoints:
                records.append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), error))
            if isinstance(exc, QueryTimeoutError) and rule_id.upper().startswith("E"):
                remaining_days = days[day_index + 1 :]
                timeout_reason = f"E 规则 ENS 气象查询超过 {timeout_seconds} 秒，后续日期不再重复执行。"
                warnings.append(timeout_reason)
                for remaining_day in remaining_days:
                    remaining_actuals = actuals_by_date.get(remaining_day) or {}
                    for timepoint in timepoints:
                        records.append(
                            empty_record(
                                province,
                                remaining_day,
                                timepoint,
                                selection,
                                remaining_actuals.get(timepoint),
                                timeout_reason,
                            )
                        )
                break
            continue
        for timepoint in timepoints:
            records.append(
                build_trade_record(
                    province,
                    day,
                    timepoint,
                    selection,
                    response,
                    items_by_timepoint.get(timepoint, {}),
                    actuals.get(timepoint),
                )
            )
    return records, warnings


def run_province_rules_cached_by_day(
    province: str,
    rules: list[str],
    days: list[str],
    timepoints: list[str],
    actuals_by_date: dict[str, dict[str, dict[str, Any]]],
    timeout_seconds: int,
    run_ens_rule: bool,
    day_timeout_seconds: int,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[str]]]:
    records_by_rule: dict[str, list[dict[str, Any]]] = {rule_id: [] for rule_id in rules}
    warnings_by_rule: dict[str, list[str]] = {rule_id: [] for rule_id in rules}
    selections = {
        rule_id: RuleSelection(rule_id, "fixed", f"固定规则 {rule_id} 对比回测")
        for rule_id in rules
    }
    skipped_ens = {rule_id for rule_id in rules if rule_id.upper().startswith("E") and not run_ens_rule}
    for rule_id in skipped_ens:
        warnings_by_rule[rule_id].append(
            "E 规则依赖 ENS 气象相似查询；当前离线批量任务默认不执行 ENS 慢查询，已标记为不可用。使用 --run-ens-rule 可强制执行。"
        )

    ctx = mp.get_context("fork")

    for day_index, day in enumerate(days, start=1):
        if day_index == 1 or day_index % 10 == 0 or day_index == len(days):
            print(f"[fixed-rules] province={province} day={day} ({day_index}/{len(days)})", flush=True)
        actuals = actuals_by_date.get(day) or {}
        queue = ctx.Queue()
        process = ctx.Process(
            target=_run_day_rules_worker,
            args=(queue, province, day, rules, timepoints, actuals, timeout_seconds, run_ens_rule),
        )
        process.start()
        process.join(max(1, int(day_timeout_seconds)))
        if process.is_alive():
            process.terminate()
            process.join(5)
            reason = f"{day} 单日多规则计算超过 {day_timeout_seconds} 秒，已跳过该日。"
            for rule_id in rules:
                warnings_by_rule[rule_id].append(reason)
                selection = selections[rule_id]
                for timepoint in timepoints:
                    records_by_rule[rule_id].append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), reason))
            continue
        if process.exitcode != 0:
            reason = f"{day} 单日多规则子进程异常退出 exitcode={process.exitcode}"
            for rule_id in rules:
                warnings_by_rule[rule_id].append(reason)
                selection = selections[rule_id]
                for timepoint in timepoints:
                    records_by_rule[rule_id].append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), reason))
            continue
        try:
            payload = queue.get_nowait()
        except Exception as exc:  # noqa: BLE001
            reason = f"{day} 单日多规则子进程未返回结果：{type(exc).__name__}: {exc}"
            for rule_id in rules:
                warnings_by_rule[rule_id].append(reason)
                selection = selections[rule_id]
                for timepoint in timepoints:
                    records_by_rule[rule_id].append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), reason))
            continue
        for rule_id, scoped_records in (payload.get("records_by_rule") or {}).items():
            records_by_rule.setdefault(rule_id, []).extend(scoped_records)
        for rule_id, scoped_warnings in (payload.get("warnings_by_rule") or {}).items():
            warnings_by_rule.setdefault(rule_id, []).extend(scoped_warnings)
    return records_by_rule, warnings_by_rule


def _run_day_rules_worker(
    queue,
    province: str,
    day: str,
    rules: list[str],
    timepoints: list[str],
    actuals: dict[str, dict[str, Any]],
    timeout_seconds: int,
    run_ens_rule: bool,
) -> None:
    records_by_rule: dict[str, list[dict[str, Any]]] = {rule_id: [] for rule_id in rules}
    warnings_by_rule: dict[str, list[str]] = {rule_id: [] for rule_id in rules}
    for rule_id in rules:
        selection = RuleSelection(rule_id, "fixed", f"固定规则 {rule_id} 对比回测")
        if rule_id.upper().startswith("E") and not run_ens_rule:
            reason = "E 规则依赖 ENS 气象相似查询；当前离线批量任务默认不执行 ENS 慢查询，已标记为不可用。使用 --run-ens-rule 可强制执行。"
            warnings_by_rule[rule_id].append(reason)
            for timepoint in timepoints:
                records_by_rule[rule_id].append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), reason))
            continue
        try:
            response, items_by_timepoint = query_prediction_batch_with_timeout(
                province,
                day,
                timepoints,
                selection,
                timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
            warnings_by_rule[rule_id].append(f"{day} rule={rule_id} 查询失败：{error}")
            for timepoint in timepoints:
                records_by_rule[rule_id].append(empty_record(province, day, timepoint, selection, actuals.get(timepoint), error))
            continue
        for timepoint in timepoints:
            records_by_rule[rule_id].append(
                build_trade_record(
                    province,
                    day,
                    timepoint,
                    selection,
                    response,
                    items_by_timepoint.get(timepoint, {}),
                    actuals.get(timepoint),
                )
            )
    queue.put({"records_by_rule": records_by_rule, "warnings_by_rule": warnings_by_rule})


def main() -> int:
    args = parse_args()
    output_root = Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    provinces = choose_provinces(args.province)
    rules = normalize_rules(args.rules)
    start = parse_date(args.start_date)
    end = parse_date(args.end_date)
    days = date_range(start, end)
    timepoints = choose_timepoints(args.timepoint)

    all_total_rows: list[dict[str, Any]] = []
    all_monthly_rows: list[dict[str, Any]] = []

    for province in provinces:
        slug = PROVINCE_SLUGS[province]
        province_dir = output_root / slug
        province_dir.mkdir(parents=True, exist_ok=True)
        print(f"[fixed-rules] province={province} loading actuals", flush=True)
        actuals_by_date, actual_warnings = load_actuals_window(province, days)
        province_total_rows: list[dict[str, Any]] = []
        province_monthly_rows: list[dict[str, Any]] = []
        province_trade_rows: list[dict[str, Any]] = []

        records_by_rule, warnings_by_rule = run_province_rules_cached_by_day(
            province,
            rules,
            days,
            timepoints,
            actuals_by_date,
            args.query_timeout_seconds,
            args.run_ens_rule,
            args.day_timeout_seconds,
        )
        for rule_id in rules:
            print(f"[fixed-rules] province={province} summarizing rule={rule_id}", flush=True)
            records = records_by_rule.get(rule_id, [])
            warnings = [*actual_warnings, *(warnings_by_rule.get(rule_id) or [])]
            total = summarize_scope(province, rule_id, records, args.start_date, args.end_date, warnings)
            monthly = monthly_rows(province, rule_id, records)
            province_total_rows.append(total)
            province_monthly_rows.extend(monthly)
            province_trade_rows.extend(records)
            all_total_rows.append(total)
            all_monthly_rows.extend(monthly)

        write_csv(province_dir / "rule_total_summary.csv", province_total_rows, TOTAL_FIELDS)
        write_csv(province_dir / "rule_monthly_summary.csv", province_monthly_rows, MONTHLY_FIELDS)
        write_csv(province_dir / "rule_trade_records.csv", province_trade_rows, TRADE_FIELDS)
        write_json(
            province_dir / "summary.json",
            {
                "province": province,
                "start_date": args.start_date,
                "end_date": args.end_date,
                "rules": rules,
                "total_summary": province_total_rows,
                "monthly_summary": province_monthly_rows,
            },
        )

    write_csv(output_root / "all_rules_total_summary.csv", all_total_rows, TOTAL_FIELDS)
    write_csv(output_root / "all_rules_monthly_summary.csv", all_monthly_rows, MONTHLY_FIELDS)
    write_summary_md(output_root / "all_rules_summary.md", all_total_rows, all_monthly_rows, args)
    print(f"[fixed-rules] output_dir={output_root}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
