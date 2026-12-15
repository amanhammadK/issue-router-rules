"""Tests for TF-IDF scoring and the core RoutingEngine."""

from __future__ import annotations

from issue_router.engine import RoutingEngine
from issue_router.models import MatchConditions, Policy, Rule, RuleAction, Ticket
from issue_router.tfidf import TfIdfScorer, tokenize


def _sample_policy() -> Policy:
    return Policy(
        name="engine-test",
        default_team="triage",
        default_severity="medium",
        default_sla_hours=48.0,
        keyword_profiles={
            "billing": ("invoice", "stripe", "refund", "chargeback", "subscription", "vat"),
            "infra": ("kubernetes", "pod", "crashloop", "latency", "timeout", "outage"),
        },
        rules=(
            Rule(
                id="disabled-catchall",
                description="Disabled rule should be skipped",
                enabled=False,
                conditions=MatchConditions(),
                action=RuleAction(team="ignored", severity="low"),
            ),
            Rule(
                id="sec-label",
                description="Security label rule",
                conditions=MatchConditions(
                    labels_any=("security", "vulnerability"),
                    labels_none=("false-positive",),
                ),
                action=RuleAction(
                    team="security",
                    severity="critical",
                    priority_boost=10,
                    tags=("secops", "pager"),
                ),
            ),
            Rule(
                id="enterprise-outage",
                description="Enterprise outage regex",
                conditions=MatchConditions(
                    title_regex=r"(outage|50[234]|down)",
                    customer_tiers=("enterprise", "business"),
                    sources=("zendesk", "github"),
                ),
                action=RuleAction(team="sre", severity="critical", sla_hours=0.5),
            ),
            Rule(
                id="auth-paths",
                description="Auth source code paths",
                conditions=MatchConditions(
                    paths_any=("services/auth/*", "packages/sso/*"),
                    labels_all=("bug",),
                ),
                action=RuleAction(team="identity", severity="high"),
            ),
            Rule(
                id="billing-tfidf",
                description="Billing TF-IDF keywords",
                conditions=MatchConditions(
                    keyword_profile="billing",
                    min_keyword_score=0.25,
                ),
                action=RuleAction(team="billing", severity="medium"),
            ),
        ),
    )


def test_tokenizer_splits_compound_identifiers() -> None:
    tokens = tokenize("OAuth_token fails in auth-service/v2.py")
    assert "oauth_token" in tokens
    assert "oauth" in tokens
    assert "token" in tokens
    assert "auth" in tokens
    assert "service" in tokens


def test_tfidf_scorer_ranks_relevant_domain_higher() -> None:
    scorer = TfIdfScorer(
        corpus_documents=[
            "invoice stripe refund payment receipt subscription",
            "kubernetes pod deployment latency timeout crashloop",
            "oauth saml sso jwt login session mfa",
        ]
    )
    billing_score, billing_terms = scorer.score_keywords(
        "Duplicate Stripe invoice charge needs refund",
        ["invoice", "stripe", "refund", "subscription"],
    )
    infra_score, _ = scorer.score_keywords(
        "Duplicate Stripe invoice charge needs refund",
        ["kubernetes", "pod", "crashloop", "latency"],
    )
    assert 0.4 < billing_score <= 1.0
    assert infra_score == 0.0
    assert set(billing_terms.keys()) == {"invoice", "stripe", "refund"}


def test_engine_matches_labels_and_respects_labels_none() -> None:
    engine = RoutingEngine(_sample_policy())

    real_vuln = Ticket(
        id="T-1",
        title="XSS vulnerability",
        labels=("Security", "bug"),
        customer_tier="enterprise",
    )
    dec = engine.route(real_vuln)
    assert dec.team == "security"
    assert dec.severity == "critical"
    assert dec.sla_hours == 1.0
    assert dec.priority_score == 100  # 90 + 15 + 10 clamped to 100
    assert dec.matched_rule_id == "sec-label"
    assert dec.tags == ("secops", "pager")
    assert dec.trace[0].skipped is True
    assert dec.trace[1].matched is True

    false_pos = Ticket(
        id="T-2",
        title="Scanner noise",
        labels=("security", "false-positive"),
        customer_tier="free",
    )
    dec_fp = engine.route(false_pos)
    assert dec_fp.used_fallback is True
    assert dec_fp.team == "triage"
    assert dec_fp.trace[1].matched is False
    assert any(
        c.condition == "labels_none" and not c.passed for c in dec_fp.trace[1].condition_results
    )


def test_engine_regex_tier_and_explicit_sla_override() -> None:
    engine = RoutingEngine(_sample_policy())
    ticket = Ticket(
        id="T-3",
        title="Production API returning 503",
        customer_tier="enterprise",
        source="zendesk",
    )
    dec = engine.route(ticket)
    assert dec.matched_rule_id == "enterprise-outage"
    assert dec.team == "sre"
    assert dec.sla_hours == 0.5  # explicit rule override instead of matrix 1.0h


def test_engine_normalizes_windows_paths_for_glob_matching() -> None:
    engine = RoutingEngine(_sample_policy())
    ticket = Ticket(
        id="T-4",
        title="Token refresh crash",
        labels=("bug",),
        paths=(r".\services\auth\token_refresh.py",),
        customer_tier="business",
    )
    dec = engine.route(ticket)
    assert dec.matched_rule_id == "auth-paths"
    assert dec.team == "identity"
    assert dec.sla_hours == 8.0  # high + business in default matrix


def test_engine_tfidf_keyword_routing_with_term_trace() -> None:
    engine = RoutingEngine(_sample_policy())
    ticket = Ticket(
        id="T-5",
        title="Need refund for duplicate Stripe invoice",
        body="Our subscription VAT receipt was billed twice.",
        customer_tier="pro",
    )
    dec = engine.route(ticket)
    assert dec.matched_rule_id == "billing-tfidf"
    assert dec.team == "billing"
    assert dec.keyword_score is not None and dec.keyword_score >= 0.25
    assert dec.priority_breakdown["keyword_boost"] > 0
    matched_trace = dec.trace[-1]
    assert "invoice" in matched_trace.matched_terms
    assert "stripe" in matched_trace.matched_terms


def test_engine_fallback_when_no_rule_matches() -> None:
    engine = RoutingEngine(_sample_policy())
    ticket = Ticket(id="T-6", title="Update README typo", customer_tier="free")
    dec = engine.route(ticket)
    assert dec.used_fallback is True
    assert dec.matched_rule_id is None
    assert dec.team == "triage"
    assert dec.severity == "medium"
    assert dec.sla_hours == 72.0
    assert len(dec.trace) == 5
