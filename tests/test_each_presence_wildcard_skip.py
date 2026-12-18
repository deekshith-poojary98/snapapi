"""`each <subpath> exists|absent` (#32) and wildcards that skip branches without the key (#31)."""

import pytest

from snapapi.exceptions import ParseError
from tests.helpers import parse_dsl, run_dsl


def _suite(server, body):
    return f"SUITE: Local\nURL: {server.base_url}\n{body}"


def _check(line):
    suite = parse_dsl(f"SUITE: X\nTEST: A\n  GET: /x\n  EXPECT: {line}\n")
    return suite["tests"][0]["steps"][0]["checks"][0]


def _run_check(server, body, line):
    server.on("GET", "/doc", json=body)
    result, _, _ = run_dsl(_suite(server, f"TEST: T\n  GET: /doc\n  EXPECT: {line}\n"))
    return result.tests[0]


# --- #32: each ... exists / absent -------------------------------------------


@pytest.mark.parametrize(
    "line, operator",
    [
        ("json $.list each $.ok exists", "EXISTS"),
        ("json $.list each $.ok present", "EXISTS"),
        ("json $.list each ok absent", "ABSENT"),
        ("json $.list each $.ok not exists", "ABSENT"),
    ],
)
def test_each_presence_parses(line, operator):
    check = _check(line)
    assert check["path"] == "$.list"
    assert check["operator"] == "EACH"
    assert check["each_operator"] == operator


@pytest.mark.parametrize(
    "line, passes",
    [
        ("json $.list each $.ok exists", True),
        ("json $.list each $.ok absent", False),
        ("json $.list each $.secret absent", True),
        ("json $.list each $.secret exists", False),
        ("json $.list each $.maybe exists", True),
    ],
)
def test_each_presence_runs(http_server, line, passes):
    body = {"list": [{"ok": 1, "maybe": None}, {"ok": 1, "maybe": 0}]}
    test = _run_check(http_server, body, line)
    assert (test.status == "passed") is passes, test.error


def test_each_presence_failure_names_the_item(http_server):
    body = {"list": [{"ok": 1}, {"nope": 1}, {"ok": 1}]}
    test = _run_check(http_server, body, "json $.list each $.ok exists")
    assert test.error == "JSON $.list[1] $.ok should exist"
    http_server.requests.clear()
    body = {"list": [{"ok": 1}, {"secret": "x"}]}
    test = _run_check(http_server, body, "json $.list each $.secret absent")
    assert test.error == "JSON $.list[1] $.secret should be absent, found 1 match(es)"


@pytest.mark.parametrize(
    "line",
    [
        "json $.list each $.ok empty",
        "json $.list each $.ok unique",
        "json $.a b exists",
    ],
)
def test_json_path_with_a_bare_space_is_a_parse_error(line):
    with pytest.raises(ParseError, match="has a space outside quotes or brackets"):
        _check(line)


def test_spaces_inside_quotes_and_filters_are_fine():
    assert _check("json $['a b'] exists")["path"] == "$['a b']"
    assert _check('json $.items[?(@.status == "open")] exists')["operator"] == "EXISTS"
    assert _check('json $.x == "a b"')["value"] == "a b"


# --- #31: wildcards skip branches that lack the next key ---------------------


OPENAPI = {
    "paths": {
        "/health": {"get": {"responses": {"200": {}}}},
        "/a": {
            "post": {
                "responses": {
                    "422": {
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/HTTPValidationError"}
                            }
                        }
                    }
                }
            }
        },
        "/b": {"patch": {"responses": {"422": {"description": "no schema"}}}},
    }
}

EACH_422 = (
    "json $.paths.*.*.responses['422'] each $.content['application/json'].schema['$ref']"
    ' == "#/components/schemas/HTTPValidationError"'
)


def test_wildcard_length_counts_only_branches_with_the_key(http_server):
    test = _run_check(http_server, OPENAPI, "json $.paths.*.*.responses['422'] length == 2")
    assert test.status == "passed", test.error


def test_each_still_fails_on_an_item_without_its_subpath(http_server):
    test = _run_check(http_server, OPENAPI, EACH_422)
    assert test.status == "failed"
    assert "$.paths.*.*.responses['422'][1]" in test.error
    assert "not found" in test.error


def test_each_passes_once_every_422_has_the_schema(http_server):
    fixed = {"paths": {key: value for key, value in OPENAPI["paths"].items() if key != "/b"}}
    test = _run_check(http_server, fixed, EACH_422)
    assert test.status == "passed", test.error


def test_path_without_wildcard_still_fails_on_a_missing_key(http_server):
    test = _run_check(http_server, OPENAPI, "json $.paths['/health'].get.responses['422'] exists")
    assert test.status == "failed"
    http_server.requests.clear()
    test = _run_check(http_server, OPENAPI, "json $.paths['/health'].get.responses['422'] == {}")
    assert test.status == "failed"
    assert "not found" in test.error


def test_wildcard_matching_nothing_gives_an_empty_list(http_server):
    test = _run_check(http_server, OPENAPI, "json $.paths.*.*.responses['500'] length == 0")
    assert test.status == "passed", test.error
