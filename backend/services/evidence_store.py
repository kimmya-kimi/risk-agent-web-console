from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
STORE_ROOT = Path(os.getenv("RUNTIME_STORE_DIR") or PROJECT_ROOT / "runtime_store")
EVIDENCE_ROOT = STORE_ROOT / "evidence"

MARKET_RULES = "market_rules.jsonl"
MARKET_NEWS = "market_news.jsonl"
ATTRIBUTION_EVIDENCE = "attribution_evidence.jsonl"
ATTRIBUTION_VALIDATION_RESULTS = "attribution_validation_results.jsonl"

RULE_SOURCE_TYPES = {"official_rule", "exchange_notice", "policy_file", "manual"}
NEWS_SOURCE_TYPES = {"industry_news", "official_notice", "weather", "dispatch", "manual"}
NEWS_EVENT_TYPES = {
    "market_rule_change",
    "renewable_event",
    "tie_line_event",
    "weather_extreme",
    "load_event",
    "generation_event",
    "price_event",
    "other",
}
EVIDENCE_TYPES = {"rule", "news", "data_validation", "backtest", "diagnostics"}
SUPPORT_LEVELS = {"strong", "medium", "weak", "conflicting"}
IMPORTANCE_LEVELS = {"high", "medium", "low"}
VERIFIED_STATUSES = {"unverified", "verified", "deprecated"}

_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def ensure_store() -> None:
    EVIDENCE_ROOT.mkdir(parents=True, exist_ok=True)


def _path(filename: str) -> Path:
    ensure_store()
    return EVIDENCE_ROOT / filename


