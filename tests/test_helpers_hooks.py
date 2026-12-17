"""Parameterized helpers / several SETUPs / RUN (#7), HOOK (#13), EXAMPLES: FROM (#11)."""

import pytest

from snapapi.exceptions import ParseError
from tests.helpers import parse_dsl, run_dsl


def _suite(server, body):
    return f"SUITE: Local\nURL: {server.base_url}\n{body}"


def _login_server(server):
    server.on("POST", "/login", json={"token": "t-1"}, headers={"Set-Cookie": "sid=s-1; Path=/"})
    server.on("POST", "/reset", json={"ok": True})
    server.on("GET", "/users", json={"ok": True})
    server.on("GET", "/me", json={"ok": True})


SIGN_IN = """
HELPER: Fresh database
  POST: /reset

HELPER: Sign in (username, password)
  POST: /login
  BODY: {"username": "${username}", "password": "${password}"}
  SAVE: token FROM $.token
"""


def _paths(server):
    return [(item["method"], item["path"]) for item in server.requests]


# --- #7: parameterized helpers, several SETUPs, RUN -------------------------


def test_setup_list_runs_in_order_with_positional_and_named_args(http_server):
    _login_server(http_server)
    result, engine, _ = run_dsl(_suite(http_server, SIGN_IN + """
TEST: Admin sees users
SETUP: Fresh database, Sign in("alex.rivera", password="Admin, 1!")
  GET: /users
  EXPECT: status == 200
"""))
    assert result.ok, result.tests[0].error
    assert _paths(http_server) == [("POST", "/reset"), ("POST", "/login"), ("GET", "/users")]
    assert http_server.requests[1]["json"] == {"username": "alex.rivera", "password": "Admin, 1!"}
    assert [t.name for t in result.tests] == ["Admin sees users"]


def test_run_step_runs_helper_inline_and_saves_reach_the_test(http_server):
    _login_server(http_server)
    http_server.on("GET", "/me/t-1", json={"ok": True})
    result, engine, _ = run_dsl(_suite(http_server, "SET: user alex\n" + SIGN_IN + """
TEST: Inline
  GET: /users
  RUN: Sign in("${user}", "pw")
  GET: /me/${token}
  EXPECT: status == 200
"""))
    assert result.ok, result.tests[0].error
    assert _paths(http_server) == [("GET", "/users"), ("POST", "/login"), ("GET", "/me/t-1")]
    assert http_server.requests[1]["json"] == {"username": "alex", "password": "pw"}


def test_helper_parameters_do_not_leak_and_restore_shadowed_values(http_server):
    _login_server(http_server)
    result, engine, _ = run_dsl(_suite(http_server, "SET: username outer\n" + SIGN_IN + """
TEST: Shadow
  RUN: Sign in("inner", "pw")
  GET: /users?u=${username}
"""))
    assert result.ok, result.tests[0].error
    assert http_server.requests[0]["json"]["username"] == "inner"
    assert http_server.requests[1]["query"] == "u=outer"
    assert "password" not in engine.variables


def test_typed_arguments_keep_their_json_type(http_server):
    http_server.on("POST", "/settings", json={"ok": True})
    result, _, _ = run_dsl(_suite(http_server, """
HELPER: Save settings (days, enabled, tags)
  POST: /settings
  BODY: {"days": ${days}, "enabled": ${enabled}, "tags": ${tags}}
TEST: Typed
  RUN: Save settings(30, true, ["a", "b"])
"""))
    assert result.ok, result.tests[0].error
    assert http_server.requests[0]["json"] == {"days": 30, "enabled": True, "tags": ["a", "b"]}


@pytest.mark.parametrize("via", ["SETUP: Sign in(\"a\", \"b\")", "  RUN: Sign in(\"a\", \"b\")"])
def test_helper_cookies_reach_the_test(http_server, via):
    _login_server(http_server)
    setup, run = (via, "") if via.startswith("SETUP") else ("", via)
    result, _, _ = run_dsl(_suite(http_server, SIGN_IN + f"""
TEST: Cookie login
{setup}
{run}
  GET: /me
"""))
    assert result.ok, result.tests[0].error
    assert http_server.requests[-1]["headers"].get("Cookie") == "sid=s-1"


def test_teardown_shares_the_cookie_jar_and_tests_do_not(http_server):
    _login_server(http_server)
    http_server.on("POST", "/logout", json={"ok": True})
    result, _, _ = run_dsl(_suite(http_server, SIGN_IN + """
HELPER: Sign out
  POST: /logout
TEST: First
SETUP: Sign in("a", "b")
TEARDOWN: Sign out
  GET: /me
TEST: Second
  GET: /me
"""))
    assert result.ok
    logout = [r for r in http_server.requests if r["path"] == "/logout"][0]
    assert logout["headers"].get("Cookie") == "sid=s-1"
    assert "Cookie" not in http_server.requests[-1]["headers"]


