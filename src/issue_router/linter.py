"""Static analyzer for detecting dead, shadowed, conflicting, and invalid rules."""

from __future__ import annotations

import fnmatch
import re

from issue_router.engine import DEFAULT_MIN_KEYWORD_SCORE
from issue_router.models import LintFinding, MatchConditions, Policy, Rule


def _resolve_keywords(policy: Policy, cond: MatchConditions) -> frozenset[str]:
    terms: set[str] = set()
    if cond.keyword_profile and cond.keyword_profile in policy.keyword_profiles:
        terms.update(t.lower() for t in policy.keyword_profiles[cond.keyword_profile])
    terms.update(t.lower() for t in cond.keywords)
    return frozenset(terms)


def _condition_signature(policy: Policy, cond: MatchConditions) -> tuple[object, ...]:
    """Canonical normalized signature for exact-equivalence comparison."""
    kw = tuple(sorted(_resolve_keywords(policy, cond)))
    threshold = (
        cond.min_keyword_score
        if cond.min_keyword_score is not None
        else (DEFAULT_MIN_KEYWORD_SCORE if kw else None)
    )
    return (
        cond.title_regex,
        cond.body_regex,
        cond.text_regex,
        tuple(sorted(cond.labels_any)),
        tuple(sorted(cond.labels_all)),
        tuple(sorted(cond.labels_none)),
        tuple(sorted(cond.paths_any)),
        tuple(sorted(cond.paths_all)),
        tuple(sorted(cond.customer_tiers)),
        tuple(sorted(cond.sources)),
        kw,
        threshold,
    )


def _paths_subsumed(earlier_globs: tuple[str, ...], later_globs: tuple[str, ...]) -> bool:
    """Return True if every path matching any glob in later_globs matches some earlier glob."""
    if not earlier_globs:
        return True
    if not later_globs:
        return False
    for lg in later_globs:
        if not any(eg == lg or fnmatch.fnmatchcase(lg, eg) for eg in earlier_globs):
            return False
    return True


def _rule_subsumes(policy: Policy, earlier: Rule, later: Rule) -> bool:
    """Return True when every ticket matching `later` is guaranteed to match `earlier`."""
    a = earlier.conditions
    b = later.conditions

    if a.is_empty():
        return True

    # Regex predicates: earlier regex must also be required by later rule
    if a.title_regex is not None and b.title_regex != a.title_regex:
        return False
    if a.body_regex is not None and b.body_regex != a.body_regex:
        return False
    if a.text_regex is not None and b.text_regex != a.text_regex:
        return False

    # labels_any: every ticket matching b must contain at least one label in a.labels_any
    if a.labels_any:
        a_any = set(a.labels_any)
        b_all = set(b.labels_all)
        b_any = set(b.labels_any)
        satisfied_by_all = bool(a_any & b_all)
        satisfied_by_any = bool(b_any) and b_any.issubset(a_any)
        if not (satisfied_by_all or satisfied_by_any):
            return False

    # labels_all: every required label of a must be required by b
    if a.labels_all:
        if not set(a.labels_all).issubset(set(b.labels_all)):
            return False

    # labels_none: every forbidden label of a must also be forbidden by b
    if a.labels_none:
        if not set(a.labels_none).issubset(set(b.labels_none)):
            return False

    # paths_any: either b.paths_any is covered by a.paths_any or b.paths_all contains a match
    if a.paths_any:
        covered_by_any = _paths_subsumed(a.paths_any, b.paths_any)
        covered_by_all = any(
            any(eg == lg or fnmatch.fnmatchcase(lg, eg) for eg in a.paths_any) for lg in b.paths_all
        )
        if not (covered_by_any or covered_by_all):
            return False

    # paths_all: every required glob in a must be present in b.paths_all
    if a.paths_all:
        if not set(a.paths_all).issubset(set(b.paths_all)):
            return False

    # customer_tiers: a's allowed tiers must be a superset of b's allowed tiers
    if a.customer_tiers:
        if not b.customer_tiers or not set(b.customer_tiers).issubset(set(a.customer_tiers)):
            return False

    # sources: a's allowed sources must be a superset of b's allowed sources
    if a.sources:
        if not b.sources or not set(b.sources).issubset(set(a.sources)):
            return False

    # TF-IDF keywords: guaranteed subsumption requires identical keyword sets
    # and a.threshold <= b.threshold.
    a_kw = _resolve_keywords(policy, a)
    if a_kw:
        b_kw = _resolve_keywords(policy, b)
        if a_kw != b_kw:
            return False
        a_thresh = (
            a.min_keyword_score if a.min_keyword_score is not None else DEFAULT_MIN_KEYWORD_SCORE
        )
        b_thresh = (
            b.min_keyword_score if b.min_keyword_score is not None else DEFAULT_MIN_KEYWORD_SCORE
        )
        if a_thresh > b_thresh:
            return False

    return True


