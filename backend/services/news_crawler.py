from __future__ import annotations

import html
import re
import uuid
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from . import evidence_store

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "evidence_sources.yaml"


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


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
        return [value.strip()] if value.strip() else []
    return [str(value).strip()] if str(value).strip() else []


def _normal_date(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    return str(value).replace("/", "-")[:10]


def _in_range(value: str | None, start_date: str | None, end_date: str | None) -> bool:
    if not value:
        return True
    if start_date and value < start_date:
        return False
    if end_date and value > end_date:
        return False
    return True


def _load_yaml_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"news_sources": []}
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        return data if isinstance(data, dict) else {"news_sources": []}
    except Exception:
        return _parse_news_sources_fallback(text)


def _parse_news_sources_fallback(text: str) -> dict[str, Any]:
    """Small YAML subset parser for the local evidence_sources.yaml shape."""
    lines = text.splitlines()
    in_news = False
    sources: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    current_list_key: str | None = None
    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "news_sources:":
            in_news = True
            current = None
            continue
        if stripped.endswith(":") and not raw.startswith(" ") and stripped != "news_sources:":
            in_news = False
        if not in_news:
            continue
        if stripped.startswith("- ") and ":" in stripped:
            if current:
                sources.append(current)
            current = {}
            current_list_key = None
            key, value = stripped[2:].split(":", 1)
            current[key.strip()] = _parse_yaml_scalar(value.strip())
            continue
        if current is None:
            continue
        if stripped.startswith("- ") and current_list_key:
            current.setdefault(current_list_key, []).append(_parse_yaml_scalar(stripped[2:].strip()))
            continue
        if ":" in stripped:
            key, value = stripped.split(":", 1)
            key = key.strip()
            value = value.strip()
            if value == "":
                current[key] = []
                current_list_key = key
            else:
                current[key] = _parse_yaml_scalar(value)
                current_list_key = None
    if current:
        sources.append(current)
    return {"news_sources": sources}


def _parse_yaml_scalar(value: str) -> Any:
    value = value.strip()
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item.strip()) for item in inner.split(",")]
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    try:
        return int(value)
    except ValueError:
        return value


class _AnchorParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self._href: str | None = None
        self._parts: list[str] = []
        self.items: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        attrs_map = dict(attrs)
        href = attrs_map.get("href")
        if not href:
            return
        self._href = urljoin(self.base_url, href)
        self._parts = []

    def handle_data(self, data: str) -> None:
        if self._href:
            self._parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or not self._href:
            return
        title = re.sub(r"\s+", " ", html.unescape("".join(self._parts))).strip()
        if title:
            self.items.append({"title": title, "source_url": self._href})
        self._href = None
        self._parts = []


def _fetch_html(url: str, timeout: int = 10) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 risk-agent-news-crawler/1.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        body = response.read()
        charset = response.headers.get_content_charset() or "utf-8"
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        try:
            return body.decode("utf-8", errors="replace")
        except UnicodeDecodeError:
            return body.decode("gb18030", errors="replace")


def _extract_date(*values: str | None) -> str | None:
    joined = " ".join(value or "" for value in values)
    patterns = [
        r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})",
        r"(20\d{2})(\d{2})(\d{2})",
    ]
    for pattern in patterns:
        match = re.search(pattern, joined)
        if match:
            year, month, day = match.groups()
            return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    return None


