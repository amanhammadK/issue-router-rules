"""Data models for issue-router-rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Ticket:
    """Normalized representation of a GitHub issue or support ticket."""

    id: str
    title: str
    body: str = ""
    labels: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    customer_tier: str = "free"
    source: str = "github"
    metadata: dict[str, Any] = field(default_factory=dict)
    expected_team: str | None = None
    expected_severity: str | None = None

    @property
    def combined_text(self) -> str:
        """Return title and body concatenated for text search and TF-IDF scoring."""
        if self.title and self.body:
            return f"{self.title}\n{self.body}"
        return self.title or self.body


@dataclass(frozen=True)
class MatchConditions:
    """Declarative predicates evaluated against a ticket (logical AND across set fields)."""

    title_regex: str | None = None
    body_regex: str | None = None
    text_regex: str | None = None
    labels_any: tuple[str, ...] = ()
    labels_all: tuple[str, ...] = ()
    labels_none: tuple[str, ...] = ()
    paths_any: tuple[str, ...] = ()
    paths_all: tuple[str, ...] = ()
    customer_tiers: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    keyword_profile: str | None = None
    min_keyword_score: float | None = None

    def is_empty(self) -> bool:
        """Return True when no matching conditions are specified."""
        return not any(
            (
                self.title_regex is not None,
                self.body_regex is not None,
                self.text_regex is not None,
                bool(self.labels_any),
                bool(self.labels_all),
                bool(self.labels_none),
                bool(self.paths_any),
                bool(self.paths_all),
                bool(self.customer_tiers),
                bool(self.sources),
                bool(self.keywords),
                self.keyword_profile is not None,
                self.min_keyword_score is not None,
            )
        )


@dataclass(frozen=True)
class RuleAction:
    """Routing outcome applied when a rule matches."""

    team: str
    severity: str
    sla_hours: float | None = None
    priority_boost: int = 0
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Rule:
    """Ordered routing policy rule."""

    id: str
    description: str
    conditions: MatchConditions
    action: RuleAction
    enabled: bool = True


DEFAULT_SEVERITY_WEIGHTS: dict[str, int] = {
    "critical": 90,
    "high": 70,
    "medium": 45,
    "low": 20,
}

DEFAULT_TIER_BOOSTS: dict[str, int] = {
    "enterprise": 15,
    "business": 10,
    "pro": 5,
    "free": 0,
}

DEFAULT_SLA_MATRIX: dict[str, dict[str, float]] = {
    "critical": {"enterprise": 1.0, "business": 2.0, "pro": 4.0, "default": 4.0},
    "high": {"enterprise": 4.0, "business": 8.0, "pro": 12.0, "default": 24.0},
    "medium": {"enterprise": 12.0, "business": 24.0, "pro": 48.0, "default": 72.0},
    "low": {"enterprise": 48.0, "business": 72.0, "pro": 120.0, "default": 168.0},
}


@dataclass(frozen=True)
class Policy:
    """Top-level declarative routing policy."""

    name: str
    version: str = "1.0"
    default_team: str = "triage"
    default_severity: str = "medium"
    default_sla_hours: float = 72.0
    severity_weights: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_SEVERITY_WEIGHTS))
    tier_boosts: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_TIER_BOOSTS))
    sla_matrix: dict[str, dict[str, float]] = field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_SLA_MATRIX.items()}
    )
    keyword_profiles: dict[str, tuple[str, ...]] = field(default_factory=dict)
    rules: tuple[Rule, ...] = ()


@dataclass(frozen=True)
class ConditionEvaluation:
    """Trace record for a single condition check inside a rule."""

    condition: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class RuleTrace:
    """Trace record for a single rule evaluated against a ticket."""

    rule_id: str
    matched: bool
    skipped: bool
    reason: str
    keyword_score: float | None = None
    matched_terms: dict[str, float] = field(default_factory=dict)
    condition_results: tuple[ConditionEvaluation, ...] = ()


@dataclass(frozen=True)
class RoutingDecision:
    """Final explainable routing output for a ticket."""

    ticket_id: str
    team: str
    severity: str
    sla_hours: float
    priority_score: int
    priority_breakdown: dict[str, int]
    matched_rule_id: str | None
    matched_rule_description: str
    used_fallback: bool
    keyword_score: float | None
    tags: tuple[str, ...]
    trace: tuple[RuleTrace, ...]

    def to_dict(self, include_trace: bool = True) -> dict[str, Any]:
        """Serialize decision into a JSON-compatible dictionary."""
        payload: dict[str, Any] = {
            "ticket_id": self.ticket_id,
            "team": self.team,
            "severity": self.severity,
            "sla_hours": self.sla_hours,
            "priority_score": self.priority_score,
            "priority_breakdown": dict(self.priority_breakdown),
            "matched_rule_id": self.matched_rule_id,
            "matched_rule_description": self.matched_rule_description,
            "used_fallback": self.used_fallback,
            "keyword_score": round(self.keyword_score, 4)
            if self.keyword_score is not None
            else None,
            "tags": list(self.tags),
        }
        if include_trace:
            payload["trace"] = [
                {
                    "rule_id": item.rule_id,
                    "matched": item.matched,
                    "skipped": item.skipped,
                    "reason": item.reason,
                    "keyword_score": round(item.keyword_score, 4)
                    if item.keyword_score is not None
                    else None,
                    "matched_terms": {
                        term: round(weight, 4) for term, weight in item.matched_terms.items()
                    },
                    "conditions": [
                        {
                            "condition": cond.condition,
                            "passed": cond.passed,
                            "detail": cond.detail,
                        }
                        for cond in item.condition_results
                    ],
                }
                for item in self.trace
            ]
        return payload


@dataclass(frozen=True)
class LintFinding:
    """Single static-analysis diagnostic produced by lint_policy."""

    code: str
    severity: str  # "error" or "warning"
    rule_id: str
    message: str
    related_rule_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "rule_id": self.rule_id,
            "related_rule_id": self.related_rule_id,
            "message": self.message,
        }


@dataclass(frozen=True)
class ClassMetrics:
    """Precision, recall, and F1 metrics for a single target team."""

    team: str
    support: int
    predicted: int
    true_positives: int
    precision: float
    recall: float
    f1: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "team": self.team,
            "support": self.support,
            "predicted": self.predicted,
            "true_positives": self.true_positives,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
        }


@dataclass(frozen=True)
class MisroutedTicket:
    """Details of a single historical ticket routed to the wrong team."""

    ticket_id: str
    title: str
    expected_team: str
    predicted_team: str
    matched_rule_id: str | None
    expected_severity: str | None
    predicted_severity: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "title": self.title,
            "expected_team": self.expected_team,
            "predicted_team": self.predicted_team,
            "matched_rule_id": self.matched_rule_id,
            "expected_severity": self.expected_severity,
            "predicted_severity": self.predicted_severity,
        }


@dataclass(frozen=True)
class EvaluationReport:
    """Aggregate offline backtesting report against labeled historical tickets."""

    total_tickets: int
    evaluated_tickets: int
    correct_team: int
    team_accuracy: float
    macro_precision: float
    macro_recall: float
    macro_f1: float
    weighted_f1: float
    severity_evaluated: int
    severity_accuracy: float | None
    fallback_count: int
    fallback_rate: float
    per_team: tuple[ClassMetrics, ...]
    rule_hits: dict[str, int]
    unused_rules: tuple[str, ...]
    confusion_matrix: dict[str, dict[str, int]]
    misrouted: tuple[MisroutedTicket, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_tickets": self.total_tickets,
            "evaluated_tickets": self.evaluated_tickets,
            "correct_team": self.correct_team,
            "team_accuracy": round(self.team_accuracy, 4),
            "macro_precision": round(self.macro_precision, 4),
            "macro_recall": round(self.macro_recall, 4),
            "macro_f1": round(self.macro_f1, 4),
            "weighted_f1": round(self.weighted_f1, 4),
            "severity_evaluated": self.severity_evaluated,
            "severity_accuracy": (
                round(self.severity_accuracy, 4) if self.severity_accuracy is not None else None
            ),
            "fallback_count": self.fallback_count,
            "fallback_rate": round(self.fallback_rate, 4),
            "per_team": [m.to_dict() for m in self.per_team],
            "rule_hits": dict(self.rule_hits),
            "unused_rules": list(self.unused_rules),
            "confusion_matrix": {exp: dict(preds) for exp, preds in self.confusion_matrix.items()},
            "misrouted": [m.to_dict() for m in self.misrouted],
        }