def _append_jsonl(filename: str, record: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        with _path(filename).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    return record


def _read_jsonl(filename: str) -> list[dict[str, Any]]:
    path = _path(filename)
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with _LOCK:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    records.append(value)
    return records


def _write_jsonl(filename: str, records: list[dict[str, Any]]) -> None:
    with _LOCK:
        with _path(filename).open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str) and value == "":
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, (tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        if "," in value:
            return [item.strip() for item in value.split(",") if item.strip()]
        return [value.strip()] if value.strip() else []
    return [str(value)]


def _province(value: Any) -> list[str] | str:
    if value is None:
        return "all"
    if isinstance(value, str) and value in {"", "all", "ALL", "全国"}:
        return "all"
    provinces = _as_list(value)
    if any(item in {"all", "ALL", "全国"} for item in provinces):
        return "all"
    return provinces or "all"


def _choice(value: Any, allowed: set[str], default: str) -> str:
    text = str(value or default)
    return text if text in allowed else default


def _normalize_date(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    return str(value).replace("/", "-")[:10]


def _contains_keyword(record: dict[str, Any], keyword: str | None) -> bool:
    if not keyword:
        return True
    needle = str(keyword).lower()
    haystack = " ".join(
        [
            str(record.get("title") or ""),
            str(record.get("content_summary") or ""),
            " ".join(_as_list(record.get("tags"))),
            " ".join(_as_list(record.get("related_factors"))),
            json.dumps(record.get("key_clauses") or [], ensure_ascii=False),
        ]
    ).lower()
    return needle in haystack


def _matches_province(record: dict[str, Any], province: str | None) -> bool:
    if not province:
        return True
    record_province = record.get("province")
    if record_province == "all":
        return True
    if isinstance(record_province, list):
        if any(str(item) in {"all", "ALL", "全国"} for item in record_province):
            return True
        return province in {str(item) for item in record_province}
    return str(record_province or "") in {province, "all"}


def _matches_factor(record: dict[str, Any], factors: list[str]) -> bool:
    if not factors:
        return True
    record_factors = {str(item) for item in _as_list(record.get("related_factors"))}
    return bool(record_factors.intersection({str(item) for item in factors}))


def _in_range(value: str | None, start_date: str | None, end_date: str | None) -> bool:
    if not value:
        return True
    if start_date and value < str(start_date).replace("/", "-"):
        return False
    if end_date and value > str(end_date).replace("/", "-"):
        return False
    return True


def normalize_rule_record(payload: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    key_clauses = payload.get("key_clauses") if isinstance(payload.get("key_clauses"), list) else []
    normalized_clauses = []
    for index, clause in enumerate(key_clauses, start=1):
        if not isinstance(clause, dict):
            continue
        impact = str(clause.get("impact_direction") or "unknown")
        if impact not in {"positive_spread", "negative_spread", "uncertain", "unknown"}:
            impact = "unknown"
        normalized_clauses.append(
            {
                "clause_id": str(clause.get("clause_id") or f"clause-{index}"),
                "clause_text": str(clause.get("clause_text") or ""),
                "related_factors": _as_list(clause.get("related_factors")),
                "impact_direction": impact,
            }
        )
    return {
        "rule_id": str(payload.get("rule_id") or f"rule-{uuid.uuid4().hex[:16]}"),
        "title": str(payload.get("title") or "未命名市场规则"),
        "province": _province(payload.get("province")),
        "market_type": str(payload.get("market_type") or "spot"),
        "publish_date": _normalize_date(payload.get("publish_date")),
        "effective_date": _normalize_date(payload.get("effective_date")),
        "source_name": str(payload.get("source_name") or "manual"),
        "source_url": str(payload.get("source_url")) if payload.get("source_url") not in {None, ""} else None,
        "source_type": _choice(payload.get("source_type"), RULE_SOURCE_TYPES, "manual"),
        "content_summary": str(payload.get("content_summary") or ""),
        "key_clauses": normalized_clauses,
        "related_factors": _as_list(payload.get("related_factors")),
        "tags": _as_list(payload.get("tags")),
        "importance": _choice(payload.get("importance"), IMPORTANCE_LEVELS, "medium"),
        "verified_status": _choice(payload.get("verified_status"), VERIFIED_STATUSES, "unverified"),
        "created_at": str(payload.get("created_at") or now),
        "updated_at": now,
    }


def normalize_news_event(payload: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    return {
        "news_id": str(payload.get("news_id") or f"news-{uuid.uuid4().hex[:16]}"),
        "title": str(payload.get("title") or "未命名新闻事件"),
        "province": _province(payload.get("province")),
        "market_type": str(payload.get("market_type") or "power"),
        "event_date": _normalize_date(payload.get("event_date")) or now[:10],
        "publish_date": _normalize_date(payload.get("publish_date")),
        "source_name": str(payload.get("source_name") or "manual"),
        "source_url": str(payload.get("source_url")) if payload.get("source_url") not in {None, ""} else None,
        "source_type": _choice(payload.get("source_type"), NEWS_SOURCE_TYPES, "manual"),
        "content_summary": str(payload.get("content_summary") or ""),
        "event_type": _choice(payload.get("event_type"), NEWS_EVENT_TYPES, "other"),
        "related_factors": _as_list(payload.get("related_factors")),
        "tags": _as_list(payload.get("tags")),
        "importance": _choice(payload.get("importance"), IMPORTANCE_LEVELS, "medium"),
        "verified_status": _choice(payload.get("verified_status"), VERIFIED_STATUSES, "unverified"),
        "created_at": str(payload.get("created_at") or now),
        "updated_at": now,
    }


def save_rule_record(payload: dict[str, Any]) -> dict[str, Any]:
    return _append_jsonl(MARKET_RULES, normalize_rule_record(payload))


def save_news_event(payload: dict[str, Any]) -> dict[str, Any]:
    return _append_jsonl(MARKET_NEWS, normalize_news_event(payload))


def _news_dedupe_key(record: dict[str, Any]) -> tuple[str, str]:
    source_url = str(record.get("source_url") or "").strip()
    if source_url:
        return ("url", source_url)
    title = str(record.get("title") or "").strip()
    publish_date = str(record.get("publish_date") or record.get("event_date") or "").strip()
    return ("title_date", f"{title}|{publish_date}")


def save_news_event_dedup(payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    record = normalize_news_event(payload)
    new_key = _news_dedupe_key(record)
    records = list_news()
    for existing in records:
        if _news_dedupe_key(existing) == new_key:
            return existing, False
    return _append_jsonl(MARKET_NEWS, record), True


def save_attribution_evidence(payload: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    record = {
        "evidence_id": str(payload.get("evidence_id") or f"evd-{uuid.uuid4().hex[:16]}"),
        "hypothesis_id": str(payload.get("hypothesis_id")) if payload.get("hypothesis_id") not in {None, ""} else None,
        "evidence_type": _choice(payload.get("evidence_type"), EVIDENCE_TYPES, "data_validation"),
        "source_record_id": str(payload.get("source_record_id") or ""),
        "source_title": str(payload.get("source_title") or ""),
        "source_url": str(payload.get("source_url")) if payload.get("source_url") not in {None, ""} else None,
        "summary": str(payload.get("summary") or ""),
        "related_factors": _as_list(payload.get("related_factors")),
        "support_level": _choice(payload.get("support_level"), SUPPORT_LEVELS, "weak"),
        "created_at": str(payload.get("created_at") or now),
    }
    return _append_jsonl(ATTRIBUTION_EVIDENCE, record)


def save_attribution_validation_result(payload: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    status = str(payload.get("validation_status") or "inconclusive")
    if status not in {"validated", "rejected", "inconclusive"}:
        status = "inconclusive"
    record = {
        "validation_id": str(payload.get("validation_id") or f"evd-val-{uuid.uuid4().hex[:16]}"),
        "hypothesis_id": str(payload.get("hypothesis_id") or ""),
        "tested_rule": str(payload.get("tested_rule") or ""),
        "baseline_rule": str(payload.get("baseline_rule") or ""),
        "delta_total_pnl": payload.get("delta_total_pnl"),
        "delta_win_rate": payload.get("delta_win_rate"),
        "delta_profit_factor": payload.get("delta_profit_factor"),
        "delta_sample_coverage": payload.get("delta_sample_coverage"),
        "validation_status": status,
        "evidence_ids": _as_list(payload.get("evidence_ids")),
        "created_at": str(payload.get("created_at") or now),
    }
    return _append_jsonl(ATTRIBUTION_VALIDATION_RESULTS, record)


def list_rules() -> list[dict[str, Any]]:
    return _read_jsonl(MARKET_RULES)


def list_news() -> list[dict[str, Any]]:
    return _read_jsonl(MARKET_NEWS)


def get_news_event(news_id: str) -> dict[str, Any] | None:
    for item in list_news():
        if str(item.get("news_id") or "") == news_id:
            return item
    return None


def update_news_event(news_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    records = list_news()
    updated: dict[str, Any] | None = None
    editable = {
        "title",
        "province",
        "market_type",
        "event_date",
        "publish_date",
        "source_name",
        "source_url",
        "source_type",
        "content_summary",
        "event_type",
        "related_factors",
        "tags",
        "importance",
        "verified_status",
    }
    for index, record in enumerate(records):
        if str(record.get("news_id") or "") != news_id:
            continue
        merged = {**record, **{key: value for key, value in patch.items() if key in editable}}
        merged["news_id"] = record.get("news_id")
        merged["created_at"] = record.get("created_at")
        updated = normalize_news_event(merged)
        records[index] = updated
        break
    if updated is None:
        return {"news_id": news_id, "updated": False, "error": "news event not found"}
    _write_jsonl(MARKET_NEWS, records)
    return {"news_id": news_id, "updated": True, "record": updated}


def list_attribution_evidence(hypothesis_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    records = _read_jsonl(ATTRIBUTION_EVIDENCE)
    if hypothesis_id:
        records = [record for record in records if str(record.get("hypothesis_id") or "") == hypothesis_id]
    return list(reversed(records))[: max(1, int(limit or 100))]


def search_evidence(filters: dict[str, Any]) -> dict[str, Any]:
    province = str(filters.get("province") or "") or None
    market_type = str(filters.get("market_type") or "") or None
    keyword = str(filters.get("keyword") or "") or None
    source_type = str(filters.get("source_type") or "") or None
    importance = str(filters.get("importance") or "") or None
    verified_status = str(filters.get("verified_status") or "") or None
    event_type = str(filters.get("event_type") or "") or None
    start_date = _normalize_date(filters.get("start_date"))
    end_date = _normalize_date(filters.get("end_date"))
    factors = _as_list(filters.get("factor") or filters.get("factors") or filters.get("related_factors"))

    rules = []
    for rule in list_rules():
        if not _matches_province(rule, province):
            continue
        if market_type and str(rule.get("market_type") or "") != market_type:
            continue
        if source_type and str(rule.get("source_type") or "") != source_type:
            continue
        if importance and str(rule.get("importance") or "") != importance:
            continue
        if verified_status and str(rule.get("verified_status") or "") != verified_status:
            continue
        if not _matches_factor(rule, factors):
            continue
        date_value = str(rule.get("effective_date") or rule.get("publish_date") or "")
        if not _in_range(date_value, start_date, end_date):
            continue
        if not _contains_keyword(rule, keyword):
            continue
        rules.append(rule)

    news = []
    for item in list_news():
        if not _matches_province(item, province):
            continue
        if market_type and str(item.get("market_type") or "") != market_type:
            continue
        if source_type and str(item.get("source_type") or "") != source_type:
            continue
        if event_type and str(item.get("event_type") or "") != event_type:
            continue
        if importance and str(item.get("importance") or "") != importance:
            continue
        if verified_status and str(item.get("verified_status") or "") != verified_status:
            continue
        if not _matches_factor(item, factors):
            continue
        if not _in_range(str(item.get("event_date") or item.get("publish_date") or ""), start_date, end_date):
            continue
        if not _contains_keyword(item, keyword):
            continue
        news.append(item)

    rules = sorted(rules, key=lambda item: str(item.get("effective_date") or item.get("publish_date") or ""), reverse=True)
    news = sorted(news, key=lambda item: str(item.get("event_date") or item.get("publish_date") or ""), reverse=True)
    return {
        "rules": rules,
        "news": news,
        "total_rules": len(rules),
        "total_news": len(news),
    }


def list_news_events(filters: dict[str, Any]) -> dict[str, Any]:
    result = search_evidence(filters)
    limit_raw = filters.get("limit")
    try:
        limit = max(1, int(limit_raw)) if limit_raw not in {None, ""} else 100
    except (TypeError, ValueError):
        limit = 100
    news = result["news"][:limit]
    return {"news": news, "total": result["total_news"]}


def evidence_context(filters: dict[str, Any]) -> dict[str, Any]:
    result = search_evidence(filters)
    factors = set(_as_list(filters.get("factor") or filters.get("factors") or filters.get("related_factors")))
    data_validation = []
    for item in list_attribution_evidence(limit=50):
        if str(item.get("evidence_type") or "") != "data_validation":
            continue
        if factors and not set(_as_list(item.get("related_factors"))).intersection(factors):
            continue
        data_validation.append(item)
    return {
        "province": filters.get("province") or "",
        "start_date": filters.get("start_date") or "",
        "end_date": filters.get("end_date") or "",
        "rules": result["rules"],
        "news": result["news"],
        "data_validation": data_validation,
    }


def link_to_hypothesis(payload: dict[str, Any]) -> dict[str, Any]:
    hypothesis_id = str(payload.get("hypothesis_id") or "")
    evidence_items = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
    saved = []
    for item in evidence_items:
        if not isinstance(item, dict):
            continue
        saved.append(save_attribution_evidence({**item, "hypothesis_id": hypothesis_id}))
    return {
        "hypothesis_id": hypothesis_id,
        "linked_count": len(saved),
        "evidence": saved,
    }
