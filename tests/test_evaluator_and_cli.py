"""Tests for offline backtesting evaluator and CLI subcommands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from issue_router.cli import main
from issue_router.evaluator import evaluate_policy
from issue_router.io_loader import load_tickets
from issue_router.policy import load_policy

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_POLICY = REPO_ROOT / "examples" / "routing_policy.yaml"
EXAMPLE_TICKETS = REPO_ROOT / "examples" / "historical_tickets.jsonl"


def test_evaluate_policy_metrics_on_example_dataset() -> None:
    policy = load_policy(EXAMPLE_POLICY)
    tickets = load_tickets(EXAMPLE_TICKETS)
    report = evaluate_policy(policy, tickets)

    assert report.total_tickets == 8
    assert report.evaluated_tickets == 8
    assert report.team_accuracy == 1.0
    assert report.macro_f1 == 1.0
    assert report.severity_accuracy == 1.0
    assert report.fallback_count == 1
    assert report.unused_rules == ()
    assert len(report.misrouted) == 0


def test_evaluate_policy_reports_misrouted_and_unused_rules(tmp_path: Path) -> None:
    policy_path = tmp_path / "policy.yaml"
    policy_path.write_text(
        """name: partial-policy
defaults:
  team: triage
  severity: medium
rules:
  - id: billing-only
    when:
      labels_any: [billing]
    assign:
      team: billing
      severity: medium
  - id: unused-security
    when:
      labels_any: [security]
    assign:
      team: security
      severity: critical
""",
        encoding="utf-8",
    )
    tickets_path = tmp_path / "labeled.jsonl"
    tickets_path.write_text(
        '{"id": "1", "title": "Invoice issue", "labels": ["billing"], "expected_team": "billing"}\n'
        '{"id": "2", "title": "Auth bug", "labels": ["auth"], "expected_team": "identity"}\n',
        encoding="utf-8",
    )
    report = evaluate_policy(load_policy(policy_path), load_tickets(tickets_path))
    assert report.team_accuracy == 0.5
    assert report.unused_rules == ("unused-security",)
    assert len(report.misrouted) == 1
    assert report.misrouted[0].ticket_id == "2"
    assert report.misrouted[0].expected_team == "identity"
    assert report.misrouted[0].predicted_team == "triage"


def test_cli_route_table_json_and_output_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = main(["route", "-p", str(EXAMPLE_POLICY), "-i", str(EXAMPLE_TICKETS)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "ISS-101" in out
    assert "security-label-critical" in out

    out_file = tmp_path / "routed.json"
    rc_json = main(
        [
            "route",
            "-p",
            str(EXAMPLE_POLICY),
            "-i",
            str(EXAMPLE_TICKETS),
            "--output-format",
            "json",
            "-o",
            str(out_file),
        ]
    )
    assert rc_json == 0
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(data) == 8
    assert data[0]["ticket_id"] == "ISS-101"
    assert "trace" in data[0]


def test_cli_explain_adhoc_and_by_ticket_id(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(
        [
            "explain",
            "-p",
            str(EXAMPLE_POLICY),
            "--title",
            "Duplicate Stripe invoice charge",
            "--body",
            "Need refund on subscription payment",
            "--tier",
            "enterprise",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "team=billing" in out
    assert "Evaluation Trace:" in out
    assert "[MATCH] billing-keywords" in out

    rc_id = main(
        [
            "explain",
            "-p",
            str(EXAMPLE_POLICY),
            "-i",
            str(EXAMPLE_TICKETS),
            "--ticket-id",
            "ISS-102",
            "--json",
        ]
    )
    assert rc_id == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["matched_rule_id"] == "enterprise-outage-regex"
    assert payload["sla_hours"] == 1.0

    rc_missing = main(
        [
            "explain",
            "-p",
            str(EXAMPLE_POLICY),
            "-i",
            str(EXAMPLE_TICKETS),
            "--ticket-id",
            "DOES-NOT-EXIST",
        ]
    )
    assert rc_missing == 2


def test_cli_lint_rules_clean_warning_strict_and_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc_clean = main(["lint-rules", "-p", str(EXAMPLE_POLICY), "--strict"])
    assert rc_clean == 0
    assert "OK: 0 errors, 0 warnings" in capsys.readouterr().out

    warn_policy = tmp_path / "warn.yaml"
    warn_policy.write_text(
        """name: warn-policy
rules:
  - id: r1
    when:
      labels_any: [bug]
    assign:
      team: core
      severity: medium
  - id: r2
    when:
      labels_any: [bug]
      customer_tiers: [enterprise]
    assign:
      team: sre
      severity: high
""",
        encoding="utf-8",
    )
    # Warnings exit 0 without --strict, exit 1 with --strict
    assert main(["lint-rules", "-p", str(warn_policy)]) == 0
    capsys.readouterr()
    assert main(["lint-rules", "-p", str(warn_policy), "--strict", "--json"]) == 1
    lint_json = json.loads(capsys.readouterr().out)
    assert lint_json["warning_count"] >= 2
    assert any(f["code"] == "SHADOWED_RULE" for f in lint_json["findings"])


def test_cli_eval_gates_and_init_policy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_pass = main(
        [
            "eval",
            "-p",
            str(EXAMPLE_POLICY),
            "-i",
            str(EXAMPLE_TICKETS),
            "--min-accuracy",
            "0.90",
            "--min-macro-f1",
            "0.90",
        ]
    )
    assert rc_pass == 0
    assert "Backtest Evaluation Summary" in capsys.readouterr().out

    # Create a failing gate scenario
    unmatched = tmp_path / "hard.jsonl"
    unmatched.write_text(
        '{"id": "X-1", "title": "Unrelated question", "expected_team": "billing"}\n',
        encoding="utf-8",
    )
    rc_fail = main(
        [
            "eval",
            "-p",
            str(EXAMPLE_POLICY),
            "-i",
            str(unmatched),
            "--min-accuracy",
            "0.80",
        ]
    )
    assert rc_fail == 1
    capsys.readouterr()

    # init-policy create + refuse overwrite + force overwrite
    dest = tmp_path / "starter.yaml"
    assert main(["init-policy", "-o", str(dest)]) == 0
    assert dest.exists()
    assert main(["init-policy", "-o", str(dest)]) == 2
    assert main(["init-policy", "-o", str(dest), "--force"]) == 0
    # Generated starter policy must pass strict lint!
    assert main(["lint-rules", "-p", str(dest), "--strict"]) == 0
