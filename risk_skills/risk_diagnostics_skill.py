from __future__ import annotations

from typing import Any

from .risk_query_skill import diagnose_risk


__all__ = ["diagnose_risk"]


def risk_diagnostics(params: dict[str, Any]) -> dict[str, Any]:
    return diagnose_risk(params)
