"""Declarative, explainable issue & support-ticket routing engine."""

from issue_router.engine import RoutingEngine
from issue_router.evaluator import evaluate_policy
from issue_router.io_loader import TicketLoadError, load_tickets, parse_tickets_text
from issue_router.linter import lint_policy
from issue_router.models import (
    ClassMetrics,
    ConditionEvaluation,
    EvaluationReport,
    LintFinding,
    MatchConditions,
    MisroutedTicket,
    Policy,
    RoutingDecision,
    Rule,
    RuleAction,
    RuleTrace,
    Ticket,
)
from issue_router.policy import PolicyValidationError, load_policy, parse_policy_data
from issue_router.tfidf import TfIdfScorer, tokenize
from issue_router.yaml_subset import PolicyParseError, parse_yaml_or_json

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ClassMetrics",
    "ConditionEvaluation",
    "EvaluationReport",
    "LintFinding",
    "MatchConditions",
    "MisroutedTicket",
    "Policy",
    "PolicyParseError",
    "PolicyValidationError",
    "RoutingDecision",
    "RoutingEngine",
    "Rule",
    "RuleAction",
    "RuleTrace",
    "TfIdfScorer",
    "Ticket",
    "TicketLoadError",
    "evaluate_policy",
    "lint_policy",
    "load_policy",
    "load_tickets",
    "parse_policy_data",
    "parse_tickets_text",
    "parse_yaml_or_json",
    "tokenize",
]
