"""Command-line interface for issue-router."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from issue_router.engine import RoutingEngine
from issue_router.evaluator import evaluate_policy
from issue_router.formatter import (
    format_decision_trace,
    format_decisions_json,
    format_decisions_jsonl,
    format_decisions_table,
    format_eval_report,
    format_lint_report,
)
from issue_router.io_loader import TicketLoadError, load_tickets, parse_tickets_text
from issue_router.linter import lint_policy
from issue_router.models import Ticket
from issue_router.policy import PolicyValidationError, load_policy

STARTER_POLICY_YAML = """name: starter-routing-policy
version: "1.0"

defaults:
  team: triage
  severity: medium
  sla_hours: 48

severity_weights:
  critical: 90
  high: 70
  medium: 45
  low: 20

tier_boosts:
  enterprise: 15
  business: 10
  pro: 5
  free: 0

sla_matrix:
  critical:
    enterprise: 1
    business: 2
    pro: 4
    default: 4
  high:
    enterprise: 4
    business: 8
    pro: 12
    default: 24
  medium:
    enterprise: 12
    business: 24
    pro: 48
    default: 72
  low:
    enterprise: 48
    business: 72
    pro: 120
    default: 168

keyword_profiles:
  security: [cve, vulnerability, exploit, xss, sqli, csrf, injection, token_leak, ssrf, rce]
  billing: [invoice, stripe, refund, chargeback, subscription, vat, seat, payment, receipt]
  auth: [sso, saml, oauth, oidc, jwt, login, mfa, rbac, session, permission]
  infra: [kubernetes, k8s, pod, latency, timeout, 502, 503, outage, crashloop, deployment]

rules:
  - id: security-vuln-critical
    description: Escalate security vulnerabilities and exploit reports to security engineering
    when:
      labels_any: [security, vulnerability]
      labels_none: [false-positive, spam]
    assign:
      team: security
      severity: critical
      priority_boost: 10
      tags: [secops, pager]

  - id: enterprise-outage-regex
    description: Escalate enterprise production outages detected in title
    when:
      title_regex: "(outage|down|50[234]|sev1|data loss)"
      customer_tiers: [enterprise, business]
    assign:
      team: sre
      severity: critical
      priority_boost: 10
      tags: [incident, enterprise]

  - id: auth-code-paths
    description: Route issues touching auth or identity paths to identity team
    when:
      paths_any: ["services/auth/*", "src/auth/*", "packages/sso/*"]
    assign:
      team: identity
      severity: high

  - id: billing-keywords
    description: Route billing and invoice inquiries via TF-IDF keyword scoring
    when:
      keyword_profile: billing
      min_keyword_score: 0.20
    assign:
      team: billing
      severity: medium

  - id: infra-keywords
    description: Route infrastructure and latency reports via TF-IDF keyword scoring
    when:
      keyword_profile: infra
      min_keyword_score: 0.20
    assign:
      team: sre
      severity: high
