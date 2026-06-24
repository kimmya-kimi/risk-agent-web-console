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
MARKET_EVENTS_FILE = "market_events.jsonl"
_LOCK = threading.RLock()

EVENT_TYPES = {
    "market_rule_change",
    "price_limit_change",
    "renewable_policy",
    "tie_line_outage",
    "weather_extreme",
    "load_event",
    "generation_event",
    "trading_notice",
    "settlement_rule",
    "market_news",
    "other",
}
SOURCE_TYPES = {
    "manual",
    "official_notice",
    "news",
    "weather",
    "market_rule",
    "dispatch",
    "other",
}
IMPORTANCE_LEVELS = {"high", "medium", "low"}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _path() -> Path:
    STORE_ROOT.mkdir(parents=True, exist_ok=True)
    return STORE_ROOT / MARKET_EVENTS_FILE


def _read_events() -> list[dict[str, Any]]:
    path = _path()
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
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
                if isinstance(value, dict) and not value.get("_deleted"):
                    events.append(value)
    return events


def _write_events(events: list[dict[str, Any]]) -> None:
    path = _path()
    with _LOCK:
        with path.open("w", encoding="utf-8") as handle:
            for event in events:
                handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")


def _append_event(event: dict[str, Any]) -> None:
    path = _path()
    with _LOCK:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, (tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        if "," in value:
            return [item.strip() for item in value.split(",") if item.strip()]
        if value.strip():
            return [value.strip()]
    return []


def _normalize_province(value: Any) -> list[str] | str:
    if value is None:
        return "all"
    if isinstance(value, str) and value in {"", "all", "ALL", "全国"}:
        return "all"
    provinces = _as_list(value)
    return provinces or "all"


def _normalize_event(event: dict[str, Any], *, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    now = _now()
    event_type = str(event.get("event_type") or existing.get("event_type") if existing else event.get("event_type") or "other")
    if event_type not in EVENT_TYPES:
        event_type = "other"
    source_type = str(event.get("source_type") or existing.get("source_type") if existing else event.get("source_type") or "manual")
    if source_type not in SOURCE_TYPES:
        source_type = "other"
    importance = str(event.get("importance") or existing.get("importance") if existing else event.get("importance") or "medium")
    if importance not in IMPORTANCE_LEVELS:
        importance = "medium"

    base = dict(existing or {})
    base.update(event)
    return {
        "event_id": str(base.get("event_id") or f"mkt-{uuid.uuid4().hex[:16]}"),
        "event_date": str(base.get("event_date") or now[:10]).replace("/", "-"),
        "event_time": str(base.get("event_time")) if base.get("event_time") not in {None, ""} else None,
        "province": _normalize_province(base.get("province")),
        "market": str(base.get("market")) if base.get("market") not in {None, ""} else None,
        "event_type": event_type,
        "title": str(base.get("title") or "未命名市场事件"),
        "summary": str(base.get("summary") or ""),
        "source_name": str(base.get("source_name") or "manual"),
        "source_url": str(base.get("source_url")) if base.get("source_url") not in {None, ""} else None,
        "source_type": source_type,
        "importance": importance,
        "affected_factors": _as_list(base.get("affected_factors")),
        "tags": _as_list(base.get("tags")),
        "created_at": str(base.get("created_at") or now),
        "updated_at": now,
    }


def _event_matches_province(event: dict[str, Any], province: str | None) -> bool:
    if not province:
        return True
    event_province = event.get("province")
    if event_province == "all":
        return True
    if isinstance(event_province, list):
        return province in {str(item) for item in event_province}
    return str(event_province or "") in {province, "all"}


def _event_matches_factor(event: dict[str, Any], factors: list[str] | None) -> bool:
    if not factors:
        return True
    event_factors = {str(item) for item in event.get("affected_factors") or []}
    return bool(event_factors.intersection({str(item) for item in factors}))


def _event_in_date_range(event: dict[str, Any], start_date: str | None, end_date: str | None) -> bool:
    event_date = str(event.get("event_date") or "")
    if start_date and event_date < str(start_date).replace("/", "-"):
        return False
    if end_date and event_date > str(end_date).replace("/", "-"):
        return False
    return True


def _sort_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        events,
        key=lambda item: (
            str(item.get("event_date") or ""),
            str(item.get("event_time") or ""),
            str(item.get("updated_at") or ""),
        ),
        reverse=True,
    )


def save_market_event(event: dict[str, Any]) -> dict[str, Any]:
    normalized = _normalize_event(event)
    _append_event(normalized)
    return normalized


def list_market_events(filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    filters = filters or {}
    province = str(filters.get("province") or "") or None
    event_type = str(filters.get("event_type") or "") or None
    importance = str(filters.get("importance") or "") or None
    start_date = str(filters.get("start_date") or "") or None
    end_date = str(filters.get("end_date") or "") or None
    factors = _as_list(filters.get("factor") or filters.get("factors") or filters.get("affected_factors"))
    events = []
    for event in _read_events():
        try:
            if not _event_matches_province(event, province):
                continue
            if not _event_in_date_range(event, start_date, end_date):
                continue
            if event_type and str(event.get("event_type") or "") != event_type:
                continue
            if importance and str(event.get("importance") or "") != importance:
                continue
            if not _event_matches_factor(event, factors):
                continue
            events.append(event)
        except Exception:
            continue
    return _sort_events(events)


def get_market_events_for_context(
    province: str,
    start_date: str,
    end_date: str,
    factors: list[str] | None = None,
) -> list[dict[str, Any]]:
    return list_market_events(
        {
            "province": province,
            "start_date": start_date,
            "end_date": end_date,
            "factors": factors or [],
        }
    )


def update_market_event(event_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    events = _read_events()
    updated: dict[str, Any] | None = None
    for index, event in enumerate(events):
        if str(event.get("event_id") or "") != str(event_id):
            continue
        candidate = dict(patch or {})
        candidate["event_id"] = event["event_id"]
        updated = _normalize_event(candidate, existing=event)
        events[index] = updated
        break
    if updated is None:
        return {"event_id": event_id, "updated": False, "error": "market event not found"}
    _write_events(events)
    return {**updated, "updated": True}


def delete_market_event(event_id: str) -> dict[str, Any]:
    events = _read_events()
    kept = [event for event in events if str(event.get("event_id") or "") != str(event_id)]
    deleted = len(kept) != len(events)
    if deleted:
        _write_events(kept)
    return {
        "event_id": event_id,
        "deleted": deleted,
    }
