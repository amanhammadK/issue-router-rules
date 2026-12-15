"""Offline backtesting evaluator for routing policies against historical tickets."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence

from issue_router.engine import RoutingEngine
from issue_router.models import (
    ClassMetrics,
    EvaluationReport,
    MisroutedTicket,
    Policy,
    Ticket,
)


def evaluate_policy(
    policy: Policy,
    tickets: Sequence[Ticket],
    fit_corpus: bool = True,
) -> EvaluationReport:
    """Backtest routing precision, recall, F1, and rule coverage on labeled tickets."""
    engine = RoutingEngine(policy)
    decisions = engine.route_many(tickets, fit_corpus=fit_corpus)

    rule_hits: Counter[str] = Counter()
    fallback_count = 0
    evaluated_tickets = 0
    correct_team = 0
    severity_evaluated = 0
    correct_severity = 0

    support_by_team: Counter[str] = Counter()
    predicted_by_team: Counter[str] = Counter()
    tp_by_team: Counter[str] = Counter()
    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    misrouted: list[MisroutedTicket] = []

    for ticket, decision in zip(tickets, decisions, strict=True):
        if decision.matched_rule_id is not None:
            rule_hits[decision.matched_rule_id] += 1
        if decision.used_fallback:
            fallback_count += 1

        if ticket.expected_team is not None:
            evaluated_tickets += 1
            exp_team = ticket.expected_team
            pred_team = decision.team
            support_by_team[exp_team] += 1
            predicted_by_team[pred_team] += 1
            confusion[exp_team][pred_team] += 1
            if exp_team == pred_team:
                correct_team += 1
                tp_by_team[exp_team] += 1
            else:
                misrouted.append(
                    MisroutedTicket(
                        ticket_id=ticket.id,
                        title=ticket.title,
                        expected_team=exp_team,
                        predicted_team=pred_team,
                        matched_rule_id=decision.matched_rule_id,
                        expected_severity=ticket.expected_severity,
                        predicted_severity=decision.severity,
                    )
                )

        if ticket.expected_severity is not None:
            severity_evaluated += 1
            if ticket.expected_severity.lower() == decision.severity.lower():
                correct_severity += 1

    all_teams = sorted(set(support_by_team.keys()) | set(predicted_by_team.keys()))
    per_team: list[ClassMetrics] = []
    for team in all_teams:
        tp = tp_by_team[team]
        support = support_by_team[team]
        predicted = predicted_by_team[team]
        precision = tp / predicted if predicted > 0 else 0.0
        recall = tp / support if support > 0 else 0.0
        f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        per_team.append(
            ClassMetrics(
                team=team,
                support=support,
                predicted=predicted,
                true_positives=tp,
                precision=precision,
                recall=recall,
                f1=f1,
            )
        )

    # Macro averages over teams present in ground truth (fallback to all teams if empty)
    gt_metrics = [m for m in per_team if m.support > 0]
    if gt_metrics:
        macro_precision = sum(m.precision for m in gt_metrics) / len(gt_metrics)
        macro_recall = sum(m.recall for m in gt_metrics) / len(gt_metrics)
        macro_f1 = sum(m.f1 for m in gt_metrics) / len(gt_metrics)
        weighted_f1 = (
            sum(m.f1 * m.support for m in gt_metrics) / evaluated_tickets
            if evaluated_tickets > 0
            else 0.0
        )
    else:
        macro_precision = 0.0
        macro_recall = 0.0
        macro_f1 = 0.0
        weighted_f1 = 0.0

    team_accuracy = correct_team / evaluated_tickets if evaluated_tickets > 0 else 0.0
    severity_accuracy = correct_severity / severity_evaluated if severity_evaluated > 0 else None
    total_tickets = len(tickets)
    fallback_rate = fallback_count / total_tickets if total_tickets > 0 else 0.0

    ordered_rule_hits = {rule.id: rule_hits.get(rule.id, 0) for rule in policy.rules}
    unused_rules = tuple(
        rule.id for rule in policy.rules if rule.enabled and rule_hits.get(rule.id, 0) == 0
    )
    confusion_dict = {exp: dict(sorted(preds.items())) for exp, preds in sorted(confusion.items())}

    return EvaluationReport(
        total_tickets=total_tickets,
        evaluated_tickets=evaluated_tickets,
        correct_team=correct_team,
        team_accuracy=team_accuracy,
        macro_precision=macro_precision,
        macro_recall=macro_recall,
        macro_f1=macro_f1,
        weighted_f1=weighted_f1,
        severity_evaluated=severity_evaluated,
        severity_accuracy=severity_accuracy,
        fallback_count=fallback_count,
        fallback_rate=fallback_rate,
        per_team=tuple(per_team),
        rule_hits=ordered_rule_hits,
        unused_rules=unused_rules,
        confusion_matrix=confusion_dict,
        misrouted=tuple(misrouted),
    )
