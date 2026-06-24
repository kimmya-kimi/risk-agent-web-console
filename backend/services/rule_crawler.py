from __future__ import annotations

from pathlib import Path
from typing import Any

from . import evidence_store


def import_rule_record(payload: dict[str, Any]) -> dict[str, Any]:
    return evidence_store.save_rule_record(payload)


def import_rule_from_text_file(path: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    file_path = Path(path).expanduser()
    if not file_path.exists():
        return {
            "status": "error",
            "message": f"本地规则文件不存在：{file_path}",
        }
    content = file_path.read_text(encoding="utf-8", errors="replace")
    metadata = metadata or {}
    record = evidence_store.save_rule_record(
        {
            **metadata,
            "title": metadata.get("title") or file_path.stem,
            "source_name": metadata.get("source_name") or "local_file",
            "source_type": metadata.get("source_type") or "manual",
            "content_summary": metadata.get("content_summary") or content[:1200],
            "tags": metadata.get("tags") or ["本地导入"],
        }
    )
    return {
        "status": "imported",
        "record": record,
    }


def crawl_rule_sources(params: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "status": "not_connected",
        "message": "真实规则抓取尚未接入，当前支持手工导入和本地文件导入。",
        "params": params or {},
    }
