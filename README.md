# issue-router-rules

Declarative, explainable issue and support-ticket routing engine with priority scoring, SLA assignment, static rule linting, and offline backtesting. Pure Python 3.10+ standard library runtime with zero third-party dependencies.

## Overview

`issue-router-rules` evaluates ordered YAML or JSON routing policies against GitHub issues or support tickets (JSONL, JSON, or CSV). Instead of treating triage as a black-box classifier, each routing decision produces a complete audit trace showing which predicates passed or failed, the exact TF-IDF term contributions, the SLA matrix lookup, and the additive priority score breakdown.

Key capabilities:

- **Deterministic ordered rule evaluation**: Match regexes (`title_regex`, `body_regex`, `text_regex`), label sets (`labels_any`, `labels_all`, `labels_none`), normalized path globs (`paths_any`, `paths_all`), customer tiers, ticket sources, and TF-IDF keyword score thresholds.
- **Transparent TF-IDF keyword scoring**: Sublinear-TF, smooth-IDF cosine similarity with per-term dot-product contribution breakdowns, seeded from policy keyword profiles and optional ticket corpora.
- **Priority scoring and SLA matrix**: Computes a bounded `0-100` priority score (`severity_base + tier_boost + rule_boost + keyword_boost`) and resolves SLA hours from per-severity, per-tier matrices or per-rule overrides.
- **Static rule linter (`lint-rules`)**: Detects duplicate IDs, invalid regex patterns, unknown keyword profiles, invalid thresholds, contradictory label predicates, early catch-all rules, unreachable rules, shadowed rules, and conflicting target assignments.
- **Offline backtesting (`eval`)**: Evaluates routing accuracy, per-team precision/recall/F1, severity accuracy, fallback rate, rule hit counts, unused enabled rules, confusion matrices, and misrouted ticket samples with CI quality gates (`--min-accuracy`, `--min-macro-f1`).

## Architecture

```
  YAML / JSON Policy               JSONL / JSON / CSV Tickets
          |                                     |
          v                                     v
  +---------------+                     +---------------+
  | Policy Loader |                     | Ticket Loader |
  | (stdlib YAML) |                     +---------------+
  +-------+-------+                             |
          |                                     |
          +-------------------+                 |
          |                   |                 |
          v                   v                 v
  +---------------+   +-------------------------------+
  | Static Linter |   |         RoutingEngine         |
  | (lint-rules)  |   |  - Regex / Labels / Paths     |
  +---------------+   |  - Tier / Source predicates   |
                      |  - TF-IDF Cosine Scorer       |
                      |  - SLA Matrix + Priority Sum  |
                      +---------------+---------------+
                                      |
                       +--------------+--------------+
                       |                             |
                       v                             v
             +-------------------+         +-------------------+
             | Routing Decisions |         | Offline Backtest  |
             | + Condition Trace |         | Precision/Recall  |
             | (route / explain) |         |      (eval)       |
             +-------------------+         +-------------------+
```

## Installation

Requires Python 3.10 or newer. No external runtime packages are installed.

```bash
pip install git+https://github.com/amanhammadK/issue-router-rules.git
```

For local development with test and lint tools:

```bash
git clone https://github.com/amanhammadK/issue-router-rules.git
cd issue-router-rules
pip install -e ".[dev]"
```

## Quick Start

Generate a starter policy or run against the bundled examples in `examples/`:

```bash
issue-router init-policy -o routing_policy.yaml
```

### 1. Route a batch of tickets

```bash
issue-router route -p examples/routing_policy.yaml -i examples/historical_tickets.jsonl
```

Sample output:

```text
TICKET   TEAM      SEVERITY  SLA(h)  PRIORITY  RULE                     KW_SCORE
-------  --------  --------  ------  --------  -----------------------  --------
ISS-101  security  critical  1       100       security-label-critical  -
ISS-102  sre       critical  1       100       enterprise-outage-regex  -
ISS-103  identity  high      8       80        auth-code-paths          -
ISS-104  billing   medium    48      53        billing-keywords         0.329
ISS-105  identity  medium    12      64        auth-keywords            0.364
ISS-106  sre       high      12      79        infra-keywords           0.362
ISS-107  security  high      24      72        security-keywords        0.174
ISS-108  triage    medium    72      45        (fallback)               -
```

### 2. Inspect a full decision trace

```bash
issue-router explain -p examples/routing_policy.yaml -i examples/historical_tickets.jsonl --ticket-id ISS-104
```

Sample output:

```text
Ticket:   ISS-104
Assigned: team=billing  severity=medium  sla=48h  priority=53/100
Priority: severity_base=45, tier_boost=5, rule_boost=0, keyword_boost=3
Matched:  billing-keywords - Route invoice, payment, and subscription tickets to billing

Evaluation Trace:
  1. [MISS ] security-label-critical: failed 1/2 condition(s): labels_any
       - [FAIL] labels_any: none of ['security', 'vulnerability'] in ['support']
       - [PASS] labels_none: no forbidden labels present ['false-positive', 'spam']
  2. [MISS ] enterprise-outage-regex: failed 2/2 condition(s): title_regex, customer_tiers
       - [FAIL] title_regex: no match for /(outage|down|50[234]|sev1|data loss)/i
       - [FAIL] customer_tiers: tier 'pro' not in ['enterprise', 'business']
  3. [MISS ] auth-code-paths: failed 1/1 condition(s): paths_any
       - [FAIL] paths_any: no ticket paths matched ['services/auth/*', 'src/auth/*', 'packages/sso/*']
  4. [MISS ] security-keywords: failed 1/1 condition(s): keyword_score
       - [FAIL] keyword_score: tfidf=0.0000 < 0.1500 (terms: none)
  5. [MATCH] billing-keywords: all 1 condition(s) matched (keyword_score: tfidf=0.3289 >= 0.2200 (terms: invoice=0.066, payment=0.066, seat=0.066, stripe=0.066, vat=0.066))
       - [PASS] keyword_score: tfidf=0.3289 >= 0.2200 (terms: invoice=0.066, payment=0.066, seat=0.066, stripe=0.066, vat=0.066)
```

