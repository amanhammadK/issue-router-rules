"""Tests for YAML/JSON policy parser, policy validation, and ticket IO loaders."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from issue_router.io_loader import TicketLoadError, load_tickets, parse_tickets_text
from issue_router.policy import PolicyValidationError, load_policy, parse_policy_data
from issue_router.yaml_subset import PolicyParseError, parse_yaml_or_json


def test_parse_yaml_nested_mappings_sequences_and_flow() -> None:
    yaml_text = """
    # Policy header comment
    name: demo-policy
    version: "2.1"
    defaults:
      team: triage
      severity: low
      sla_hours: 72.5
    keyword_profiles:
      billing: [invoice, "credit card", 'vat, tax']
    rules:
      - id: r1
        enabled: true
        description: |
          Line one
          Line two
        when:
          labels_any: [bug, "high:priority"]
          min_keyword_score: 0.25
        assign: {team: billing, severity: high, priority_boost: 5}
      - id: r2
        enabled: false
        when:
          customer_tiers:
            - enterprise
            - pro
        assign:
          team: core
          severity: medium
          sla_hours: null
    """
    parsed = parse_yaml_or_json(yaml_text)
    assert parsed["name"] == "demo-policy"
    assert parsed["version"] == "2.1"
    assert parsed["defaults"]["sla_hours"] == 72.5
    assert parsed["keyword_profiles"]["billing"] == ["invoice", "credit card", "vat, tax"]
    assert len(parsed["rules"]) == 2
    assert parsed["rules"][0]["description"] == "Line one\nLine two"
    assert parsed["rules"][0]["when"]["labels_any"] == ["bug", "high:priority"]
    assert parsed["rules"][0]["assign"]["priority_boost"] == 5
    assert parsed["rules"][1]["enabled"] is False
    assert parsed["rules"][1]["assign"]["sla_hours"] is None


def test_parse_json_policy_directly() -> None:
    payload = {
        "name": "json-policy",
        "rules": [
            {
                "id": "sec",
                "when": {"labels_any": ["security"]},
                "assign": {"team": "secops", "severity": "critical"},
            }
        ],
    }
    policy = parse_policy_data(parse_yaml_or_json(json.dumps(payload)))
    assert policy.name == "json-policy"
    assert len(policy.rules) == 1
    assert policy.rules[0].action.team == "secops"


def test_yaml_rejects_tabs_and_unterminated_quotes() -> None:
    with pytest.raises(PolicyParseError, match="Tabs are not allowed"):
        parse_yaml_or_json("name: test\n\tbad: true\n")

    with pytest.raises(PolicyParseError, match="Unterminated"):
        parse_yaml_or_json('name: "unterminated\n')


def test_policy_strict_validation_catches_invalid_regex_and_profile() -> None:
    bad_regex_data = {
        "name": "bad",
        "rules": [
            {
                "id": "r1",
                "when": {"title_regex": "[unclosed"},
                "assign": {"team": "ops", "severity": "high"},
            }
        ],
    }
    with pytest.raises(PolicyValidationError, match="invalid title_regex"):
        parse_policy_data(bad_regex_data, strict=True)

    # Non-strict mode defers regex errors to lint_policy
    deferred = parse_policy_data(bad_regex_data, strict=False)
    assert deferred.rules[0].conditions.title_regex == "[unclosed"

    unknown_profile_data = {
        "name": "bad-profile",
        "rules": [
            {
                "id": "r1",
                "when": {"keyword_profile": "missing"},
                "assign": {"team": "ops", "severity": "high"},
            }
        ],
    }
    with pytest.raises(PolicyValidationError, match="unknown keyword_profile"):
        parse_policy_data(unknown_profile_data, strict=True)


def test_load_tickets_jsonl_csv_and_json(tmp_path: Path) -> None:
    jsonl_file = tmp_path / "tickets.jsonl"
    jsonl_file.write_text(
        '{"id": "1", "title": "Crash", "labels": ["bug", "p1"], "customer_tier": "Enterprise"}\n'
        "\n"
        '{"ticket_id": "2", "subject": "Refund", "tags": "billing;support",'
        ' "expected_team": "billing"}\n',
        encoding="utf-8",
    )
    tickets = load_tickets(jsonl_file)
    assert len(tickets) == 2
    assert tickets[0].customer_tier == "enterprise"
    assert tickets[0].labels == ("bug", "p1")
    assert tickets[1].id == "2"
    assert tickets[1].title == "Refund"
    assert tickets[1].labels == ("billing", "support")
    assert tickets[1].expected_team == "billing"

    csv_file = tmp_path / "tickets.csv"
    csv_file.write_text(
        "id,title,body,labels,paths,customer_tier,expected_team\n"
        '10,"SAML failure","Login loop","auth;bug","services/auth/sso.py",enterprise,identity\n',
        encoding="utf-8",
    )
    csv_tickets = load_tickets(csv_file)
    assert len(csv_tickets) == 1
    assert csv_tickets[0].paths == ("services/auth/sso.py",)
    assert csv_tickets[0].expected_team == "identity"

    json_tickets = parse_tickets_text('{"tickets": [{"id": "99", "title": "Ping"}]}', fmt="json")
    assert len(json_tickets) == 1
    assert json_tickets[0].id == "99"


def test_load_tickets_malformed_jsonl_raises(tmp_path: Path) -> None:
    bad_file = tmp_path / "broken.jsonl"
    bad_file.write_text('{"id": "1"}\n{not valid json}\n', encoding="utf-8")
    with pytest.raises(TicketLoadError, match="line 2"):
        load_tickets(bad_file)


def test_load_missing_policy_raises(tmp_path: Path) -> None:
    with pytest.raises(PolicyValidationError, match="Could not read policy"):
        load_policy(tmp_path / "nonexistent.yaml")