def test_run_failure_names_the_helper(http_server):
    http_server.on("POST", "/login", status=401, json={})
    result, _, output = run_dsl(_suite(http_server, """
HELPER: Sign in (username)
  POST: /login
  EXPECT: status == 200
TEST: T
  RUN: Sign in("bad")
"""))
    assert not result.ok
    assert result.tests[0].error.startswith("RUN 'Sign in' failed: ")
    assert "run Sign in" in output


def test_existing_names_with_parentheses_or_commas_still_work(http_server):
    _login_server(http_server)
    result, _, _ = run_dsl(_suite(http_server, """
TEST: Create user (admin)
  POST: /reset
HELPER: Seed, then wait
  POST: /reset
TEST: Uses them
SETUP: Create user (admin)
TEARDOWN: Seed, then wait
  GET: /users
"""))
    assert result.ok, [(t.name, t.error) for t in result.tests]
    assert [t.name for t in result.tests] == ["Uses them"]


@pytest.mark.parametrize(
    "body, message",
    [
        ("SETUP: Sign in(\"a\")", "missing argument(s): password"),
        ("SETUP: Sign in(\"a\", \"b\", \"c\")", "takes 2 argument(s), got 3"),
        ("SETUP: Sign in(\"a\", pw=\"b\")", "has no parameter 'pw'"),
        ("SETUP: Fresh database(\"x\")", "'Fresh database' takes no arguments"),
        ("SETUP: Sign in(username=\"a\", \"b\")", "Positional arguments must come before named ones"),
        ("  RUN: Nope(\"a\")", "Unknown RUN test 'Nope'"),
        ("  RUN: Fresh database, Sign in", "RUN takes one HELPER"),
    ],
)
def test_call_errors_are_parse_errors(body, message):
    with pytest.raises(ParseError, match=message.replace("(", r"\(").replace(")", r"\)")):
        parse_dsl(f"SUITE: S\n{SIGN_IN}\nTEST: T\n{body}\n  GET: /x\n")


def test_run_cycle_is_detected():
    with pytest.raises(ParseError, match="cycle"):
        parse_dsl("SUITE: S\nHELPER: A\n  RUN: B\nHELPER: B\n  RUN: A\nTEST: T\n  RUN: A\n")


def test_helper_params_must_be_names():
    with pytest.raises(ParseError, match="HELPER parameters must be names"):
        parse_dsl("SUITE: S\nHELPER: Sign in (user name)\n  GET: /x\n")


# --- #13: HOOK -------------------------------------------------------------


class _Fixtures:
    def __init__(self):
        self.calls = []

    def plugins(self):
        def reset_database():
            self.calls.append("reset")

        def make_token(user, ttl):
            self.calls.append(f"token:{user}:{ttl}")
            return f"tok-{user}-{ttl}"

        def seed():
            self.calls.append("seed")
            return {"orderId": 42, "region": "eu"}

        def boom():
            raise RuntimeError("database is locked")

        def nothing():
            return None

        return {
            "fixtures.reset_database": reset_database,
            "fixtures.make_token": make_token,
            "fixtures.seed": seed,
            "fixtures.boom": boom,
            "fixtures.nothing": nothing,
        }


def test_suite_hook_runs_once_and_test_hooks_run_per_test_and_row(http_server):
    http_server.on("GET", "/orders/42", json={"ok": True})
    http_server.on("GET", "/token/tok-ada-60", json={"ok": True})
    fixtures = _Fixtures()
    result, engine, output = run_dsl(
        _suite(http_server, """
HOOK: fixtures.reset_database
SET: user ada
TEST: Seeded order
HOOK: fixtures.seed()
  GET: /orders/${orderId}
  EXPECT: status == 200
TEST: Token per row
EXAMPLES:
case
one
two
HOOK: token = fixtures.make_token(${user}, 60)
  GET: /token/${token}
  EXPECT: status == 200
"""),
        plugins=fixtures.plugins(),
    )
    assert result.ok, [(t.name, t.error) for t in result.tests]
    assert fixtures.calls == ["reset", "seed", "token:ada:60", "token:ada:60"]
    assert "hook fixtures.reset_database" in output


def test_hook_failure_fails_the_test_with_the_error(http_server):
    http_server.on("GET", "/x", json={})
    result, _, _ = run_dsl(
        _suite(http_server, "TEST: T\nHOOK: fixtures.boom()\n  GET: /x\n"),
        plugins=_Fixtures().plugins(),
    )
    assert not result.ok
    assert result.tests[0].error == "HOOK fixtures.boom failed: database is locked"
    assert http_server.requests == []


def test_suite_hook_failure_stops_the_suite(http_server):
    result, _, _ = run_dsl(
        _suite(http_server, "HOOK: fixtures.boom\nTEST: T\n  GET: /x\n"),
        plugins=_Fixtures().plugins(),
    )
    assert not result.ok
    assert result.error_name == "HOOK"
    assert "database is locked" in result.error
    assert http_server.requests == []


