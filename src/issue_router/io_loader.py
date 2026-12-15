"""Load and normalize GitHub issues or support tickets from JSONL, JSON, or CSV."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from issue_router.models import Ticket


class TicketLoadError(ValueError):
    """Raised when a ticket input file or stream cannot be parsed."""


def _parse_list_field(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, list):
        return tuple(str(item).strip() for item in raw if str(item).strip())
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return ()
        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return tuple(str(item).strip() for item in parsed if str(item).strip())
            except json.JSONDecodeError:
                pass
        sep = ";" if ";" in text else ","
        return tuple(part.strip() for part in text.split(sep) if part.strip())
    return (str(raw).strip(),)


def _first_present(row: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return default


def ticket_from_mapping(row: dict[str, Any], index: int) -> Ticket:
    """Convert a raw dictionary (from JSONL/JSON/CSV) into a normalized Ticket."""
    if not isinstance(row, dict):
        raise TicketLoadError(f"Ticket record #{index} must be a JSON object")

    ticket_id = str(_first_present(row, "id", "ticket_id", "number", default=f"ticket-{index}"))
    title = str(_first_present(row, "title", "subject", "summary", default="")).strip()
    body = str(_first_present(row, "body", "description", "message", "text", default="")).strip()
    labels = _parse_list_field(_first_present(row, "labels", "tags", default=()))
    paths = _parse_list_field(_first_present(row, "paths", "files", "changed_paths", default=()))
    customer_tier = (
        str(_first_present(row, "customer_tier", "tier", "plan", default="free")).strip().lower()
    )
    source = str(_first_present(row, "source", "channel", default="github")).strip().lower()

    expected_team_raw = _first_present(row, "expected_team", "actual_team", "ground_truth_team")
    expected_team = str(expected_team_raw).strip() if expected_team_raw is not None else None

    expected_sev_raw = _first_present(
        row, "expected_severity", "actual_severity", "ground_truth_severity"
    )
    expected_severity = (
        str(expected_sev_raw).strip().lower() if expected_sev_raw is not None else None
    )

    known_keys = {
        "id",
        "ticket_id",
        "number",
        "title",
        "subject",
        "summary",
        "body",
        "description",
        "message",
        "text",
        "labels",
        "tags",
        "paths",
        "files",
        "changed_paths",
        "customer_tier",
        "tier",
        "plan",
        "source",
        "channel",
        "expected_team",
        "actual_team",
        "ground_truth_team",
        "expected_severity",
        "actual_severity",
        "ground_truth_severity",
    }
    metadata = {k: v for k, v in row.items() if k not in known_keys and v not in (None, "")}

    return Ticket(
        id=ticket_id,
        title=title,
        body=body,
        labels=labels,
        paths=paths,
        customer_tier=customer_tier or "free",
        source=source or "github",
        metadata=metadata,
        expected_team=expected_team,
        expected_severity=expected_severity,
    )


def parse_tickets_text(content: str, fmt: str = "jsonl") -> list[Ticket]:
    """Parse tickets from text in `jsonl`, `json`, or `csv` format."""
    fmt_norm = fmt.strip().lower()
    if fmt_norm in ("jsonl", "ndjson"):
        tickets: list[Ticket] = []
        for lineno, line in enumerate(content.lstrip("\ufeff").splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise TicketLoadError(f"Invalid JSON on line {lineno}: {exc.msg}") from exc
            tickets.append(ticket_from_mapping(obj, len(tickets) + 1))
        return tickets

    if fmt_norm == "json":
        stripped = content.lstrip("\ufeff").strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise TicketLoadError(f"Invalid JSON input: {exc.msg}") from exc
        if isinstance(parsed, dict) and isinstance(parsed.get("tickets"), list):
            items = parsed["tickets"]
        elif isinstance(parsed, list):
            items = parsed
        else:
            raise TicketLoadError("JSON ticket input must be an array or {'tickets': [...]}")
        return [ticket_from_mapping(item, idx) for idx, item in enumerate(items, start=1)]

    if fmt_norm == "csv":
        stream = io.StringIO(content.lstrip("\ufeff"))
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            return []
        return [ticket_from_mapping(dict(row), idx) for idx, row in enumerate(reader, start=1)]

    raise TicketLoadError(f"Unsupported ticket format: '{fmt}' (expected jsonl, json, or csv)")


def detect_format(path: Path) -> str:
    """Infer input format from file extension."""
    suffix = path.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        return "jsonl"
    if suffix == ".json":
        return "json"
    if suffix == ".csv":
        return "csv"
    return "jsonl"


def load_tickets(path: str | Path, fmt: str = "auto") -> list[Ticket]:
    """Load tickets from a file path on disk."""
    file_path = Path(path)
    try:
        content = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TicketLoadError(f"Could not read ticket file '{file_path}': {exc}") from exc

    resolved_fmt = detect_format(file_path) if fmt == "auto" else fmt
    return parse_tickets_text(content, fmt=resolved_fmt)