### 3. Lint routing policies in CI

```bash
issue-router lint-rules -p examples/routing_policy.yaml --strict
```

Sample output:

```text
OK: 0 errors, 0 warnings. Policy passed all static rule checks.
```

### 4. Backtest against labeled historical tickets

```bash
issue-router eval -p examples/routing_policy.yaml -i examples/historical_tickets.jsonl --min-accuracy 0.90 --min-macro-f1 0.90
```

Sample output:

```text
Backtest Evaluation Summary
---------------------------
Total tickets:     8
Labeled tickets:   8
Team accuracy:     100.00% (8/8)
Macro precision:   1.0000
Macro recall:      1.0000
Macro F1:          1.0000
Weighted F1:       1.0000
Severity accuracy: 100.00% (8 labeled)
Fallback rate:     12.50% (1 ticket)

Per-Team Metrics
TEAM      SUPPORT  PRED  TP  PRECISION  RECALL  F1
--------  -------  ----  --  ---------  ------  ------
billing   1        1     1   1.0000     1.0000  1.0000
identity  2        2     2   1.0000     1.0000  1.0000
security  2        2     2   1.0000     1.0000  1.0000
sre       2        2     2   1.0000     1.0000  1.0000
triage    1        1     1   1.0000     1.0000  1.0000

Rule Coverage
RULE_ID                  HITS
-----------------------  ----
security-label-critical  1
enterprise-outage-regex  1
auth-code-paths          1
security-keywords        1
billing-keywords         1
auth-keywords            1
infra-keywords           1
```

## Policy Schema Reference

Policies can be authored in YAML or JSON. Top-level keys:

- `name`, `version`: Metadata identifiers.
- `defaults`: Fallback `team`, `severity`, and `sla_hours` used when no rule matches.
- `severity_weights`: Map of severity name to base priority points.
- `tier_boosts`: Map of `customer_tier` to additive priority points.
- `sla_matrix`: Nested map `severity -> customer_tier|default -> sla_hours`.
- `keyword_profiles`: Named lists of domain keywords reused across rules.
- `rules`: Ordered list of rule objects evaluated top-to-bottom (first match wins).

Each rule supports:

- `id`, `description`, `enabled` (default `true`).
- `when` (or `conditions`):
  - `title_regex`, `body_regex`, `text_regex`
  - `labels_any`, `labels_all`, `labels_none`
  - `paths_any`, `paths_all` (glob patterns matched against normalized POSIX paths)
  - `customer_tiers`, `sources`
  - `keywords`, `keyword_profile`, `min_keyword_score` (default `0.15` when keywords are set)
- `assign` (or `action`):
  - `team` (required), `severity`, optional `sla_hours` override, optional `priority_boost`, optional `tags`.

## CLI Reference

| Subcommand | Required Flags | Optional Flags | Exit Codes |
| :--- | :--- | :--- | :--- |
| `route` | `-p/--policy`, `-i/--input` (`-` for stdin) | `--format auto\|jsonl\|json\|csv`, `--output-format table\|trace\|json\|jsonl`, `-o/--output`, `--no-trace`, `--no-corpus-fit` | `0` ok, `2` input/policy error |
| `explain` | `-p/--policy` plus `--input` or `--title/--body` | `--ticket-id`, `--format`, `--labels`, `--paths`, `--tier`, `--source`, `--json` | `0` ok, `2` missing ticket or input error |
| `lint-rules` | `-p/--policy` | `--strict` (fail on warnings), `--json` | `0` clean, `1` lint failure, `2` parse error |
| `eval` | `-p/--policy`, `-i/--input` | `--format`, `--min-accuracy`, `--min-macro-f1`, `--show-misrouted N`, `--no-corpus-fit`, `--json` | `0` pass, `1` gate failed, `2` invalid/unlabeled input |
| `init-policy` | none | `-o/--output` (default `routing_policy.yaml`), `--force` | `0` written, `2` exists without `--force` |

## Python API

```python
from issue_router import RoutingEngine, evaluate_policy, lint_policy, load_policy, load_tickets

policy = load_policy("examples/routing_policy.yaml")
assert lint_policy(policy) == []

tickets = load_tickets("examples/historical_tickets.jsonl")
engine = RoutingEngine(policy)
decisions = engine.route_many(tickets)

report = evaluate_policy(policy, tickets)
print(report.team_accuracy, report.macro_f1)
```

## Development

Run formatting, linting, and the test suite locally:

```bash
ruff format --check src tests
ruff check src tests
pytest -q
```

## License

MIT License. See [LICENSE](LICENSE).
