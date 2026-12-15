"""Pure-stdlib YAML 1.2 subset and JSON parser for declarative policy files.

Supports:
- Standard JSON documents (valid YAML 1.2)
- Block mappings and sequences with nested indentation
- Inline flow sequences ([a, b]) and flow mappings ({k: v})
- Single- and double-quoted strings with escape handling
- Block scalars (| and >)
- Booleans, null, integers, floats, and `#` comments
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


class PolicyParseError(ValueError):
    """Raised when a YAML or JSON policy document cannot be parsed."""

    def __init__(self, message: str, line: int | None = None) -> None:
        self.line = line
        prefix = f"Line {line}: " if line is not None else ""
        super().__init__(f"{prefix}{message}")


@dataclass(frozen=True)
class _Line:
    number: int
    indent: int
    text: str


_INT_RE = re.compile(r"^[+-]?(?:0|[1-9][0-9]*)$")
_FLOAT_RE = re.compile(r"^[+-]?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")


def parse_yaml_or_json(content: str) -> Any:
    """Parse a JSON or YAML subset string into Python objects."""
    stripped = content.lstrip("\ufeff \t\r\n")
    if not stripped:
        return {}
    if stripped[0] in ("{", "["):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise PolicyParseError(f"Invalid JSON: {exc.msg}", line=exc.lineno) from exc

    lines = _preprocess_lines(content)
    if not lines:
        return {}
    parser = _YamlParser(lines)
    value = parser.parse_block(lines[0].indent)
    if not parser.at_end():
        nxt = parser.peek()
        raise PolicyParseError(f"Unexpected trailing content: {nxt.text!r}", line=nxt.number)
    return value


def _strip_inline_comment(text: str) -> str:
    """Remove `# ...` comment outside single/double quotes."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#" and (idx == 0 or text[idx - 1].isspace()):
            return text[:idx].rstrip()
    return text.rstrip()


def _preprocess_lines(content: str) -> list[_Line]:
    result: list[_Line] = []
    raw_lines = content.lstrip("\ufeff").splitlines()
    for idx, raw in enumerate(raw_lines, start=1):
        if "\t" in raw[: len(raw) - len(raw.lstrip(" \t"))]:
            raise PolicyParseError("Tabs are not allowed for YAML indentation", line=idx)
        stripped_leading = raw.lstrip(" ")
        if not stripped_leading or stripped_leading.startswith("#"):
            continue
        if stripped_leading in ("---", "..."):
            continue
        indent = len(raw) - len(stripped_leading)
        cleaned = _strip_inline_comment(stripped_leading)
        if not cleaned:
            continue
        result.append(_Line(number=idx, indent=indent, text=cleaned))
    return result


def _find_key_colon(text: str) -> int:
    """Return index of mapping ':' separator outside quotes and flow brackets, or -1."""
    in_single = False
    in_double = False
    escaped = False
    bracket_depth = 0
    brace_depth = 0
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
        elif ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        elif ch == ":" and bracket_depth == 0 and brace_depth == 0:
            if idx + 1 == len(text) or text[idx + 1] == " ":
                return idx
    return -1


def _split_flow_items(inner: str, line: int) -> list[str]:
    """Split comma-separated flow collection items respecting quotes and nesting."""
    items: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_double:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
        elif ch == "'":
            in_single = True
            buf.append(ch)
        elif ch in ("[", "{"):
            depth += 1
            buf.append(ch)
        elif ch in ("]", "}"):
            depth -= 1
            if depth < 0:
                raise PolicyParseError("Unmatched closing bracket in flow collection", line=line)
            buf.append(ch)
        elif ch == "," and depth == 0:
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if depth != 0 or in_single or in_double:
        raise PolicyParseError("Unterminated flow collection or string", line=line)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _parse_scalar(text: str, line: int) -> Any:
    """Parse an inline YAML scalar or flow collection."""
    val = text.strip()
    if not val:
        return None
    if val.startswith("["):
        if not val.endswith("]"):
            raise PolicyParseError(f"Unterminated list literal: {val!r}", line=line)
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item, line) for item in _split_flow_items(inner, line)]
    if val.startswith("{"):
        if not val.endswith("}"):
            raise PolicyParseError(f"Unterminated mapping literal: {val!r}", line=line)
        inner = val[1:-1].strip()
        if not inner:
            return {}
        result: dict[str, Any] = {}
        for item in _split_flow_items(inner, line):
            colon = _find_key_colon(item)
            if colon == -1:
                raise PolicyParseError(f"Invalid mapping entry: {item!r}", line=line)
            key = str(_parse_scalar(item[:colon].strip(), line))
            result[key] = _parse_scalar(item[colon + 1 :].strip(), line)
        return result
    if val.startswith('"'):
        if len(val) < 2 or not val.endswith('"'):
            raise PolicyParseError(f"Unterminated double-quoted string: {val!r}", line=line)
        try:
            return json.loads(val)
        except json.JSONDecodeError as exc:
            raise PolicyParseError(f"Invalid double-quoted string: {exc.msg}", line=line) from exc
    if val.startswith("'"):
        if len(val) < 2 or not val.endswith("'"):
            raise PolicyParseError(f"Unterminated single-quoted string: {val!r}", line=line)
        return val[1:-1].replace("''", "'")

    lower = val.lower()
    if lower in ("null", "~"):
        return None
    if lower == "true":
        return True
    if lower == "false":
        return False
    if _INT_RE.match(val):
        return int(val)
    if _FLOAT_RE.match(val):
        return float(val)
    return val


