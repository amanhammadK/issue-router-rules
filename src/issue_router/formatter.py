"""Human-readable terminal formatters and JSON/JSONL serializers."""

from __future__ import annotations

import json
from collections.abc import Sequence

from issue_router.models import EvaluationReport, LintFinding, RoutingDecision


def _format_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))
    sep = "  "
    header_line = sep.join(h.ljust(widths[idx]) for idx, h in enumerate(headers))
    divider = sep.join("-" * widths[idx] for idx in range(len(headers)))
    body_lines = [sep.join(cell.ljust(widths[idx]) for idx, cell in enumerate(row)) for row in rows]
    return "\n".join([header_line, divider, *body_lines])


def format_decisions_table(decisions: Sequence[RoutingDecision]) -> str:
    """Format a batch of routing decisions as a compact terminal table."""
    if not decisions:
        return "No tickets routed."
    headers = ["TICKET", "TEAM", "SEVERITY", "SLA(h)", "PRIORITY", "RULE", "KW_SCORE"]
    rows: list[list[str]] = []
    for dec in decisions:
        rule_label = dec.matched_rule_id if dec.matched_rule_id else "(fallback)"
        kw = f"{dec.keyword_score:.3f}" if dec.keyword_score is not None else "-"
        rows.append(
            [
                dec.ticket_id,
                dec.team,
                dec.severity,
                f"{dec.sla_hours:g}",
                str(dec.priority_score),
                rule_label,
                kw,
            ]
        )
    return _format_table(headers, rows)


def format_decision_trace(decision: RoutingDecision) -> str:
    """Format a detailed single-ticket routing explanation trace."""
    lines: list[str] = []
    rule_label = decision.matched_rule_id or "(fallback default)"
    lines.append(f"Ticket:   {decision.ticket_id}")
    lines.append(
        f"Assigned: team={decision.team}  severity={decision.severity}  "
        f"sla={decision.sla_hours:g}h  priority={decision.priority_score}/100"
    )
    breakdown_parts = ", ".join(f"{k}={v}" for k, v in decision.priority_breakdown.items())
    lines.append(f"Priority: {breakdown_parts}")
    lines.append(f"Matched:  {rule_label} - {decision.matched_rule_description}")
    if decision.tags:
        lines.append(f"Tags:     {', '.join(decision.tags)}")
    lines.append("")
    lines.append("Evaluation Trace:")
    for idx, step in enumerate(decision.trace, start=1):
        status = "SKIP" if step.skipped else ("MATCH" if step.matched else "MISS")
        lines.append(f"  {idx}. [{status:5s}] {step.rule_id}: {step.reason}")
        for cond in step.condition_results:
            mark = "PASS" if cond.passed else "FAIL"
            lines.append(f"       - [{mark}] {cond.condition}: {cond.detail}")
    return "\n".join(lines)


def format_decisions_json(decisions: Sequence[RoutingDecision], include_trace: bool = True) -> str:
    return json.dumps([d.to_dict(include_trace=include_trace) for d in decisions], indent=2)


def format_decisions_jsonl(decisions: Sequence[RoutingDecision], include_trace: bool = True) -> str:
    return "\n".join(json.dumps(d.to_dict(include_trace=include_trace)) for d in decisions)


def format_lint_report(findings: Sequence[LintFinding]) -> str:
    """Format static policy lint findings for terminal display."""
    if not findings:
        return "OK: 0 errors, 0 warnings. Policy passed all static rule checks."

    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity != "error"]
    lines: list[str] = []
    for finding in findings:
        sev = finding.severity.upper()
        rel = f" (related: {finding.related_rule_id})" if finding.related_rule_id else ""
        lines.append(f"[{sev}] {finding.code} rule={finding.rule_id}{rel}: {finding.message}")
    lines.append("")
    lines.append(f"Summary: {len(errors)} error(s), {len(warnings)} warning(s)")
    return "\n".join(lines)


def format_eval_report(report: EvaluationReport, show_misrouted: int = 10) -> str:
    """Format an offline backtest evaluation report for terminal display."""
    lines: list[str] = []
    lines.append("Backtest Evaluation Summary")
    lines.append("---------------------------")
    lines.append(f"Total tickets:     {report.total_tickets}")
    lines.append(f"Labeled tickets:   {report.evaluated_tickets}")
    lines.append(
        f"Team accuracy:     {report.team_accuracy * 100:.2f}% "
        f"({report.correct_team}/{report.evaluated_tickets})"
    )
    lines.append(f"Macro precision:   {report.macro_precision:.4f}")
    lines.append(f"Macro recall:      {report.macro_recall:.4f}")
    lines.append(f"Macro F1:          {report.macro_f1:.4f}")
    lines.append(f"Weighted F1:       {report.weighted_f1:.4f}")
    if report.severity_accuracy is not None:
        lines.append(
            f"Severity accuracy: {report.severity_accuracy * 100:.2f}% "
            f"({report.severity_evaluated} labeled)"
        )
    ticket_word = "ticket" if report.fallback_count == 1 else "tickets"
    lines.append(
        f"Fallback rate:     {report.fallback_rate * 100:.2f}% "
        f"({report.fallback_count} {ticket_word})"
    )

    if report.per_team:
        lines.append("")
        lines.append("Per-Team Metrics")
        headers = ["TEAM", "SUPPORT", "PRED", "TP", "PRECISION", "RECALL", "F1"]
        rows = [
            [
                m.team,
                str(m.support),
                str(m.predicted),
                str(m.true_positives),
                f"{m.precision:.4f}",
                f"{m.recall:.4f}",
                f"{m.f1:.4f}",
            ]
            for m in report.per_team
        ]
        lines.append(_format_table(headers, rows))

    if report.rule_hits:
        lines.append("")
        lines.append("Rule Coverage")
        hit_headers = ["RULE_ID", "HITS"]
        hit_rows = [[rule_id, str(count)] for rule_id, count in report.rule_hits.items()]
        lines.append(_format_table(hit_headers, hit_rows))

    if report.unused_rules:
        lines.append("")
        lines.append(
            f"Unused enabled rules ({len(report.unused_rules)}): {', '.join(report.unused_rules)}"
        )

    if show_misrouted > 0 and report.misrouted:
        shown = report.misrouted[:show_misrouted]
        lines.append("")
        lines.append(f"Misrouted Tickets (showing {len(shown)} of {len(report.misrouted)})")
        mis_headers = ["TICKET", "EXPECTED", "PREDICTED", "RULE", "TITLE"]
        mis_rows = [
            [
                m.ticket_id,
                m.expected_team,
                m.predicted_team,
                m.matched_rule_id or "(fallback)",
                (m.title[:48] + "...") if len(m.title) > 51 else m.title,
            ]
            for m in shown
        ]
        lines.append(_format_table(mis_headers, mis_rows))

    return "\n".join(lines)