def test_hook_assigning_none_is_an_error(http_server):
    result, _, _ = run_dsl(
        _suite(http_server, "TEST: T\nHOOK: v = fixtures.nothing()\n  GET: /x\n"),
        plugins=_Fixtures().plugins(),
    )
    assert "returned None, so ${v} can't be set" in result.tests[0].error


def test_unknown_hook_function(http_server):
    result, _, _ = run_dsl(_suite(http_server, "TEST: T\nHOOK: fixtures.missing()\n  GET: /x\n"), plugins={})
    assert not result.ok
    assert "fixtures.missing" in result.tests[0].error


def test_hook_after_a_request_is_a_parse_error():
    with pytest.raises(ParseError, match="HOOK must come before the first request"):
        parse_dsl("SUITE: S\nTEST: T\n  GET: /x\n  HOOK: fixtures.seed()\n")


# --- #11: EXAMPLES: FROM -----------------------------------------------------


def _filters_server(server, roles):
    server.on("GET", "/users/filters", json={"roles": [{"value": role} for role in roles]})
    for role in roles:
        server.on("GET", "/users", json={"ok": True})


def test_examples_from_runs_once_per_value(http_server):
    _filters_server(http_server, ["employee", "manager", "admin"])
    result, _, output = run_dsl(_suite(http_server, """
TEST: Every role filter is accepted
EXAMPLES: FROM GET /users/filters $.roles[*].value AS role
  GET: /users
  PARAM: role ${role}
  EXPECT: status == 200
"""))
    assert result.ok, [(t.name, t.error) for t in result.tests]
    assert [t.name for t in result.tests] == [
        "Every role filter is accepted [employee]",
        "Every role filter is accepted [manager]",
        "Every role filter is accepted [admin]",
    ]
    assert [r["query"] for r in http_server.requests[1:]] == ["role=employee", "role=manager", "role=admin"]
    assert "examples from GET /users/filters" in output
    assert "__snapapi" not in output


def test_examples_from_default_name_and_test_headers(http_server):
    _filters_server(http_server, ["employee"])
    result, _, _ = run_dsl(_suite(http_server, """
TEST: Default name
HEADER X-Api-Key: k-1
EXAMPLES: FROM GET /users/filters $.roles[*].value
  GET: /users?role=${value}
"""))
    assert result.ok, result.tests[0].error
    assert http_server.requests[0]["headers"].get("X-Api-Key") == "k-1"
    assert http_server.requests[1]["query"] == "role=employee"


@pytest.mark.parametrize(
    "payload, status, message",
    [
        ({"roles": []}, 200, "returned no values, so the test would not run"),
        ({"other": 1}, 200, "failed"),
        ({"roles": [{"value": "x"}]}, 500, None),
    ],
)
def test_examples_from_failures_fail_the_test(http_server, payload, status, message):
    http_server.on("GET", "/users/filters", status=status, json=payload)
    result, engine, _ = run_dsl(_suite(http_server, """
TEST: Roles
EXAMPLES: FROM GET /users/filters $.roles[*].value AS role
  GET: /users
"""))
    if message is None:
        # A 500 with a body still yields values: the rows run against /users (404 here, no checks).
        assert [t.name for t in result.tests] == ["Roles [x]"]
        return
    assert not result.ok
    assert len(result.tests) == 1 and result.tests[0].name == "Roles"
    assert message in result.tests[0].error
    assert "EXAMPLES FROM GET /users/filters" in result.tests[0].error


def test_examples_from_parse_error():
    with pytest.raises(ParseError, match="EXAMPLES FROM must look like"):
        parse_dsl("SUITE: S\nTEST: T\nEXAMPLES: FROM /users $.x\n  GET: /x\n")


# --- lint -------------------------------------------------------------------


def test_lint_knows_params_example_columns_and_hook_variables():
    from snapapi.lint import lint_suite

    suite = parse_dsl(SIGN_IN + """
TEST: Columns
EXAMPLES:
case,code
a,200
  GET: /x/${case}/${code}
TEST: From
HOOK: tok = fixtures.make_token()
EXAMPLES: FROM GET /f $.roles[*] AS role
  RUN: Sign in("${role}", "${nope}")
  GET: /y/${role}/${tok}/${token}
""")
    issues = lint_suite(suite, plugins={"fixtures.make_token"})
    assert [(i["code"], i["message"]) for i in issues] == [("undefined-var", "Undefined variable ${nope}")]


def test_lint_skips_undefined_check_when_a_hook_returns_a_dict():
    from snapapi.lint import lint_suite

    suite = parse_dsl("SUITE: S\nTEST: T\nHOOK: fixtures.seed()\n  GET: /orders/${orderId}\n")
    assert lint_suite(suite, plugins={"fixtures.seed"}) == []
    issues = lint_suite(suite)
    assert [i["code"] for i in issues] == ["unknown-helper"]
