"""Core declarative rule + TF-IDF routing engine."""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable, Sequence

from issue_router.models import (
    ConditionEvaluation,
    Policy,
    RoutingDecision,
    Rule,
    RuleTrace,
    Ticket,
)
from issue_router.tfidf import TfIdfScorer

DEFAULT_MIN_KEYWORD_SCORE = 0.15


def _normalize_path(path: str) -> str:
    cleaned = path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.lstrip("/")


class RoutingEngine:
    """Evaluates ordered routing policies against tickets with full decision traces."""

    def __init__(
        self,
        policy: Policy,
        corpus_texts: Iterable[str] = (),
    ) -> None:
        self.policy = policy
        self._compiled_regex: dict[tuple[str, str], re.Pattern[str]] = {}
        self._scorer = TfIdfScorer()

        # Seed IDF statistics from policy keyword profiles and rule keyword sets so
        # single-ticket offline routing has meaningful term weighting.
        seed_docs: list[str] = []
        for terms in policy.keyword_profiles.values():
            if terms:
                seed_docs.append(" ".join(terms))
        for rule in policy.rules:
            kw = self._resolve_rule_keywords(rule)
            if kw:
                seed_docs.append(" ".join(kw))
            self._precompile_rule(rule)

        self._scorer.fit_documents(seed_docs)
        self._scorer.fit_documents(corpus_texts)

    def _precompile_rule(self, rule: Rule) -> None:
        cond = rule.conditions
        for field_name, pattern in (
            ("title_regex", cond.title_regex),
            ("body_regex", cond.body_regex),
            ("text_regex", cond.text_regex),
        ):
            if pattern is not None:
                self._compiled_regex[(rule.id, field_name)] = re.compile(pattern, re.IGNORECASE)

    def _resolve_rule_keywords(self, rule: Rule) -> tuple[str, ...]:
        terms: list[str] = []
        seen: set[str] = set()
        if rule.conditions.keyword_profile:
            profile_terms = self.policy.keyword_profiles.get(rule.conditions.keyword_profile, ())
            for term in profile_terms:
                if term not in seen:
                    seen.add(term)
                    terms.append(term)
        for term in rule.conditions.keywords:
            if term not in seen:
                seen.add(term)
                terms.append(term)
        return tuple(terms)

    def _resolve_sla_hours(
        self,
        severity: str,
        customer_tier: str,
        override_hours: float | None,
    ) -> float:
        if override_hours is not None:
            return override_hours
        tier_map = self.policy.sla_matrix.get(severity.lower(), {})
        tier_key = customer_tier.lower()
        if tier_key in tier_map:
            return tier_map[tier_key]
        if "default" in tier_map:
            return tier_map["default"]
        return self.policy.default_sla_hours

    def _compute_priority(
        self,
        severity: str,
        customer_tier: str,
        rule_boost: int,
        keyword_score: float | None,
    ) -> tuple[int, dict[str, int]]:
        severity_base = self.policy.severity_weights.get(severity.lower(), 45)
        tier_boost = self.policy.tier_boosts.get(customer_tier.lower(), 0)
        keyword_boost = round(keyword_score * 10) if keyword_score is not None else 0
        breakdown = {
            "severity_base": severity_base,
            "tier_boost": tier_boost,
            "rule_boost": rule_boost,
            "keyword_boost": keyword_boost,
        }
        raw_total = severity_base + tier_boost + rule_boost + keyword_boost
        return max(0, min(100, raw_total)), breakdown

    def _evaluate_rule(self, rule: Rule, ticket: Ticket) -> RuleTrace:
        if not rule.enabled:
            return RuleTrace(
                rule_id=rule.id,
                matched=False,
                skipped=True,
                reason="rule disabled",
            )

        cond = rule.conditions
        checks: list[ConditionEvaluation] = []
        keyword_score: float | None = None
        matched_terms: dict[str, float] = {}

        # 1. Regex checks
        for field_name, target_text in (
            ("title_regex", ticket.title),
            ("body_regex", ticket.body),
            ("text_regex", ticket.combined_text),
        ):
            pattern_str = getattr(cond, field_name)
            if pattern_str is None:
                continue
            compiled = self._compiled_regex.get((rule.id, field_name))
            if compiled is None:
                compiled = re.compile(pattern_str, re.IGNORECASE)
            match = compiled.search(target_text)
            if match:
                checks.append(
                    ConditionEvaluation(
                        condition=field_name,
                        passed=True,
                        detail=f"matched {match.group(0)!r} against /{pattern_str}/i",
                    )
                )
            else:
                checks.append(
                    ConditionEvaluation(
                        condition=field_name,
                        passed=False,
                        detail=f"no match for /{pattern_str}/i",
                    )
                )

        # 2. Label checks
        ticket_labels = {lbl.lower() for lbl in ticket.labels}
        if cond.labels_any:
            overlap = sorted(lbl for lbl in cond.labels_any if lbl in ticket_labels)
            checks.append(
                ConditionEvaluation(
                    condition="labels_any",
                    passed=bool(overlap),
                    detail=(
                        f"matched labels {overlap}"
                        if overlap
                        else f"none of {list(cond.labels_any)} in {sorted(ticket_labels)}"
                    ),
                )
            )
        if cond.labels_all:
            missing = sorted(lbl for lbl in cond.labels_all if lbl not in ticket_labels)
            checks.append(
                ConditionEvaluation(
                    condition="labels_all",
                    passed=not missing,
                    detail=(
                        f"all required labels present {list(cond.labels_all)}"
                        if not missing
                        else f"missing required labels {missing}"
                    ),
                )
            )
        if cond.labels_none:
            forbidden = sorted(lbl for lbl in cond.labels_none if lbl in ticket_labels)
            checks.append(
                ConditionEvaluation(
                    condition="labels_none",
                    passed=not forbidden,
                    detail=(
                        f"no forbidden labels present {list(cond.labels_none)}"
                        if not forbidden
                        else f"forbidden labels present {forbidden}"
                    ),
                )
            )

        # 3. Path glob checks
        norm_paths = [_normalize_path(p) for p in ticket.paths]
        if cond.paths_any:
            matched_pairs: list[str] = []
            for glob_pat in cond.paths_any:
                norm_pat = _normalize_path(glob_pat)
                for p in norm_paths:
                    if fnmatch.fnmatchcase(p, norm_pat):
                        matched_pairs.append(f"{p} (~ {glob_pat})")
                        break
            checks.append(
                ConditionEvaluation(
                    condition="paths_any",
                    passed=bool(matched_pairs),
                    detail=(
                        f"matched {', '.join(matched_pairs)}"
                        if matched_pairs
                        else f"no ticket paths matched {list(cond.paths_any)}"
                    ),
                )
            )
        if cond.paths_all:
            missing_globs: list[str] = []
            for glob_pat in cond.paths_all:
                norm_pat = _normalize_path(glob_pat)
                if not any(fnmatch.fnmatchcase(p, norm_pat) for p in norm_paths):
                    missing_globs.append(glob_pat)
            checks.append(
                ConditionEvaluation(
                    condition="paths_all",
                    passed=not missing_globs,
                    detail=(
                        f"all path patterns matched {list(cond.paths_all)}"
                        if not missing_globs
                        else f"unmatched required path patterns {missing_globs}"
                    ),
                )
            )

        # 4. Customer tier check
        if cond.customer_tiers:
            tier_val = ticket.customer_tier.lower()
            passed = tier_val in cond.customer_tiers
            checks.append(
                ConditionEvaluation(
                    condition="customer_tiers",
                    passed=passed,
                    detail=(
                        f"tier {tier_val!r} in {list(cond.customer_tiers)}"
                        if passed
                        else f"tier {tier_val!r} not in {list(cond.customer_tiers)}"
                    ),
                )
            )

        # 5. Source check
        if cond.sources:
            src_val = ticket.source.lower()
            passed = src_val in cond.sources
            checks.append(
                ConditionEvaluation(
                    condition="sources",
                    passed=passed,
                    detail=(
                        f"source {src_val!r} in {list(cond.sources)}"
                        if passed
                        else f"source {src_val!r} not in {list(cond.sources)}"
                    ),
                )
            )

        # 6. TF-IDF keyword score threshold
        resolved_keywords = self._resolve_rule_keywords(rule)
        if resolved_keywords:
            threshold = (
                cond.min_keyword_score
                if cond.min_keyword_score is not None
                else DEFAULT_MIN_KEYWORD_SCORE
            )
            keyword_score, matched_terms = self._scorer.score_keywords(
                ticket.combined_text,
                resolved_keywords,
            )
            passed = keyword_score >= threshold
            top_terms = list(matched_terms.items())[:5]
            terms_str = ", ".join(f"{t}={w:.3f}" for t, w in top_terms) if top_terms else "none"
            checks.append(
                ConditionEvaluation(
                    condition="keyword_score",
                    passed=passed,
                    detail=(
                        f"tfidf={keyword_score:.4f} >= {threshold:.4f} (terms: {terms_str})"
                        if passed
                        else f"tfidf={keyword_score:.4f} < {threshold:.4f} (terms: {terms_str})"
                    ),
                )
            )

        if not checks:
            return RuleTrace(
                rule_id=rule.id,
                matched=True,
                skipped=False,
                reason="unconditional catch-all rule matched",
                keyword_score=keyword_score,
                matched_terms=matched_terms,
                condition_results=(),
            )

        failed = [c for c in checks if not c.passed]
        if not failed:
            summary = "; ".join(f"{c.condition}: {c.detail}" for c in checks)
            return RuleTrace(
                rule_id=rule.id,
                matched=True,
                skipped=False,
                reason=f"all {len(checks)} condition(s) matched ({summary})",
                keyword_score=keyword_score,
                matched_terms=matched_terms,
                condition_results=tuple(checks),
            )

        failed_names = ", ".join(c.condition for c in failed)
        return RuleTrace(
            rule_id=rule.id,
            matched=False,
            skipped=False,
            reason=f"failed {len(failed)}/{len(checks)} condition(s): {failed_names}",
            keyword_score=keyword_score,
            matched_terms=matched_terms,
            condition_results=tuple(checks),
        )

    def route(self, ticket: Ticket) -> RoutingDecision:
        """Route a single ticket through the ordered policy rules."""
        trace: list[RuleTrace] = []
        for rule in self.policy.rules:
            result = self._evaluate_rule(rule, ticket)
            trace.append(result)
            if result.matched:
                sla_hours = self._resolve_sla_hours(
                    severity=rule.action.severity,
                    customer_tier=ticket.customer_tier,
                    override_hours=rule.action.sla_hours,
                )
                priority_score, breakdown = self._compute_priority(
                    severity=rule.action.severity,
                    customer_tier=ticket.customer_tier,
                    rule_boost=rule.action.priority_boost,
                    keyword_score=result.keyword_score,
                )
                return RoutingDecision(
                    ticket_id=ticket.id,
                    team=rule.action.team,
                    severity=rule.action.severity,
                    sla_hours=sla_hours,
                    priority_score=priority_score,
                    priority_breakdown=breakdown,
                    matched_rule_id=rule.id,
                    matched_rule_description=rule.description or rule.id,
                    used_fallback=False,
                    keyword_score=result.keyword_score,
                    tags=rule.action.tags,
                    trace=tuple(trace),
                )

        # Fallback to policy defaults
        sla_hours = self._resolve_sla_hours(
            severity=self.policy.default_severity,
            customer_tier=ticket.customer_tier,
            override_hours=None,
        )
        priority_score, breakdown = self._compute_priority(
            severity=self.policy.default_severity,
            customer_tier=ticket.customer_tier,
            rule_boost=0,
            keyword_score=None,
        )
        return RoutingDecision(
            ticket_id=ticket.id,
            team=self.policy.default_team,
            severity=self.policy.default_severity,
            sla_hours=sla_hours,
            priority_score=priority_score,
            priority_breakdown=breakdown,
            matched_rule_id=None,
            matched_rule_description="Policy fallback default (no rule matched)",
            used_fallback=True,
            keyword_score=None,
            tags=(),
            trace=tuple(trace),
        )

    def route_many(
        self,
        tickets: Sequence[Ticket],
        fit_corpus: bool = True,
    ) -> list[RoutingDecision]:
        """Route a batch of tickets, optionally fitting TF-IDF IDF over the batch."""
        if fit_corpus and tickets:
            engine = RoutingEngine(
                self.policy,
                corpus_texts=(t.combined_text for t in tickets),
            )
            return [engine.route(ticket) for ticket in tickets]
        return [self.route(ticket) for ticket in tickets]