def lint_policy(policy: Policy) -> list[LintFinding]:
    """Run static checks to identify invalid, dead, shadowed, or conflicting rules."""
    findings: list[LintFinding] = []
    seen_ids: set[str] = set()
    known_severities = set(policy.severity_weights.keys()) | set(policy.sla_matrix.keys())

    # 1. Per-rule structural and semantic checks
    for rule in policy.rules:
        if rule.id in seen_ids:
            findings.append(
                LintFinding(
                    code="DUPLICATE_RULE_ID",
                    severity="error",
                    rule_id=rule.id,
                    message=f"Duplicate rule ID '{rule.id}' makes traces ambiguous.",
                )
            )
        seen_ids.add(rule.id)

        if not rule.enabled:
            findings.append(
                LintFinding(
                    code="DISABLED_RULE",
                    severity="warning",
                    rule_id=rule.id,
                    message="Rule is disabled and will always be skipped.",
                )
            )

        cond = rule.conditions

        # Regex syntax check
        for field_name, pattern in (
            ("title_regex", cond.title_regex),
            ("body_regex", cond.body_regex),
            ("text_regex", cond.text_regex),
        ):
            if pattern is not None:
                try:
                    re.compile(pattern)
                except re.error as exc:
                    findings.append(
                        LintFinding(
                            code="INVALID_REGEX",
                            severity="error",
                            rule_id=rule.id,
                            message=f"Invalid {field_name} pattern {pattern!r}: {exc}",
                        )
                    )

        # Keyword profile and threshold checks
        if cond.keyword_profile is not None and cond.keyword_profile not in policy.keyword_profiles:
            findings.append(
                LintFinding(
                    code="UNKNOWN_KEYWORD_PROFILE",
                    severity="error",
                    rule_id=rule.id,
                    message=f"Unknown keyword_profile '{cond.keyword_profile}'.",
                )
            )

        has_keywords = bool(cond.keywords) or cond.keyword_profile is not None
        if cond.min_keyword_score is not None:
            if not (0.0 < cond.min_keyword_score <= 1.0):
                findings.append(
                    LintFinding(
                        code="INVALID_THRESHOLD",
                        severity="error",
                        rule_id=rule.id,
                        message=(
                            f"min_keyword_score={cond.min_keyword_score} must be in (0.0, 1.0]."
                        ),
                    )
                )
            if not has_keywords:
                findings.append(
                    LintFinding(
                        code="INVALID_THRESHOLD",
                        severity="error",
                        rule_id=rule.id,
                        message="min_keyword_score is set without 'keywords' or 'keyword_profile'.",
                    )
                )

        # Contradictory label predicates -> unsatisfiable dead rule
        labels_all = set(cond.labels_all)
        labels_none = set(cond.labels_none)
        labels_any = set(cond.labels_any)
        overlap_all_none = sorted(labels_all & labels_none)
        if overlap_all_none:
            findings.append(
                LintFinding(
                    code="CONTRADICTORY_CONDITIONS",
                    severity="error",
                    rule_id=rule.id,
                    message=(
                        f"Rule requires and forbids the same label(s): {overlap_all_none}. "
                        "It can never match."
                    ),
                )
            )
        if labels_any and labels_any.issubset(labels_none):
            findings.append(
                LintFinding(
                    code="CONTRADICTORY_CONDITIONS",
                    severity="error",
                    rule_id=rule.id,
                    message=(
                        f"All labels in labels_any ({sorted(labels_any)}) are excluded by "
                        "labels_none. Rule can never match."
                    ),
                )
            )

        if cond.is_empty():
            findings.append(
                LintFinding(
                    code="EMPTY_CONDITIONS",
                    severity="warning",
                    rule_id=rule.id,
                    message="Rule has no conditions and acts as an unconditional catch-all.",
                )
            )

        if rule.action.severity not in known_severities:
            findings.append(
                LintFinding(
                    code="UNKNOWN_SEVERITY",
                    severity="warning",
                    rule_id=rule.id,
                    message=(
                        f"Severity '{rule.action.severity}' is not defined in "
                        "severity_weights or sla_matrix."
                    ),
                )
            )

    # 2. Cross-rule ordering, shadowing, unreachable catch-all, and conflict checks
    enabled_rules = [r for r in policy.rules if r.enabled]
    first_catchall: Rule | None = None

    for idx, rule in enumerate(enabled_rules):
        if first_catchall is not None:
            findings.append(
                LintFinding(
                    code="UNREACHABLE_RULE",
                    severity="warning",
                    rule_id=rule.id,
                    related_rule_id=first_catchall.id,
                    message=(
                        f"Rule '{rule.id}' is unreachable because earlier catch-all rule "
                        f"'{first_catchall.id}' matches every ticket."
                    ),
                )
            )
            continue

        if rule.conditions.is_empty():
            first_catchall = rule
            if idx < len(enabled_rules) - 1:
                findings.append(
                    LintFinding(
                        code="BROAD_CATCHALL_EARLY",
                        severity="warning",
                        rule_id=rule.id,
                        message=(
                            f"Unconditional catch-all rule '{rule.id}' appears before "
                            f"{len(enabled_rules) - 1 - idx} enabled rule(s)."
                        ),
                    )
                )
            continue

        sig_later = _condition_signature(policy, rule.conditions)
        for earlier in enabled_rules[:idx]:
            if earlier.conditions.is_empty():
                continue
            sig_earlier = _condition_signature(policy, earlier.conditions)
            diff_target = (
                earlier.action.team != rule.action.team
                or earlier.action.severity != rule.action.severity
            )

            if sig_earlier == sig_later:
                if diff_target:
                    findings.append(
                        LintFinding(
                            code="CONFLICTING_RULES",
                            severity="warning",
                            rule_id=rule.id,
                            related_rule_id=earlier.id,
                            message=(
                                f"Rule '{rule.id}' ({rule.action.team}/{rule.action.severity}) has "
                                f"identical conditions to earlier rule '{earlier.id}' "
                                f"({earlier.action.team}/{earlier.action.severity}) "
                                "and will never fire."
                            ),
                        )
                    )
                else:
                    findings.append(
                        LintFinding(
                            code="SHADOWED_RULE",
                            severity="warning",
                            rule_id=rule.id,
                            related_rule_id=earlier.id,
                            message=(
                                f"Rule '{rule.id}' duplicates earlier rule '{earlier.id}' "
                                "and is dead."
                            ),
                        )
                    )
                break

            if _rule_subsumes(policy, earlier, rule):
                findings.append(
                    LintFinding(
                        code="SHADOWED_RULE",
                        severity="warning",
                        rule_id=rule.id,
                        related_rule_id=earlier.id,
                        message=(
                            f"Rule '{rule.id}' is shadowed by broader earlier rule '{earlier.id}' "
                            "and can never fire."
                        ),
                    )
                )
                if diff_target:
                    findings.append(
                        LintFinding(
                            code="CONFLICTING_RULES",
                            severity="warning",
                            rule_id=rule.id,
                            related_rule_id=earlier.id,
                            message=(
                                f"Broader rule '{earlier.id}' "
                                f"({earlier.action.team}/{earlier.action.severity}) overrides "
                                f"more specific rule '{rule.id}' "
                                f"({rule.action.team}/{rule.action.severity}). "
                                "Place specific rules before general ones."
                            ),
                        )
                    )
                break

    return findings
