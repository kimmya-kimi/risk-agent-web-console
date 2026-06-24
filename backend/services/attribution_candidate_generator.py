from __future__ import annotations

from typing import Any


FEATURE_TO_AUTO_RULE = {
    "last_3_days_same_hour_positive_ratio": "AUTO_last_3_days_same_hour_positive_ratio",
    "recent_3d_positive_ratio": "AUTO_last_3_days_same_hour_positive_ratio",
    "last_7_days_same_hour_positive_ratio": "AUTO_last_7_days_same_hour_positive_ratio",
    "recent_7d_positive_ratio": "AUTO_last_7_days_same_hour_positive_ratio",
    "spread_sign_streak": "AUTO_spread_sign_streak",
    "spread_momentum": "AUTO_spread_momentum",
}


def _rule_from_patch(rule_patch: dict[str, Any]) -> str | None:
    explicit = str(rule_patch.get("candidate_rule_id") or "").strip()
    if explicit:
        return explicit
    features = rule_patch.get("add_features")
    if not isinstance(features, list):
        features = []
    mapped = []
    for feature in features:
        rule_id = FEATURE_TO_AUTO_RULE.get(str(feature))
        if rule_id:
            mapped.append(rule_id.removeprefix("AUTO_"))
    if mapped:
        return "AUTO_" + "+".join(mapped)
    weighted_feature = str(rule_patch.get("increase_weight") or rule_patch.get("feature") or "")
    return FEATURE_TO_AUTO_RULE.get(weighted_feature)


def candidate_rules_from_suggestions(
    suggestions: list[dict[str, Any]],
    baseline_rules: list[str] | None = None,
) -> list[str]:
    candidates: list[str] = []
    for rule in baseline_rules or []:
        text = str(rule or "").strip()
        if text and text not in candidates:
            candidates.append(text)
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        if suggestion.get("status") not in {None, "", "proposed", "testing"}:
            continue
        rule_patch = suggestion.get("rule_patch") if isinstance(suggestion.get("rule_patch"), dict) else {}
        rule_id = _rule_from_patch(rule_patch)
        if rule_id and rule_id not in candidates:
            candidates.append(rule_id)
    return candidates


def experiment_metadata_from_suggestions(suggestions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    metadata = []
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        rule_patch = suggestion.get("rule_patch") if isinstance(suggestion.get("rule_patch"), dict) else {}
        rule_id = _rule_from_patch(rule_patch)
        if not rule_id:
            continue
        metadata.append(
            {
                "hypothesis_id": suggestion.get("hypothesis_id") or "",
                "suggestion_id": suggestion.get("suggestion_id") or "",
                "tested_rule": rule_id,
                "baseline_rule": suggestion.get("baseline_rule") or "A",
                "reason": suggestion.get("reason") or "",
            }
        )
    return metadata