"""


def _read_tickets_arg(input_path: str, fmt: str) -> list[Ticket]:
    if input_path == "-":
        raw = sys.stdin.read()
        resolved_fmt = "jsonl" if fmt == "auto" else fmt
        return parse_tickets_text(raw, fmt=resolved_fmt)
    return load_tickets(input_path, fmt=fmt)


def _cmd_route(args: argparse.Namespace) -> int:
    policy = load_policy(args.policy, strict=True)
    tickets = _read_tickets_arg(args.input, args.format)
    engine = RoutingEngine(policy)
    decisions = engine.route_many(tickets, fit_corpus=not args.no_corpus_fit)

    out_fmt = args.output_format
    if out_fmt == "table":
        rendered = format_decisions_table(decisions)
    elif out_fmt == "trace":
        rendered = "\n\n".join(format_decision_trace(d) for d in decisions)
    elif out_fmt == "json":
        rendered = format_decisions_json(decisions, include_trace=not args.no_trace)
    elif out_fmt == "jsonl":
        rendered = format_decisions_jsonl(decisions, include_trace=not args.no_trace)
    else:
        raise ValueError(f"Unsupported output format: {out_fmt}")

    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


def _cmd_explain(args: argparse.Namespace) -> int:
    policy = load_policy(args.policy, strict=True)
    corpus_texts: list[str] = []

    if args.input:
        tickets = _read_tickets_arg(args.input, args.format)
        corpus_texts = [t.combined_text for t in tickets]
        if args.ticket_id:
            matches = [t for t in tickets if t.id == args.ticket_id]
            if not matches:
                print(
                    f"Error: ticket id '{args.ticket_id}' not found in {args.input}",
                    file=sys.stderr,
                )
                return 2
            ticket = matches[0]
        else:
            if not tickets:
                print(f"Error: no tickets found in {args.input}", file=sys.stderr)
                return 2
            ticket = tickets[0]
    else:
        if not args.title and not args.body:
            print(
                "Error: provide either --input or --title/--body for explain.",
                file=sys.stderr,
            )
            return 2
        labels = (
            tuple(s.strip() for s in args.labels.split(",") if s.strip()) if args.labels else ()
        )
        paths = tuple(s.strip() for s in args.paths.split(",") if s.strip()) if args.paths else ()
        ticket = Ticket(
            id=args.ticket_id or "ad-hoc-1",
            title=args.title or "",
            body=args.body or "",
            labels=labels,
            paths=paths,
            customer_tier=(args.tier or "free").lower(),
            source=(args.source or "github").lower(),
        )

    engine = RoutingEngine(policy, corpus_texts=corpus_texts)
    decision = engine.route(ticket)
    if args.json:
        print(json.dumps(decision.to_dict(include_trace=True), indent=2))
    else:
        print(format_decision_trace(decision))
    return 0


def _cmd_lint_rules(args: argparse.Namespace) -> int:
    policy = load_policy(args.policy, strict=False)
    findings = lint_policy(policy)
    if args.json:
        payload = {
            "policy": policy.name,
            "error_count": sum(1 for f in findings if f.severity == "error"),
            "warning_count": sum(1 for f in findings if f.severity != "error"),
            "findings": [f.to_dict() for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_lint_report(findings))

    has_errors = any(f.severity == "error" for f in findings)
    has_warnings = any(f.severity != "error" for f in findings)
    if has_errors or (args.strict and has_warnings):
        return 1
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    policy = load_policy(args.policy, strict=True)
    tickets = _read_tickets_arg(args.input, args.format)
    report = evaluate_policy(policy, tickets, fit_corpus=not args.no_corpus_fit)

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_eval_report(report, show_misrouted=args.show_misrouted))

    if report.evaluated_tickets == 0:
        print(
            "Error: no tickets contained an 'expected_team' field for backtesting.",
            file=sys.stderr,
        )
        return 2

    failed_gate = False
    if args.min_accuracy is not None and report.team_accuracy < args.min_accuracy:
        print(
            f"Gate failed: team_accuracy {report.team_accuracy:.4f} < {args.min_accuracy:.4f}",
            file=sys.stderr,
        )
        failed_gate = True
    if args.min_macro_f1 is not None and report.macro_f1 < args.min_macro_f1:
        print(
            f"Gate failed: macro_f1 {report.macro_f1:.4f} < {args.min_macro_f1:.4f}",
            file=sys.stderr,
        )
        failed_gate = True

    return 1 if failed_gate else 0


def _cmd_init_policy(args: argparse.Namespace) -> int:
    dest = Path(args.output)
    if dest.exists() and not args.force:
        print(f"Error: '{dest}' already exists (pass --force to overwrite).", file=sys.stderr)
        return 2
    dest.write_text(STARTER_POLICY_YAML, encoding="utf-8")
    print(f"Wrote starter routing policy to {dest}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="issue-router",
        description=(
            "Declarative, explainable issue & support-ticket routing engine with "
            "TF-IDF keyword scoring, SLA assignment, static rule linting, and offline backtesting."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # route
    p_route = sub.add_parser("route", help="Route a batch of tickets (JSONL, JSON, or CSV)")
    p_route.add_argument("-p", "--policy", required=True, help="Path to YAML or JSON policy file")
    p_route.add_argument(
        "-i",
        "--input",
        required=True,
        help="Path to tickets file (JSONL/JSON/CSV) or '-' for stdin",
    )
    p_route.add_argument(
        "--format",
        choices=["auto", "jsonl", "json", "csv"],
        default="auto",
        help="Input ticket format (default: auto by extension)",
    )
    p_route.add_argument("-o", "--output", help="Write routed output to file instead of stdout")
    p_route.add_argument(
        "--output-format",
        choices=["table", "trace", "json", "jsonl"],
        default="table",
        help="Output presentation format (default: table)",
    )
    p_route.add_argument(
        "--no-trace",
        action="store_true",
        help="Omit per-rule trace array in JSON/JSONL output",
    )
    p_route.add_argument(
        "--no-corpus-fit",
        action="store_true",
        help="Do not fit TF-IDF document frequencies over the input batch",
    )
    p_route.set_defaults(func=_cmd_route)

    # explain
    p_explain = sub.add_parser(
        "explain", help="Inspect step-by-step routing trace for a single ticket"
    )
    p_explain.add_argument("-p", "--policy", required=True, help="Path to YAML or JSON policy file")
    p_explain.add_argument("-i", "--input", help="Optional tickets file to load a ticket from")
    p_explain.add_argument(
        "--format",
        choices=["auto", "jsonl", "json", "csv"],
        default="auto",
        help="Input format when --input is used",
    )
    p_explain.add_argument("--ticket-id", help="Ticket ID to select from --input (or ad-hoc ID)")
    p_explain.add_argument("--title", help="Ad-hoc ticket title")
    p_explain.add_argument("--body", help="Ad-hoc ticket body")
    p_explain.add_argument("--labels", help="Comma-separated labels for ad-hoc ticket")
    p_explain.add_argument("--paths", help="Comma-separated file paths for ad-hoc ticket")
    p_explain.add_argument("--tier", default="free", help="Customer tier (default: free)")
    p_explain.add_argument("--source", default="github", help="Ticket source (default: github)")
    p_explain.add_argument("--json", action="store_true", help="Emit JSON output")
    p_explain.set_defaults(func=_cmd_explain)

    # lint-rules
    p_lint = sub.add_parser(
        "lint-rules", help="Detect dead, shadowed, conflicting, or invalid policy rules"
    )
    p_lint.add_argument("-p", "--policy", required=True, help="Path to YAML or JSON policy file")
    p_lint.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on warnings in addition to errors",
    )
    p_lint.add_argument("--json", action="store_true", help="Emit JSON lint report")
    p_lint.set_defaults(func=_cmd_lint_rules)

    # eval
    p_eval = sub.add_parser(
        "eval", help="Backtest policy precision, recall, and F1 against labeled tickets"
    )
    p_eval.add_argument("-p", "--policy", required=True, help="Path to YAML or JSON policy file")
    p_eval.add_argument(
        "-i", "--input", required=True, help="Path to labeled tickets file (JSONL/JSON/CSV)"
    )
    p_eval.add_argument(
        "--format",
        choices=["auto", "jsonl", "json", "csv"],
        default="auto",
        help="Input ticket format (default: auto)",
    )
    p_eval.add_argument(
        "--min-accuracy",
        type=float,
        help="Fail with exit code 1 if team accuracy is below this threshold (0.0-1.0)",
    )
    p_eval.add_argument(
        "--min-macro-f1",
        type=float,
        help="Fail with exit code 1 if macro F1 is below this threshold (0.0-1.0)",
    )
    p_eval.add_argument(
        "--show-misrouted",
        type=int,
        default=10,
        help="Maximum misrouted tickets to display in text report (default: 10)",
    )
    p_eval.add_argument(
        "--no-corpus-fit",
        action="store_true",
        help="Do not fit TF-IDF document frequencies over the input batch",
    )
    p_eval.add_argument("--json", action="store_true", help="Emit JSON evaluation report")
    p_eval.set_defaults(func=_cmd_eval)

    # init-policy
    p_init = sub.add_parser("init-policy", help="Generate a starter YAML routing policy")
    p_init.add_argument(
        "-o", "--output", default="routing_policy.yaml", help="Destination YAML file path"
    )
    p_init.add_argument("--force", action="store_true", help="Overwrite destination if it exists")
    p_init.set_defaults(func=_cmd_init_policy)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (PolicyValidationError, TicketLoadError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
