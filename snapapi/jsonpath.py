from __future__ import annotations

import re

from snapapi.exceptions import JsonPathError

# The wildcard token. A tuple, so it never equals a quoted key: $['*'] reads
# the literal key "*".
WILDCARD = ("wildcard",)

FILTER_RE = re.compile(
    r"^\?\(\s*@\.([A-Za-z_][\w.]*)\s*==\s*(.*?)\s*\)$",
    re.DOTALL,
)


def extract(data, path):
    """Resolve a small JSONPath subset.

    Supported: ``$.a.b``, ``$.items.0.id``, ``$.items[0].id``, ``$.items[*].id``,
    ``$.paths.*`` (an object's values, in key order), quoted keys
    ``$.paths['/a/b']``, and equality filters ``$.items[?(@.status=="open")]`` /
    ``$.items[?(@.id==1)]``.

    A path with a wildcard or filter returns a list of the matches. With more
    than one, the list is flat: ``$.a[*].b[*]`` gives every ``b`` item, not a
    list per ``a``. Under a wildcard or filter, a branch that lacks the rest of
    the path is skipped (RFC 9535), so the list may be shorter or empty. A path
    without one still raises for a missing key, so typos are caught.
    """
    if path is None or path == "" or path == "$":
        return data
    if not isinstance(path, str) or not path.startswith("$"):
        raise JsonPathError(f"JSONPath must start with $: {path!r}")

    return _extract_tokens(data, _tokenize(path[1:]), path)


def count_matches(data, path):
    """Count how many concrete paths under ``path`` resolve.

    Used by ``exists`` / ``absent``. A present key whose value is ``null`` counts.
    Wildcards (``[*]``) and filters count each matching leaf independently, so
    ``exists`` means at least one match and ``absent`` means zero matches.
    """
    if path is None or path == "" or path == "$":
        return 1
    if not isinstance(path, str) or not path.startswith("$"):
        raise JsonPathError(f"JSONPath must start with $: {path!r}")
    return _count_tokens(data, _tokenize(path[1:]), path)


def _count_tokens(current, tokens, path):
    if not tokens:
        return 1
    token = tokens[0]
    rest = tokens[1:]
    if _is_filter(token):
        items = current if isinstance(current, list) else [current]
        filtered = [item for item in items if _match_filter(item, token)]
        if not rest:
            return len(filtered)
        return sum(_count_tokens(item, rest, path) for item in filtered)
    if token == WILDCARD:
        items = _wildcard_items(current)
        if items is None:
            return 0
        if not rest:
            return len(items)
        return sum(_count_tokens(item, rest, path) for item in items)
    try:
        nxt = _step(current, token, path)
    except JsonPathError:
        return 0
    return _count_tokens(nxt, rest, path)


def _extract_tokens(current, tokens, path):
    if not tokens:
        return current
    token = tokens[0]
    rest = tokens[1:]
    if _is_filter(token):
        items = current if isinstance(current, list) else [current]
        return _collect([item for item in items if _match_filter(item, token)], rest, path)
    if token == WILDCARD:
        items = _wildcard_items(current)
        if items is None:
            raise JsonPathError(f"Path {path} not found (at '*')")
        return _collect(items, rest, path)
    return _extract_tokens(_step(current, token, path), rest, path)


def _collect(items, rest, path):
    """Resolve ``rest`` under each item, as one flat list of matches.

    An item that lacks the rest of the path is no match and is skipped.
    """
    if not rest:
        return list(items)
    nested = any(_is_multi(token) for token in rest)
    out = []
    for item in items:
        try:
            value = _extract_tokens(item, rest, path)
        except JsonPathError:
            continue
        if nested:
            out.extend(value)
        else:
            out.append(value)
    return out


def _wildcard_items(current):
    if isinstance(current, list):
        return current
    if isinstance(current, dict):
        return list(current.values())
    return None


def _is_multi(token):
    return token == WILDCARD or _is_filter(token)


def _tokenize(remainder):
    tokens = []
    i = 0
    length = len(remainder)
    while i < length:
        char = remainder[i]
        if char == ".":
            i += 1
            if i >= length:
                raise JsonPathError("Trailing '.' in JSONPath")
            if remainder[i] == "[":
                continue
            start = i
            while i < length and remainder[i] not in ".[":
                i += 1
            key = remainder[start:i]
            if not key:
                raise JsonPathError("Empty path segment in JSONPath")
            if key == "*":
                tokens.append(WILDCARD)
            else:
                tokens.append(int(key) if key.isdigit() else key)
        elif char == "[":
            i += 1
            inner, i = _read_bracket(remainder, i)
            tokens.append(_parse_bracket(inner))
        else:
            raise JsonPathError(f"Invalid JSONPath near {remainder[i:]!r}")
    return tokens


def _read_bracket(remainder, i):
    start = i
    depth = 1
    in_string = None
    length = len(remainder)
    while i < length:
        char = remainder[i]
        if in_string:
            if char == "\\" and i + 1 < length:
                i += 2
                continue
            if char == in_string:
                in_string = None
            i += 1
            continue
        if char in ("'", '"'):
            in_string = char
            i += 1
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return remainder[start:i].strip(), i + 1
        i += 1
    raise JsonPathError("Unclosed '[' in JSONPath")


def _parse_bracket(inner):
    if not inner:
        raise JsonPathError("Empty [] in JSONPath")
    if inner == "*":
        return WILDCARD
    if inner.startswith("?"):
        match = FILTER_RE.match(inner)
        if not match:
            raise JsonPathError(
                f"Unsupported JSONPath filter {inner!r}; use ?(@.field==value)"
            )
        return ("filter", match.group(1), _parse_filter_value(match.group(2)))
    if (inner[0] == inner[-1]) and inner[0] in ("'", '"') and len(inner) >= 2:
        return inner[1:-1]
    if inner.isdigit() or (inner.startswith("-") and inner[1:].isdigit()):
        return int(inner)
    return inner


def _parse_filter_value(raw):
    text = (raw or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    lowered = text.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered == "null":
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


def _is_filter(token):
    return isinstance(token, tuple) and len(token) == 3 and token[0] == "filter"


def _match_filter(item, token):
    _, field, expected = token
    if not isinstance(item, dict):
        return False
    current = item
    for part in field.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return current == expected


def _step(current, token, path):
    try:
        if isinstance(token, int):
            if isinstance(current, dict):
                key = str(token)
                if key in current:
                    return current[key]
                if token in current:
                    return current[token]
                raise KeyError(token)
            return current[token]
        if isinstance(current, dict):
            return current[token]
        raise TypeError(type(current))
    except (KeyError, IndexError, TypeError) as exc:
        raise JsonPathError(f"Path {path} not found (at {token!r})") from exc
