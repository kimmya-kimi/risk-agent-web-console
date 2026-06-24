from __future__ import annotations

from typing import Any

from .risk_query_skill import query_risk


def rerun_risk(params: dict[str, Any]) -> dict[str, Any]:
    return query_risk(params)
