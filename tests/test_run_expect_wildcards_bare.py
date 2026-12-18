"""EXPECT / SAVE after RUN (#28), object wildcards (#27), keywords without a colon (#29)."""

import pytest

from snapapi.exceptions import ParseError
from snapapi.fmt import format_text
from tests.helpers import parse_dsl, run_dsl


def _suite(server, body):
    return f"SUITE: Local\nURL: {server.base_url}\n{body}"


SIGN_IN = """
HELPER: Sign in (username)
  POST: /login
  BODY: {"username": "${username}"}
"""


def _login_server(server):
    server.on(
        "POST",
        "/login",
        json={"token": "t-1"},
        headers={"Set-Cookie": "sid=s-1; Path=/; HttpOnly"},
    )
    server.on("POST", "/logout", json={"ok": True})
    server.on("GET", "/me", json={"ok": True})


# --- #28: EXPECT / SAVE after RUN ------------------------------------------


def test_expect_and_save_after_run_check_the_helpers_last_response(http_server):
    _login_server(http_server)
    http_server.on("GET", "/me/t-1", json={"ok": True})
    result, _, _ = run_dsl(_suite(http_server, SIGN_IN + """
TEST: Cookie flags
  RUN: Sign in("jordan")
  EXPECT: status == 200
  EXPECT: cookie sid httponly
  EXPECT: json $.token == "t-1"
  SAVE: token FROM $.token
  GET: /me/${token}
  EXPECT: status == 200
"""))
    assert result.ok, result.tests[0].error
    assert [item["path"] for item in http_server.requests] == ["/login", "/me/t-1"]


def test_failed_check_after_run_fails_the_test(http_server):
    _login_server(http_server)
    result, _, output = run_dsl(_suite(http_server, SIGN_IN + """
TEST: Wrong status
  RUN: Sign in("jordan")
  EXPECT: status == 201
  GET: /me
"""))
    assert not result.ok
    assert "expected 201, got 200" in result.tests[0].error
    # The test stops at the failed check.
    assert [item["path"] for item in http_server.requests] == ["/login"]
    assert "expected 201, got 200" in output


def test_check_after_run_ignores_the_helpers_teardown(http_server):
    _login_server(http_server)
    result, _, _ = run_dsl(_suite(http_server, """
HELPER: Log out
  POST: /logout

HELPER: Sign in then clean up
TEARDOWN: Log out
  POST: /login

TEST: T
  RUN: Sign in then clean up
  EXPECT: json $.token == "t-1"
"""))
    assert result.ok, result.tests[0].error
    assert [item["path"] for item in http_server.requests] == ["/login", "/logout"]


def test_run_at_the_end_of_a_helper_passes_its_response_up(http_server):
    _login_server(http_server)
    result, _, _ = run_dsl(_suite(http_server, SIGN_IN + """
HELPER: Outer
  GET: /me
  RUN: Sign in("x")

TEST: T
  RUN: Outer
  EXPECT: json $.token == "t-1"
"""))
    assert result.ok, result.tests[0].error


def test_check_after_run_without_a_request_is_an_error(http_server):
    result, _, _ = run_dsl(_suite(http_server, """
HELPER: Nothing
  SET: x = 1

TEST: T
  RUN: Nothing
  EXPECT: status == 200
"""))
    assert not result.ok
    assert "RUN 'Nothing' sent no request" in result.tests[0].error


def test_retry_after_run_is_rejected():
    with pytest.raises(ParseError, match="RETRY can't be used on an EXPECT after RUN"):
        parse_dsl("""SUITE: X
URL: http://x
HELPER: H
  GET: /a
TEST: T
  RUN: H
  EXPECT: status == 200 RETRY 3
""")


def test_expect_without_request_or_run_names_both():
    with pytest.raises(ParseError, match="EXPECT must follow a REQUEST or RUN"):
        parse_dsl("SUITE: X\nURL: http://x\nTEST: T\n  EXPECT: status == 200\n")


def test_lint_counts_a_save_after_run():
    from snapapi.lint import lint_suite

    suite = parse_dsl("""SUITE: X
URL: http://x
HELPER: Sign in
  POST: /login

TEST: T
  RUN: Sign in
  SAVE: token FROM $.token
  GET: /me/${token}
""")
    issues = lint_suite(suite)
    assert [issue for issue in issues if issue["level"] == "error"] == []


# --- #27: wildcards over object values --------------------------------------


OPENAPI = {
    "paths": {
        "/a": {"get": {"responses": {"422": {"$ref": "#/components/schemas/V"}}}},
        "/b": {
            "post": {"responses": {"422": {"$ref": "#/components/schemas/V"}}},
            "put": {"responses": {"422": {"$ref": "#/components/schemas/V"}}},
        },
    }
}


def test_each_and_same_items_over_object_wildcards(http_server):
    http_server.on("GET", "/openapi.json", json=OPENAPI)
    result, _, _ = run_dsl(_suite(http_server, """
TEST: Every 422 uses the validation schema
  GET: /openapi.json
  EXPECT: json $.paths.*.*.responses['422'] each $['$ref'] == "#/components/schemas/V"
  EXPECT: json $.paths.*.* length == 3
  EXPECT: json $.paths.*.*.responses['422']['$ref'] same-items ["#/components/schemas/V", "#/components/schemas/V", "#/components/schemas/V"]
  EXPECT: json $.paths.* exists
"""))
    assert result.ok, result.tests[0].error


# --- #29: keywords that take no value need no colon -------------------------


def test_bare_keywords_parse_like_their_colon_form():
    bare = parse_dsl("""SUITE: X
URL: http://x
CLEAR-COOKIES
TEST: A
ONLY
QUARANTINE
  GET: /a
  CLEAR-COOKIES
TEST: B
SKIP
  GET: /b
""")
    colon = parse_dsl("""SUITE: X
URL: http://x
CLEAR-COOKIES:
TEST: A
ONLY:
QUARANTINE:
  GET: /a
  CLEAR-COOKIES:
TEST: B
SKIP:
  GET: /b
""")
    for one, two in zip(bare["tests"], colon["tests"]):
        for key in ("only", "skip", "quarantine", "cookie_ops"):
            assert one[key] == two[key], key
        assert one["steps"][0]["cookie_ops"] == two["steps"][0]["cookie_ops"]
    assert bare["cookie_ops"] == colon["cookie_ops"] == [{"kind": "clear", "names": []}]


def test_bare_keyword_ends_an_examples_table():
    suite = parse_dsl("""SUITE: X
URL: http://x
TEST: A
EXAMPLES:
  n
  1
  2
SKIP
  GET: /a
""")
    test = suite["tests"][0]
    assert test["examples"] == [{"n": "1"}, {"n": "2"}]
    assert test["skip"] == "skipped"


def test_other_bare_words_are_still_invalid():
    with pytest.raises(ParseError, match="Invalid line"):
        parse_dsl("SUITE: X\nURL: http://x\nTEST: A\n  GET\n")


def test_fmt_keeps_bare_keywords():
    text = "SUITE: X\nTEST: A\nSKIP\n  GET: /a\n  CLEAR-COOKIES\n"
    assert format_text(text) == "SUITE: X\nTEST: A\n  SKIP\n  GET: /a\n  CLEAR-COOKIES\n"
