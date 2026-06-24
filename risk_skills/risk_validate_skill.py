from __future__ import annotations

from typing import Any

from .risk_query_skill import actual_direction, query_risk


def validate_direction(params: dict[str, Any]) -> dict[str, Any]:
    result = query_risk(params)
    item = result["items"][0] if result.get("items") else None
    actual = actual_direction(params)
    if not item:
        return {**actual, "predicted_direction": "insufficient", "is_correct": False}
    if item["sample_count"] <= 0:
        predicted = "insufficient"
    elif float(item["prob_positive"]) > float(item["prob_negative"]):
        predicted = "positive"
    elif float(item["prob_negative"]) > float(item["prob_positive"]):
        predicted = "negative"
    else:
        predicted = "neutral"
    return {
        **actual,
        "prob_positive": item["prob_positive"],
        "prob_negative": item["prob_negative"],
        "sample_count": item["sample_count"],
        "predicted_direction": predicted,
        "is_correct": predicted == actual["actual_direction"] and predicted not in {"neutral", "insufficient"},
    }