class _YamlParser:
    def __init__(self, lines: list[_Line]) -> None:
        self._lines = lines
        self._pos = 0

    def at_end(self) -> bool:
        return self._pos >= len(self._lines)

    def peek(self) -> _Line:
        return self._lines[self._pos]

    def consume(self) -> _Line:
        line = self._lines[self._pos]
        self._pos += 1
        return line

    def parse_block(self, indent: int) -> Any:
        line = self.peek()
        if line.indent < indent:
            return None
        if line.text == "-" or line.text.startswith("- "):
            return self._parse_sequence(line.indent)
        colon = _find_key_colon(line.text)
        if colon != -1:
            return self._parse_mapping(line.indent)
        self.consume()
        return _parse_scalar(line.text, line.number)

    def _parse_block_scalar(self, style: str, parent_indent: int) -> str:
        folded = style.startswith(">")
        collected: list[str] = []
        block_indent: int | None = None
        while not self.at_end():
            nxt = self.peek()
            if nxt.indent <= parent_indent:
                break
            if block_indent is None:
                block_indent = nxt.indent
            self.consume()
            extra = " " * max(0, nxt.indent - block_indent)
            collected.append(extra + nxt.text)
        return (" " if folded else "\n").join(collected)

    def _parse_sequence(self, seq_indent: int) -> list[Any]:
        items: list[Any] = []
        while not self.at_end():
            line = self.peek()
            if line.indent < seq_indent:
                break
            if line.indent > seq_indent:
                raise PolicyParseError("Unexpected indentation inside sequence", line=line.number)
            if not (line.text == "-" or line.text.startswith("- ")):
                break

            self.consume()
            rest = line.text[1:].strip() if line.text.startswith("- ") else ""
            if not rest:
                if not self.at_end() and self.peek().indent > seq_indent:
                    items.append(self.parse_block(self.peek().indent))
                else:
                    items.append(None)
                continue

            colon = _find_key_colon(rest)
            if colon != -1 and not rest.startswith(("{", "[")):
                # Inline mapping item inside a sequence, e.g. `- id: rule-1`
                item_indent = seq_indent + 2
                mapping: dict[str, Any] = {}
                key = str(_parse_scalar(rest[:colon].strip(), line.number))
                val_text = rest[colon + 1 :].strip()
                mapping[key] = self._parse_mapping_value(val_text, item_indent, line.number)
                if not self.at_end() and self.peek().indent >= item_indent:
                    more = self._parse_mapping(self.peek().indent)
                    mapping.update(more)
                items.append(mapping)
            else:
                items.append(_parse_scalar(rest, line.number))
        return items

    def _parse_mapping(self, map_indent: int) -> dict[str, Any]:
        mapping: dict[str, Any] = {}
        while not self.at_end():
            line = self.peek()
            if line.indent < map_indent:
                break
            if line.indent > map_indent:
                raise PolicyParseError("Unexpected indentation inside mapping", line=line.number)
            if line.text == "-" or line.text.startswith("- "):
                break

            colon = _find_key_colon(line.text)
            if colon == -1:
                raise PolicyParseError(
                    f"Expected 'key: value' mapping entry, got {line.text!r}", line=line.number
                )
            self.consume()
            key = str(_parse_scalar(line.text[:colon].strip(), line.number))
            val_text = line.text[colon + 1 :].strip()
            mapping[key] = self._parse_mapping_value(val_text, map_indent, line.number)
        return mapping

    def _parse_mapping_value(self, val_text: str, parent_indent: int, line_num: int) -> Any:
        if val_text in ("|", "|-", ">", ">-"):
            return self._parse_block_scalar(val_text, parent_indent)
        if val_text:
            return _parse_scalar(val_text, line_num)
        if not self.at_end():
            nxt = self.peek()
            if nxt.indent > parent_indent:
                return self.parse_block(nxt.indent)
            if nxt.indent == parent_indent and (nxt.text == "-" or nxt.text.startswith("- ")):
                return self._parse_sequence(nxt.indent)
        return None
