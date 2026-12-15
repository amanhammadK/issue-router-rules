"""Policy loading and schema validation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from issue_router.models import (
    DEFAULT_SEVERITY_WEIGHTS,
    DEFAULT_SLA_MATRIX,
    DEFAULT_TIER_BOOSTS,
    MatchConditions,
    Policy,
    Rule,
    RuleAction,
)
from issue_router.yaml_subset import PolicyParseError, parse_yaml_or_json


class PolicyValidationError(ValueError):
    """Raised when a routing policy fails structural or strict validation."""


def _as_str_tuple(value: Any, field_name: str, lowercase: bool = False) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        raise PolicyValidationError(f"Field '{field_name}' must be a list of strings")
    result: list[str] = []
    for item in items:
        if not isinstance(item, (str, int, float)):
            raise PolicyValidationError(f"Field '{field_name}' contains non-string entry: {item!r}")
        text = str(item).strip()
        if text:
            result.append(text.lower() if lowercase else text)
    return tuple(result)


def _as_optional_str(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise PolicyValidationError(f"Field '{field_name}' must be a string")
    return value


def _as_optional_float(value: Any, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PolicyValidationError(f"Field '{field_name}' must be a number")
    return float(value)


def _parse_conditions(raw: Any, rule_id: str) -> MatchConditions:
    if raw is None:
        return MatchConditions()
    if not isinstance(raw, dict):
        raise PolicyValidationError(f"Rule '{rule_id}': 'when'/'conditions' must be a mapping")

    return MatchConditions(
        title_regex=_as_optional_str(raw.get("title_regex"), f"{rule_id}.title_regex"),
        body_regex=_as_optional_str(raw.get("body_regex"), f"{rule_id}.body_regex"),
        text_regex=_as_optional_str(raw.get("text_regex"), f"{rule_id}.text_regex"),
        labels_any=_as_str_tuple(raw.get("labels_any"), f"{rule_id}.labels_any", lowercase=True),
        labels_all=_as_str_tuple(raw.get("labels_all"), f"{rule_id}.labels_all", lowercase=True),
        labels_none=_as_str_tuple(raw.get("labels_none"), f"{rule_id}.labels_none", lowercase=True),
        paths_any=_as_str_tuple(raw.get("paths_any"), f"{rule_id}.paths_any"),
        paths_all=_as_str_tuple(raw.get("paths_all"), f"{rule_id}.paths_all"),
        customer_tiers=_as_str_tuple(
            raw.get("customer_tiers"), f"{rule_id}.customer_tiers", lowercase=True
        ),
        sources=_as_str_tuple(raw.get("sources"), f"{rule_id}.sources", lowercase=True),
        keywords=_as_str_tuple(raw.get("keywords"), f"{rule_id}.keywords"),
        keyword_profile=_as_optional_str(raw.get("keyword_profile"), f"{rule_id}.keyword_profile"),
        min_keyword_score=_as_optional_float(
            raw.get("min_keyword_score"), f"{rule_id}.min_keyword_score"
        ),
    )


def _parse_action(raw: Any, rule_id: str, default_severity: str) -> RuleAction:
    if not isinstance(raw, dict):
        raise PolicyValidationError(f"Rule '{rule_id}': 'assign'/'action' must be a mapping")
    team = raw.get("team")
    if not isinstance(team, str) or not team.strip():
        raise PolicyValidationError(f"Rule '{rule_id}': action must specify a non-empty 'team'")
    severity = raw.get("severity", default_severity)
    if not isinstance(severity, str) or not severity.strip():
        raise PolicyValidationError(f"Rule '{rule_id}': action 'severity' must be a string")
    sla_hours = _as_optional_float(raw.get("sla_hours"), f"{rule_id}.sla_hours")
    if sla_hours is not None and sla_hours <= 0:
        raise PolicyValidationError(f"Rule '{rule_id}': 'sla_hours' must be positive")
    priority_boost_raw = raw.get("priority_boost", 0)
    if isinstance(priority_boost_raw, bool) or not isinstance(priority_boost_raw, int):
        raise PolicyValidationError(f"Rule '{rule_id}': 'priority_boost' must be an integer")
    tags = _as_str_tuple(raw.get("tags"), f"{rule_id}.tags", lowercase=True)
    return RuleAction(
        team=team.strip(),
        severity=severity.strip().lower(),
        sla_hours=sla_hours,
        priority_boost=priority_boost_raw,
        tags=tags,
    )


def parse_policy_data(data: Any, strict: bool = True) -> Policy:
    """Validate and convert a parsed dictionary into a Policy instance.

    When `strict=False`, regex syntax, keyword-profile references, and duplicate
    rule IDs are deferred so `lint_policy` can report every diagnostic together.
    """
    if not isinstance(data, dict):
        raise PolicyValidationError("Policy root must be a YAML/JSON mapping")

    name = str(data.get("name") or "default-policy").strip()
    version = str(data.get("version") or "1.0").strip()

    defaults = data.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise PolicyValidationError("'defaults' must be a mapping")
    default_team = str(defaults.get("team", data.get("default_team", "triage"))).strip()
    default_severity = (
        str(defaults.get("severity", data.get("default_severity", "medium"))).strip().lower()
    )
    default_sla = _as_optional_float(
        defaults.get("sla_hours", data.get("default_sla_hours", 72.0)),
        "defaults.sla_hours",
    )
    if default_sla is None or default_sla <= 0:
        raise PolicyValidationError("'defaults.sla_hours' must be positive")

    severity_weights = dict(DEFAULT_SEVERITY_WEIGHTS)
    raw_weights = data.get("severity_weights")
    if raw_weights is not None:
        if not isinstance(raw_weights, dict):
            raise PolicyValidationError("'severity_weights' must be a mapping")
        for sev, weight in raw_weights.items():
            if isinstance(weight, bool) or not isinstance(weight, int):
                raise PolicyValidationError(f"severity_weights.{sev} must be an integer")
            severity_weights[str(sev).lower()] = weight

    tier_boosts = dict(DEFAULT_TIER_BOOSTS)
    raw_tiers = data.get("tier_boosts")
    if raw_tiers is not None:
        if not isinstance(raw_tiers, dict):
            raise PolicyValidationError("'tier_boosts' must be a mapping")
        for tier, boost in raw_tiers.items():
            if isinstance(boost, bool) or not isinstance(boost, int):
                raise PolicyValidationError(f"tier_boosts.{tier} must be an integer")
            tier_boosts[str(tier).lower()] = boost

    sla_matrix = {k: dict(v) for k, v in DEFAULT_SLA_MATRIX.items()}
    raw_sla = data.get("sla_matrix")
    if raw_sla is not None:
        if not isinstance(raw_sla, dict):
            raise PolicyValidationError("'sla_matrix' must be a mapping")
        for sev, tier_map in raw_sla.items():
            if not isinstance(tier_map, dict):
                raise PolicyValidationError(f"sla_matrix.{sev} must be a mapping")
            sla_matrix[str(sev).lower()] = {
                str(tier).lower(): float(hours) for tier, hours in tier_map.items()
            }

    keyword_profiles: dict[str, tuple[str, ...]] = {}
    raw_profiles = data.get("keyword_profiles")
    if raw_profiles is not None:
        if not isinstance(raw_profiles, dict):
            raise PolicyValidationError("'keyword_profiles' must be a mapping")
        for profile_name, terms in raw_profiles.items():
            keyword_profiles[str(profile_name)] = _as_str_tuple(
                terms, f"keyword_profiles.{profile_name}"
            )

    raw_rules = data.get("rules")
    if raw_rules is None:
        raw_rules = []
    if not isinstance(raw_rules, list):
        raise PolicyValidationError("'rules' must be a sequence")

    rules: list[Rule] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_rules):
        if not isinstance(item, dict):
            raise PolicyValidationError(f"Rule at index {idx} must be a mapping")
        rule_id = str(item.get("id") or f"rule-{idx + 1}").strip()
        if strict and rule_id in seen_ids:
            raise PolicyValidationError(f"Duplicate rule id: '{rule_id}'")
        seen_ids.add(rule_id)

        description = str(item.get("description") or "").strip()
        enabled_raw = item.get("enabled", True)
        if not isinstance(enabled_raw, bool):
            raise PolicyValidationError(f"Rule '{rule_id}': 'enabled' must be a boolean")

        cond_raw = item.get("when") if "when" in item else item.get("conditions")
        conditions = _parse_conditions(cond_raw, rule_id)

        act_raw = item.get("assign") if "assign" in item else item.get("action")
        action = _parse_action(act_raw, rule_id, default_severity)

        if strict:
            for regex_name, pattern in (
                ("title_regex", conditions.title_regex),
                ("body_regex", conditions.body_regex),
                ("text_regex", conditions.text_regex),
            ):
                if pattern is not None:
                    try:
                        re.compile(pattern)
                    except re.error as exc:
                        raise PolicyValidationError(
                            f"Rule '{rule_id}': invalid {regex_name} '{pattern}': {exc}"
                        ) from exc
            if (
                conditions.keyword_profile is not None
                and conditions.keyword_profile not in keyword_profiles
            ):
                raise PolicyValidationError(
                    f"Rule '{rule_id}': unknown keyword_profile '{conditions.keyword_profile}'"
                )
            if conditions.min_keyword_score is not None and not (
                0.0 < conditions.min_keyword_score <= 1.0
            ):
                raise PolicyValidationError(
                    f"Rule '{rule_id}': min_keyword_score must be in (0.0, 1.0]"
                )

        rules.append(
            Rule(
                id=rule_id,
                description=description,
                conditions=conditions,
                action=action,
                enabled=enabled_raw,
            )
        )

    return Policy(
        name=name,
        version=version,
        default_team=default_team,
        default_severity=default_severity,
        default_sla_hours=default_sla,
        severity_weights=severity_weights,
        tier_boosts=tier_boosts,
        sla_matrix=sla_matrix,
        keyword_profiles=keyword_profiles,
        rules=tuple(rules),
    )


def load_policy(path: str | Path, strict: bool = True) -> Policy:
    """Load a YAML or JSON routing policy from disk."""
    policy_path = Path(path)
    try:
        content = policy_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyValidationError(f"Could not read policy file '{policy_path}': {exc}") from exc

    try:
        raw_data = parse_yaml_or_json(content)
    except PolicyParseError as exc:
        raise PolicyValidationError(f"Failed to parse policy '{policy_path}': {exc}") from exc

    return parse_policy_data(raw_data, strict=strict)