def _keyword_match(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return True
    return any(keyword and keyword in text for keyword in keywords)


def _province_match(source_config: dict[str, Any], province: str | None) -> bool:
    if not province:
        return True
    provinces = _as_list(source_config.get("province"))
    return not provinces or "all" in provinces or province in provinces


def _classify_news(title: str, summary: str = "") -> tuple[str, list[str], str]:
    text = f"{title} {summary}"
    checks: list[tuple[list[str], str, list[str], str]] = [
        (["新能源", "风电", "光伏"], "renewable_event", ["renewable"], "medium"),
        (["现货", "电力交易", "市场规则", "结算"], "market_rule_change", ["price_rule", "settlement"], "medium"),
        (["联络线", "外送", "跨省"], "tie_line_event", ["tie_line"], "medium"),
        (["高温", "寒潮", "暴雨", "极端天气"], "weather_extreme", ["weather", "load"], "high"),
        (["机组", "检修", "火电"], "generation_event", ["thermal"], "medium"),
        (["价格", "电价", "价差"], "price_event", ["price"], "medium"),
        (["负荷", "用电"], "load_event", ["load"], "medium"),
    ]
    for keywords, event_type, factors, importance in checks:
        if any(keyword in text for keyword in keywords):
            return event_type, factors, importance
    return "other", [], "low"


def normalize_news_item(raw_item: dict[str, Any], source_config: dict[str, Any]) -> dict[str, Any]:
    title = str(raw_item.get("title") or "").strip()
    source_url = str(raw_item.get("source_url") or "").strip() or None
    publish_date = _normal_date(raw_item.get("publish_date")) or _extract_date(title, source_url)
    event_type, related_factors, importance = _classify_news(title, str(raw_item.get("content_summary") or ""))
    keywords = _as_list(source_config.get("keywords"))
    tags = sorted(set(keywords + related_factors))
    summary = str(raw_item.get("content_summary") or "").strip()
    if not summary:
        summary = "仅标题摘要，需进一步人工核验。"
    return {
        "news_id": str(raw_item.get("news_id") or f"news-{uuid.uuid4().hex[:16]}"),
        "title": title,
        "province": source_config.get("province") or "all",
        "market_type": source_config.get("market_type") or "power",
        "event_date": publish_date,
        "publish_date": publish_date,
        "source_name": source_config.get("source_name") or source_config.get("source_id") or "unknown",
        "source_url": source_url,
        "source_type": source_config.get("source_type") or "industry_news",
        "content_summary": summary,
        "event_type": event_type,
        "related_factors": related_factors,
        "tags": tags,
        "importance": importance,
        "verified_status": "unverified",
        "created_at": _now(),
        "updated_at": _now(),
    }


def crawl_single_news_source(source_config: dict[str, Any], filters: dict[str, Any] | None = None) -> dict[str, Any]:
    filters = filters or {}
    source_id = str(source_config.get("source_id") or "")
    source_name = str(source_config.get("source_name") or source_id or "unknown")
    if not source_config.get("enabled", False):
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "skipped",
            "fetched": 0,
            "saved": 0,
            "error": "source disabled",
            "news": [],
        }
    if str(source_config.get("source_type") or "") == "manual" or str(source_config.get("crawl_mode") or "") == "manual":
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "success",
            "fetched": 0,
            "saved": 0,
            "error": None,
            "news": [],
        }
    province = str(filters.get("province") or "") or None
    if not _province_match(source_config, province):
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "skipped",
            "fetched": 0,
            "saved": 0,
            "error": "province filter not matched",
            "news": [],
        }
    base_url = str(source_config.get("base_url") or "").strip()
    if not base_url:
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "failed",
            "fetched": 0,
            "saved": 0,
            "error": "base_url is empty",
            "news": [],
        }
    keywords = _as_list(filters.get("keywords")) or _as_list(source_config.get("keywords"))
    start_date = _normal_date(filters.get("start_date"))
    end_date = _normal_date(filters.get("end_date"))
    max_items = int(source_config.get("max_items") or 20)
    try:
        page = _fetch_html(base_url, timeout=10)
        parser = _AnchorParser(base_url)
        parser.feed(page)
        normalized: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for raw in parser.items:
            title = raw.get("title") or ""
            source_url = raw.get("source_url") or ""
            if source_url in seen_urls:
                continue
            seen_urls.add(source_url)
            if len(title) < 6:
                continue
            if not _keyword_match(title, keywords):
                continue
            item = normalize_news_item(raw, source_config)
            if not _in_range(str(item.get("publish_date") or item.get("event_date") or "") or None, start_date, end_date):
                continue
            normalized.append(item)
            if len(normalized) >= max_items:
                break
        saved: list[dict[str, Any]] = []
        saved_count = 0
        for item in normalized:
            record, created = evidence_store.save_news_event_dedup(item)
            saved.append(record)
            if created:
                saved_count += 1
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "success",
            "fetched": len(normalized),
            "saved": saved_count,
            "error": None,
            "news": saved,
        }
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "failed",
            "fetched": 0,
            "saved": 0,
            "error": f"{type(exc).__name__}: {exc}",
            "news": [],
        }
    except Exception as exc:  # Keep source-level failures isolated.
        return {
            "source_id": source_id,
            "source_name": source_name,
            "status": "failed",
            "fetched": 0,
            "saved": 0,
            "error": f"{type(exc).__name__}: {exc}",
            "news": [],
        }


def crawl_news_sources(config_path: str | None = None, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    filters = filters or {}
    config = _load_yaml_config(Path(config_path).expanduser() if config_path else DEFAULT_CONFIG_PATH)
    sources = config.get("news_sources") if isinstance(config.get("news_sources"), list) else []
    requested_ids = set(_as_list(filters.get("source_ids")))
    source_results = []
    news: list[dict[str, Any]] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        if requested_ids and str(source.get("source_id") or "") not in requested_ids:
            continue
        result = crawl_single_news_source(source, filters)
        source_results.append({key: value for key, value in result.items() if key != "news"})
        news.extend(result.get("news") or [])
    failed = [item for item in source_results if item.get("status") == "failed"]
    successful = [item for item in source_results if item.get("status") == "success"]
    status = "completed" if successful and not failed else "partial" if successful else "failed"
    return {
        "status": status,
        "total_fetched": sum(int(item.get("fetched") or 0) for item in source_results),
        "total_saved": sum(int(item.get("saved") or 0) for item in source_results),
        "sources": source_results,
        "news": news,
    }


def crawler_status(config_path: str | None = None) -> dict[str, Any]:
    config = _load_yaml_config(Path(config_path).expanduser() if config_path else DEFAULT_CONFIG_PATH)
    sources = config.get("news_sources") if isinstance(config.get("news_sources"), list) else []
    return {
        "status": "configured",
        "source_count": len(sources),
        "enabled_sources": [
            {
                "source_id": str(source.get("source_id") or ""),
                "source_name": str(source.get("source_name") or ""),
                "enabled": bool(source.get("enabled")),
                "crawl_mode": str(source.get("crawl_mode") or ""),
            }
            for source in sources
            if isinstance(source, dict)
        ],
    }


def import_news_event(payload: dict[str, Any]) -> dict[str, Any]:
    return evidence_store.save_news_event(payload)


def import_news_from_text_file(path: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    file_path = Path(path).expanduser()
    if not file_path.exists():
        return {
            "status": "error",
            "message": f"本地新闻文件不存在：{file_path}",
        }
    content = file_path.read_text(encoding="utf-8", errors="replace")
    metadata = metadata or {}
    record = evidence_store.save_news_event(
        {
            **metadata,
            "title": metadata.get("title") or file_path.stem,
            "source_name": metadata.get("source_name") or "local_file",
            "source_type": metadata.get("source_type") or "manual",
            "content_summary": metadata.get("content_summary") or content[:1200],
            "event_type": metadata.get("event_type") or "other",
            "tags": metadata.get("tags") or ["本地导入"],
        }
    )
    return {
        "status": "imported",
        "record": record,
    }
