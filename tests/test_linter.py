"""Tests for static policy rule linting (dead, shadowed, conflicting, invalid rules)."""

from __future__ import annotations

from issue_router.linter import lint_policy
from issue_router.models import MatchConditions, Policy, Rule, RuleAction


def test_clean_specific_before_general_policy_has_zero_findings() -> None:
    policy = Policy(
        name="clean",
        keyword_profiles={"billing": ("invoice", "refund")},
        rules=(
            Rule(
                id="sec-enterprise",
                description="Enterprise security",
                conditions=MatchConditions(
                    labels_any=("security",),
                    customer_tiers=("enterprise",),
                ),
                action=RuleAction(team="security", severity="critical"),
            ),
            Rule(
                id="sec-general",
                description="All other security",
                conditions=MatchConditions(labels_any=("security",)),
                action=RuleAction(team="security", severity="high"),
            ),
            Rule(
                id="billing-kw",
                description="Billing keywords",
                conditions=MatchConditions(keyword_profile="billing", min_keyword_score=0.2),
                action=RuleAction(team="billing", severity="medium"),
            ),
        ),
    )
    assert lint_policy(policy) == []


def test_lint_detects_shadowed_and_conflicting_broad_before_specific() -> None:
    policy = Policy(
        name="shadowed",
        rules=(
            Rule(
                id="broad-security",
                description="All security",
                conditions=MatchConditions(labels_any=("security",)),
                action=RuleAction(team="triage", severity="high"),
            ),
            Rule(
                id="specific-enterprise-security",
                description="Enterprise security",
                conditions=MatchConditions(
                    labels_any=("security",),
                    customer_tiers=("enterprise",),
                ),
                action=RuleAction(team="security", severity="critical"),
            ),
        ),
    )
    findings = lint_policy(policy)
    codes = {f.code for f in findings}
    assert "SHADOWED_RULE" in codes
    assert "CONFLICTING_RULES" in codes
    assert all(f.rule_id == "specific-enterprise-security" for f in findings)
    assert all(f.related_rule_id == "broad-security" for f in findings)


def test_lint_detects_exact_duplicate_conflict_and_redundant_duplicate() -> None:
    policy = Policy(
        name="duplicates",
        rules=(
            Rule(
                id="r1",
                description="Billing label",
                conditions=MatchConditions(labels_any=("billing",)),
                action=RuleAction(team="billing", severity="medium"),
            ),
            Rule(
                id="r2",
                description="Conflicting billing label",
                conditions=MatchConditions(labels_any=("billing",)),
                action=RuleAction(team="finance", severity="high"),
            ),
            Rule(
                id="r3",
                description="Redundant duplicate",
                conditions=MatchConditions(labels_any=("billing",)),
                action=RuleAction(team="billing", severity="medium"),
            ),
        ),
    )
    findings = lint_policy(policy)
    by_rule = {f.rule_id: f.code for f in findings}
    assert by_rule["r2"] == "CONFLICTING_RULES"
    assert by_rule["r3"] == "SHADOWED_RULE"


def test_lint_detects_early_catchall_and_unreachable_rules() -> None:
    policy = Policy(
        name="catchall",
        rules=(
            Rule(
                id="catch-everything",
                description="No conditions",
                conditions=MatchConditions(),
                action=RuleAction(team="triage", severity="low"),
            ),
            Rule(
                id="never-reached",
                description="Dead rule after catchall",
                conditions=MatchConditions(labels_any=("urgent",)),
                action=RuleAction(team="sre", severity="critical"),
            ),
        ),
    )
    codes = [f.code for f in lint_policy(policy)]
    assert "EMPTY_CONDITIONS" in codes
    assert "BROAD_CATCHALL_EARLY" in codes
    assert "UNREACHABLE_RULE" in codes


def test_lint_detects_invalid_regex_contradictions_thresholds_and_duplicates() -> None:
    policy = Policy(
        name="broken",
        rules=(
            Rule(
                id="dup",
                description="Bad regex and contradictory labels",
                conditions=MatchConditions(
                    title_regex="(unclosed",
                    labels_all=("security",),
                    labels_none=("security",),
                    keyword_profile="missing-profile",
                    min_keyword_score=1.5,
                ),
                action=RuleAction(team="sec", severity="sev99"),
            ),
            Rule(
                id="dup",
                description="Duplicate ID and labels_any wiped by labels_none",
                enabled=False,
                conditions=MatchConditions(
                    labels_any=("spam",),
                    labels_none=("spam", "noise"),
                    min_keyword_score=0.3,
                ),
                action=RuleAction(team="ops", severity="low"),
            ),
        ),
    )
    findings = lint_policy(policy)
    codes = {f.code for f in findings}
    assert "DUPLICATE_RULE_ID" in codes
    assert "INVALID_REGEX" in codes
    assert "UNKNOWN_KEYWORD_PROFILE" in codes
    assert "INVALID_THRESHOLD" in codes
    assert "CONTRADICTORY_CONDITIONS" in codes
    assert "UNKNOWN_SEVERITY" in codes
    assert "DISABLED_RULE" in codes
