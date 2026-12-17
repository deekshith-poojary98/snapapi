import pytest

from snapapi.exceptions import ParseError
from snapapi.parser import TestParser
from tests.helpers import parse_dsl


def test_parses_suite_test_url_options_and_request():
    suite = parse_dsl(
        """
SUITE: Demo
DESC: Suite description
OPTIONS: {"TIMEOUT": 5}
URL: https://api.example.com

TEST: List Users
DESC: fetch users
TAG: users, read
  REQUEST: GET /api/users
  EXPECT: STATUS 200
"""
    )
    assert suite["name"] == "Demo"
    assert suite["description"] == "Suite description"
    assert suite["base_url"] == "https://api.example.com"
    assert suite["options"]["TIMEOUT"] == 5
    test = suite["tests"][0]
    assert test["name"] == "List Users"
    assert test["description"] == "fetch users"
    assert test["tags"] == ["users", "read"]
    assert test["base_url"] == "https://api.example.com"
    assert test["steps"][0]["action"] == "GET"
    assert test["steps"][0]["endpoint"] == "/api/users"
    assert test["steps"][0]["checks"][0]["type"] == "STATUS"
    assert test["steps"][0]["checks"][0]["value"] == "200"


def test_data_attaches_to_current_request_not_as_new_step():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Create
  REQUEST: POST /api/users
  DATA: {"name": "Jane", "email": "jane@example.com"}
  EXPECT: STATUS 201
"""
    )
    steps = suite["tests"][0]["steps"]
    assert len(steps) == 1
    assert steps[0]["action"] == "POST"
    assert steps[0]["data"] == {"name": "Jane", "email": "jane@example.com"}
    assert steps[0]["checks"][0]["type"] == "STATUS"


def test_headers_attach_to_current_request():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Auth
  REQUEST: GET /api/me
  HEADERS: {"Authorization": "Bearer ${TOKEN}"}
  EXPECT: STATUS 200
"""
    )
    step = suite["tests"][0]["steps"][0]
    assert step["headers"]["Authorization"] == "Bearer ${TOKEN}"


def test_suite_level_headers_copy_onto_tests():
    suite = parse_dsl(
        """
SUITE: Demo
HEADERS: {"X-Suite": "1"}
TEST: A
  REQUEST: GET /ping
  EXPECT: STATUS 200
"""
    )
    assert suite["headers"]["X-Suite"] == "1"
    assert suite["tests"][0]["headers"]["X-Suite"] == "1"


def test_save_attaches_to_request():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Create
  REQUEST: POST /api/users
  DATA: {"name": "Jane"}
  EXPECT: STATUS 201
  SAVE: userId FROM $.data.id
"""
    )
    saves = suite["tests"][0]["steps"][0]["saves"]
    assert saves == [{"name": "userId", "source": "json", "path": "$.data.id"}]


def test_expect_json_and_header_and_retry():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Checks
  REQUEST: GET /api/users/2
  EXPECT: JSON $.data.email == "jane@example.com"
  EXPECT: HEADER Content-Type CONTAINS json
  EXPECT: STATUS 200 RETRY 5
  EXPECT: CONTAINS data
"""
    )
    checks = suite["tests"][0]["steps"][0]["checks"]
    assert checks[0]["type"] == "JSON"
    assert checks[0]["path"] == "$.data.email"
    assert checks[0]["operator"] == "=="
    assert checks[0]["value"] == "jane@example.com"
    assert checks[1]["type"] == "HEADER"
    assert checks[1]["name"] == "Content-Type"
    assert checks[1]["operator"] == "CONTAINS"
    assert checks[1]["value"] == "json"
    assert checks[2]["type"] == "STATUS"
    assert checks[2]["retry"] == 5
    assert checks[3]["type"] == "CONTAINS"
    assert checks[3]["value"] == "data"


def test_setup_teardown_and_tag():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Setup User
  REQUEST: POST /users
  EXPECT: STATUS 201
TEST: Cleanup User
  REQUEST: DELETE /users/1
  EXPECT: STATUS 200
TEST: Main
TAG: user
SETUP: Setup User
TEARDOWN: Cleanup User
  REQUEST: GET /users
  EXPECT: STATUS 200
"""
    )
    main = suite["test_map"]["Main"]
    assert main["setup"] == "Setup User"
    assert main["teardown"] == "Cleanup User"
    assert main["tags"] == ["user"]


def test_comments_are_ignored():
    suite = parse_dsl(
        """
// suite comment
SUITE: Demo
// ignored
TEST: A
  REQUEST: GET /ping
  // inline-looking but whole line
  EXPECT: STATUS 200
"""
    )
    assert suite["name"] == "Demo"
    assert len(suite["tests"]) == 1
    assert len(suite["tests"][0]["steps"][0]["checks"]) == 1


def test_slash_alone_is_not_a_comment():
    with pytest.raises(ParseError, match="Invalid line"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  REQUEST: GET /ping
/ old comment style
"""
        )


def test_unknown_keyword_is_parse_error_with_line():
    with pytest.raises(ParseError, match="Unknown keyword 'FOOBAR'") as exc:
        parse_dsl(
            """
SUITE: Demo
FOOBAR: nope
"""
        )
    assert exc.value.lineno == 3


def test_bad_json_is_parse_error():
    with pytest.raises(ParseError, match="Invalid JSON"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  REQUEST: POST /x
  DATA: {not json}
"""
        )


def test_unknown_http_method_is_parse_error():
    with pytest.raises(ParseError, match="Unknown HTTP method 'BLAST'"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  REQUEST: BLAST /x
"""
        )


def test_data_without_request_is_parse_error():
    with pytest.raises(ParseError, match="DATA must follow a REQUEST"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  DATA: {"a": 1}
"""
        )


def test_unknown_setup_name_is_parse_error():
    with pytest.raises(ParseError, match="Unknown SETUP test 'Missing'"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
SETUP: Missing
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
        )


def test_setup_teardown_cycle_is_parse_error():
    with pytest.raises(ParseError, match="SETUP/TEARDOWN cycle detected"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
SETUP: B
  REQUEST: GET /a
  EXPECT: STATUS 200
TEST: B
SETUP: A
  REQUEST: GET /b
  EXPECT: STATUS 200
"""
        )


def test_depends_parses_names():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Create User
  GET: /x
  EXPECT: status == 200
TEST: Get User
DEPENDS: Create User
  GET: /y
  EXPECT: status == 200
TEST: List Users
DEPENDS: Create User, Get User
  GET: /z
  EXPECT: status == 200
"""
    )
    assert suite["test_map"]["Get User"]["depends"] == ["Create User"]
    assert suite["test_map"]["List Users"]["depends"] == ["Create User", "Get User"]


def test_unknown_depends_name_is_parse_error():
    with pytest.raises(ParseError, match="Unknown DEPENDS test 'Missing'"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
DEPENDS: Missing
  GET: /x
  EXPECT: status == 200
"""
        )


def test_depends_on_self_is_parse_error():
    with pytest.raises(ParseError, match="cannot DEPENDS on itself"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
DEPENDS: A
  GET: /x
  EXPECT: status == 200
"""
        )


def test_depends_cycle_is_parse_error():
    with pytest.raises(ParseError, match="DEPENDS cycle detected"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
DEPENDS: B
  GET: /a
  EXPECT: status == 200
TEST: B
DEPENDS: A
  GET: /b
  EXPECT: status == 200
"""
        )


def test_depends_on_setup_helper_is_parse_error():
    with pytest.raises(ParseError, match="HELPER, not a primary TEST"):
        parse_dsl(
            """
SUITE: Demo
TEST: Login
  GET: /login
  EXPECT: status == 200
TEST: Get User
SETUP: Login
DEPENDS: Login
  GET: /me
  EXPECT: status == 200
"""
        )


def test_helper_is_not_a_primary():
    suite = parse_dsl(
        """
SUITE: Demo
HELPER: Authenticate
  POST: /login
  EXPECT: status == 200
SUITE-SETUP: Authenticate
TEST: A
  GET: /x
  EXPECT: status == 200
"""
    )
    assert suite["test_map"]["Authenticate"]["kind"] == "helper"
    assert suite["test_map"]["A"]["kind"] == "test"
    assert suite["setup"] == "Authenticate"


def test_skip_on_helper_is_parse_error():
    with pytest.raises(ParseError, match="SKIP cannot appear on a HELPER"):
        parse_dsl(
            """
SUITE: Demo
HELPER: Auth
SKIP: later
  GET: /login
  EXPECT: status == 200
TEST: A
  GET: /x
  EXPECT: status == 200
"""
        )


def test_depends_on_helper_is_parse_error():
    with pytest.raises(ParseError, match="HELPER, not a primary TEST"):
        parse_dsl(
            """
SUITE: Demo
HELPER: Authenticate
  GET: /login
  EXPECT: status == 200
SUITE-SETUP: Authenticate
TEST: Logout
DEPENDS: Authenticate
  GET: /logout
  EXPECT: status == 200
"""
        )


def test_multiline_data_json():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  REQUEST: POST /users
  DATA: {
    "name": "Jane",
    "email": "jane@example.com"
  }
  EXPECT: STATUS 201
"""
    )
    assert suite["tests"][0]["steps"][0]["data"]["email"] == "jane@example.com"


def test_test_level_url_overrides_suite():
    suite = parse_dsl(
        """
SUITE: Demo
URL: https://suite.example.com
TEST: A
URL: https://test.example.com
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
    )
    assert suite["base_url"] == "https://suite.example.com"
    assert suite["tests"][0]["base_url"] == "https://test.example.com"


def test_stop_on_failure_is_not_a_suite_option():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
    )
    assert "STOP-ON-FAILURE" not in suite["options"]


def test_legacy_options_stop_on_failure_is_ignored():
    suite = parse_dsl(
        """
SUITE: Demo
OPTIONS: {"STOP-ON-FAILURE": true, "TIMEOUT": 5}
TEST: A
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
    )
    assert "STOP-ON-FAILURE" not in suite["options"]
    assert suite["options"]["TIMEOUT"] == 5


def test_stop_on_failure_keyword_is_unknown():
    with pytest.raises(ParseError, match=r"Unknown keyword 'STOP-ON-FAILURE'"):
        parse_dsl(
            """
SUITE: Demo
STOP-ON-FAILURE: false
TEST: A
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
        )


def test_import_merges_tests(tmp_path):
    helper = tmp_path / "helper.snaptest"
    helper.write_text(
        """
SUITE: Helper
URL: https://imported.example.com
TEST: Imported Setup
  REQUEST: POST /setup
  EXPECT: STATUS 200
""",
        encoding="utf-8",
    )
    main = tmp_path / "main.snaptest"
    main.write_text(
        f"""
SUITE: Main
IMPORT: helper.snaptest
TEST: Uses Import
SETUP: Imported Setup
  REQUEST: GET /ok
  EXPECT: STATUS 200
""",
        encoding="utf-8",
    )
    suite = TestParser().parse(main)
    assert "Imported Setup" in suite["test_map"]
    assert suite["test_map"]["Uses Import"]["setup"] == "Imported Setup"


def test_import_cycle(tmp_path):
    a = tmp_path / "a.snaptest"
    b = tmp_path / "b.snaptest"
    a.write_text("SUITE: A\nIMPORT: b.snaptest\n", encoding="utf-8")
    b.write_text("SUITE: B\nIMPORT: a.snaptest\n", encoding="utf-8")
    with pytest.raises(ParseError, match="IMPORT cycle detected"):
        TestParser().parse(a)


def test_unknown_expect_type():
    with pytest.raises(ParseError, match="Unknown EXPECT check 'MAGIC'"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  REQUEST: GET /x
  EXPECT: MAGIC foo
"""
        )


def test_first_class_timeout():
    suite = parse_dsl(
        """
SUITE: Demo
TIMEOUT: 10
TEST: A
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
    )
    assert suite["options"]["TIMEOUT"] == 10


def test_first_class_options_merge_with_options_json():
    suite = parse_dsl(
        """
SUITE: Demo
OPTIONS: {"TIMEOUT": 5}
TIMEOUT: 7
TEST: A
  REQUEST: GET /x
  EXPECT: STATUS 200
"""
    )
    assert suite["options"]["TIMEOUT"] == 7


def test_http_method_aliases_and_body():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Create
  POST: /users
  BODY: {"name": "Jane"}
  EXPECT: STATUS 201
TEST: Fetch
  GET: /users/1
  EXPECT: STATUS 200
"""
    )
    assert suite["tests"][0]["steps"][0]["action"] == "POST"
    assert suite["tests"][0]["steps"][0]["endpoint"] == "/users"
    assert suite["tests"][0]["steps"][0]["data"] == {"name": "Jane"}
    assert suite["tests"][1]["steps"][0]["action"] == "GET"


def test_header_line_suite_test_and_step():
    suite = parse_dsl(
        """
SUITE: Demo
HEADER Content-Type: application/json
TEST: Auth
HEADER X-Test: suite-test
  GET: /me
  HEADER Authorization: Bearer ${TOKEN}
  EXPECT: STATUS 200
"""
    )
    assert suite["headers"]["Content-Type"] == "application/json"
    test = suite["tests"][0]
    assert test["headers"]["Content-Type"] == "application/json"
    assert test["headers"]["X-Test"] == "suite-test"
    assert test["steps"][0]["headers"]["Authorization"] == "Bearer ${TOKEN}"


def test_header_colon_form_and_headers_json_still_work():
    suite = parse_dsl(
        """
SUITE: Demo
HEADERS: {"X-Suite": "1"}
TEST: A
  REQUEST: GET /x
  HEADER: X-Step: 2
  EXPECT: STATUS 200
"""
    )
    assert suite["headers"]["X-Suite"] == "1"
    assert suite["tests"][0]["steps"][0]["headers"]["X-Step"] == "2"


def test_auth_sets_authorization_header():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /secure
  AUTH: bearer ${TOKEN}
  EXPECT: STATUS 200
"""
    )
    assert suite["tests"][0]["steps"][0]["headers"]["Authorization"] == "Bearer ${TOKEN}"


def test_oauth2_rejects_unused_auth_url():
    with pytest.raises(ParseError, match="auth_url is not supported"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  GET: /me
  AUTH: oauth2 grant=authorization_code token_url=http://example.com/token client_id=id code=abc auth_url=http://example.com/auth code_verifier=v pkce=true
  EXPECT: STATUS 200
"""
        )


def test_oauth2_rejects_unknown_parameter():
    with pytest.raises(ParseError, match="unknown parameter"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  GET: /me
  AUTH: oauth2 token_url=http://example.com/token client_id=id audience=api
  EXPECT: STATUS 200
"""
        )


def test_query_and_param_attach_to_request():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /users?existing=1
  QUERY: page=2&limit=10
  PARAM: sort name
  PARAM: filter=active
  EXPECT: STATUS 200
"""
    )
    query = suite["tests"][0]["steps"][0]["query"]
    assert query["page"] == "2"
    assert query["limit"] == "10"
    assert query["sort"] == "name"
    assert query["filter"] == "active"
    assert suite["tests"][0]["steps"][0]["endpoint"] == "/users?existing=1"


def test_unified_expect_forms():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Checks
  GET: /api/users/2
  EXPECT: status == 200
  EXPECT: body contains id
  EXPECT: json $.email == "jane@example.com"
  EXPECT: header Content-Type contains json
  EXPECT: STATUS 201 RETRY 5
"""
    )
    checks = suite["tests"][0]["steps"][0]["checks"]
    assert checks[0]["type"] == "STATUS"
    assert checks[0]["value"] == "200"
    assert checks[0]["operator"] == "=="
    assert checks[1]["type"] == "CONTAINS"
    assert checks[1]["value"] == "id"
    assert checks[2]["type"] == "JSON"
    assert checks[2]["path"] == "$.email"
    assert checks[2]["operator"] == "=="
    assert checks[2]["value"] == "jane@example.com"
    assert checks[3]["type"] == "HEADER"
    assert checks[3]["name"] == "Content-Type"
    assert checks[3]["operator"] == "CONTAINS"
    assert checks[3]["value"] == "json"
    assert checks[4]["type"] == "STATUS"
    assert checks[4]["value"] == "201"
    assert checks[4]["retry"] == 5


def test_expect_and_or_and_grouping():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Checks
  GET: /x
  EXPECT: status == 400 OR status == 401
  EXPECT: json $.success == false AND body contains error
  EXPECT: (status == 400 OR status == 401) AND json $.success == false
  EXPECT: status == 200 OR status == 400 AND json $.ok == true
"""
    )
    checks = suite["tests"][0]["steps"][0]["checks"]
    assert checks[0]["type"] == "OR"
    assert [term["value"] for term in checks[0]["terms"]] == ["400", "401"]
    assert checks[1]["type"] == "AND"
    assert checks[1]["terms"][0]["type"] == "JSON"
    assert checks[1]["terms"][1]["type"] == "CONTAINS"
    assert checks[1]["terms"][1]["value"] == "error"
    grouped = checks[2]
    assert grouped["type"] == "AND"
    assert grouped["terms"][0]["type"] == "OR"
    assert grouped["terms"][1]["type"] == "JSON"
    precedence = checks[3]
    assert precedence["type"] == "OR"
    assert precedence["terms"][0]["type"] == "STATUS"
    assert precedence["terms"][0]["value"] == "200"
    assert precedence["terms"][1]["type"] == "AND"


def test_expect_quoted_and_is_not_combinator():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: body contains "foo AND bar"
"""
    )
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["type"] == "CONTAINS"
    assert check["value"] == "foo AND bar"


@pytest.mark.parametrize(
    "line, operator, value",
    [
        ('json $.detail == "Signed in as Ada"', "==", "Signed in as Ada"),
        ('json $.detail == "not in stock"', "==", "not in stock"),
        ('json $.detail != "starts-with a between b c"', "!=", "starts-with a between b c"),
        ('json $.detail in ["a in b", "c"]', "IN", ["a in b", "c"]),
        ('json $.detail not in ["x in y"]', "NOT IN", ["x in y"]),
        ("json $.detail == 'logged in'", "==", "logged in"),
    ],
)
def test_expect_operator_word_inside_quoted_value(line, operator, value):
    suite = parse_dsl(
        f"""
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: {line}
"""
    )
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["path"] == "$.detail"
    assert check["operator"] == operator
    assert check["value"] == value


def test_expect_jsonpath_filter_parens_are_not_grouping():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: json $.items[?(@.status=="open")].id contains 3
"""
    )
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["type"] == "JSON"
    assert check["path"] == '$.items[?(@.status=="open")].id'


def test_expect_unbalanced_paren_is_error():
    with pytest.raises(ParseError, match="Unbalanced parentheses"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: (status == 400 OR status == 401
"""
        )


def test_expect_status_without_spaces_around_operator():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: status==200
"""
    )
    assert suite["tests"][0]["steps"][0]["checks"][0]["value"] == "200"


def test_tag_space_separated():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
TAG: users write
  GET: /x
  EXPECT: status == 200
"""
    )
    assert suite["tests"][0]["tags"] == ["users", "write"]


def test_parse_error_includes_filename_and_line(tmp_path):
    path = tmp_path / "broken.snaptest"
    path.write_text("SUITE: Demo\nFOOBAR: nope\n", encoding="utf-8")
    with pytest.raises(ParseError, match="Unknown keyword 'FOOBAR'") as exc:
        TestParser().parse(path)
    assert exc.value.lineno == 2
    assert exc.value.filename == str(path.resolve())
    assert f"{path.resolve()}:2:" in str(exc.value)


def test_body_without_request_is_parse_error():
    with pytest.raises(ParseError, match="BODY must follow a REQUEST"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  BODY: {"a": 1}
"""
        )


def test_query_without_request_is_parse_error():
    with pytest.raises(ParseError, match="QUERY must follow a REQUEST"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  QUERY: page=2
"""
        )


def test_timeout_inside_test_is_parse_error():
    with pytest.raises(ParseError, match="TIMEOUT must appear at suite level"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
TIMEOUT: 5
  GET: /x
  EXPECT: STATUS 200
"""
        )


def test_recommended_suite_parses():
    from pathlib import Path

    suite = TestParser().parse(Path(__file__).parent / "recommended.snaptest")
    assert suite["name"] == "Recommended syntax"
    assert suite["options"]["TIMEOUT"] == 5
    assert "STOP-ON-FAILURE" not in suite["options"]
    assert suite["headers"]["Content-Type"] == "application/json"
    create = suite["test_map"]["Create User"]
    assert create["tags"] == ["users", "write"]
    assert create["steps"][0]["action"] == "POST"
    assert create["steps"][0]["data"]["email"] == "jane@example.com"
    assert create["steps"][0]["headers"]["Authorization"] == "Bearer ${TOKEN}"
    assert create["steps"][0]["checks"][0]["type"] == "STATUS"
    assert create["steps"][0]["checks"][0]["value"] == "201"
    listing = suite["test_map"]["List Users"]
    assert listing["steps"][0]["query"]["page"] == "2"
    assert listing["steps"][0]["query"]["sort"] == "name"


def test_suite_setup_hyphenated():
    suite = parse_dsl(
        """
SUITE: Demo
SUITE-SETUP: Auth
SUITE-TEARDOWN: Auth
TEST: Auth
  GET: /login
  EXPECT: status == 200
TEST: A
  GET: /x
  EXPECT: status == 200
"""
    )
    assert suite["setup"] == "Auth"
    assert suite["teardown"] == "Auth"


def test_suite_setup_space_separated_is_error():
    with pytest.raises(ParseError, match="Keywords cannot contain spaces; use SUITE-SETUP"):
        parse_dsl(
            """
SUITE: Demo
SUITE SETUP: Auth
TEST: Auth
  GET: /login
  EXPECT: status == 200
"""
        )


def test_spaced_keyword_typo_suggests_closest_known():
    with pytest.raises(ParseError, match=r"did you mean FOLLOW-REDIRECTS\?"):
        parse_dsl(
            """
SUITE: Demo
FOLLO REDIRECTS: true
TEST: A
  GET: /x
  EXPECT: status == 200
"""
        )


def test_unknown_hyphenated_keyword_suggests_closest_known():
    with pytest.raises(ParseError, match=r"Did you mean FOLLOW-REDIRECTS\?"):
        parse_dsl(
            """
SUITE: Demo
FOLLO-REDIRECTS: true
TEST: A
  GET: /x
  EXPECT: status == 200
"""
        )


def test_expect_new_json_operators_and_because():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Checks
  GET: /x
  EXPECT: json $.items empty
  EXPECT: json $.items not empty
  EXPECT: json $.password absent
  EXPECT: json $.id exists
  EXPECT: json $.secret not exists
  EXPECT: json $.status not in ["error"]
  EXPECT: json $.events contains-sequence ["a","b"]
  EXPECT: json $.roles subset-of ["a","b","c"]
  EXPECT: json $ contains-keys ["id"]
  EXPECT: json $ not contains-keys ["password"]
  EXPECT: json $.ids sorted
  EXPECT: json $.ids sorted desc
  EXPECT: json $.n zero
  EXPECT: json $.n positive
  EXPECT: json $.n negative
  EXPECT: json $.name equals-ignoring-case "Ada"
  EXPECT: json $.name contains-ignoring-case "da"
  EXPECT: json $.id type string
  EXPECT: json $.status in ["open","pending"]
  EXPECT: json $.email starts-with "ada@"
  EXPECT: json $.email ends-with "@example.com"
  EXPECT: json $.tags contains-only ["a","b"]
  EXPECT: json $.tags contains-any ["admin"]
  EXPECT: json $.ids unique
  EXPECT: json $.count between 1 10
  EXPECT: json $.score close-to 0.33 delta 0.01
  EXPECT: json $.score close-to 0.33 ± 0.01
  EXPECT: json $.email not matches @tempmail
  EXPECT: json $.ok == true BECAUSE "login should succeed"
  EXPECT: json $.ok == true BECAUSE "retry me" RETRY 3
  EXPECT: body empty
  EXPECT: body starts-with hello
  EXPECT: body not matches stack
  EXPECT: header X-Trace empty
  EXPECT: header Content-Type starts-with application
  EXPECT: header X-Status in ["open","pending"]
"""
    )
    checks = suite["tests"][0]["steps"][0]["checks"]
    assert checks[0]["operator"] == "EMPTY"
    assert checks[1]["operator"] == "NOT EMPTY"
    assert checks[2]["operator"] == "ABSENT"
    assert checks[2]["path"] == "$.password"
    assert checks[3]["operator"] == "EXISTS"
    assert checks[3]["path"] == "$.id"
    assert checks[4]["operator"] == "ABSENT"
    assert checks[4]["path"] == "$.secret"
    assert checks[5]["operator"] == "NOT IN"
    assert checks[6]["operator"] == "CONTAINS-SEQUENCE"
    assert checks[7]["operator"] == "SUBSET-OF"
    assert checks[8]["operator"] == "CONTAINS-KEYS"
    assert checks[9]["operator"] == "NOT CONTAINS-KEYS"
    assert checks[10]["operator"] == "SORTED"
    assert checks[11]["operator"] == "SORTED DESC"
    assert checks[12]["operator"] == "ZERO"
    assert checks[13]["operator"] == "POSITIVE"
    assert checks[14]["operator"] == "NEGATIVE"
    assert checks[15]["operator"] == "EQUALS-IGNORING-CASE"
    assert checks[16]["operator"] == "CONTAINS-IGNORING-CASE"
    assert checks[17]["operator"] == "TYPE"
    assert checks[17]["value"] == "string"
    assert checks[18]["operator"] == "IN"
    assert checks[18]["value"] == ["open", "pending"]
    assert checks[19]["operator"] == "STARTS-WITH"
    assert checks[19]["value"] == "ada@"
    assert checks[20]["operator"] == "ENDS-WITH"
    assert checks[21]["operator"] == "CONTAINS-ONLY"
    assert checks[22]["operator"] == "CONTAINS-ANY"
    assert checks[23]["operator"] == "UNIQUE"
    assert checks[24]["operator"] == "BETWEEN"
    assert checks[24]["value"] == [1, 10]
    assert checks[25]["operator"] == "CLOSE-TO"
    assert checks[25]["value"] == 0.33
    assert checks[25]["delta"] == 0.01
    assert checks[26]["operator"] == "CLOSE-TO"
    assert checks[26]["delta"] == 0.01
    assert checks[27]["operator"] == "NOT MATCHES"
    assert checks[28]["because"] == "login should succeed"
    assert checks[29]["because"] == "retry me"
    assert checks[29]["retry"] == 3
    assert checks[30]["operator"] == "EMPTY"
    assert checks[31]["operator"] == "STARTS-WITH"
    assert checks[32]["operator"] == "NOT MATCHES"
    assert checks[33]["operator"] == "EMPTY"
    assert checks[34]["operator"] == "STARTS-WITH"
    assert checks[35]["operator"] == "IN"
    assert checks[35]["value"] == ["open", "pending"]


def test_because_quoted_value_is_not_suffix():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: body contains "failed BECAUSE timeout"
"""
    )
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["type"] == "CONTAINS"
    assert check["value"] == "failed BECAUSE timeout"
    assert "because" not in check


def test_because_on_and_or_term():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: json $.ok == true BECAUSE "login" AND json $.id type number
"""
    )
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["type"] == "AND"
    assert check["terms"][0]["because"] == "login"
    assert check["terms"][1]["operator"] == "TYPE"


def test_json_type_unknown_is_parse_error():
    with pytest.raises(ParseError, match="type must be string"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: json $.id type banana
"""
        )


def test_sample_suite_parses():
    from pathlib import Path

    suite = TestParser().parse(Path(__file__).parent / "test_suite.snaptest")
    assert suite["name"] == "Reqres sample APIs"
    assert suite["base_url"] == "https://reqres.in"
    create = suite["test_map"]["Create User"]
    assert create["steps"][0]["data"]["name"] == "Jane"
    assert create["steps"][0]["saves"][0]["name"] == "userId"
    assert suite["test_map"]["Update User"]["setup"] == "Create User"
    assert suite["test_map"]["Update User"]["teardown"] == "Cleanup User"



def test_body_bare_variable_parses_and_other_json_stays_strict():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: A
  POST: /x
  BODY: {"retention_days": ${days}, "text": "${days}"}
"""
    )
    data = suite["tests"][0]["steps"][0]["data"]
    assert data["text"] == "${days}"
    assert data["retention_days"] == {"__snapapi_bare_var__": "${days}"}
    with pytest.raises(ParseError, match="Invalid JSON"):
        parse_dsl(
            """
SUITE: Demo
TEST: A
  POST: /x
  BODY: {"retention_days": ${days},}
"""
        )


@pytest.mark.parametrize("word", ["same-items", "equals-unordered", "SAME-ITEMS"])
def test_expect_same_items_parses(word):
    suite = parse_dsl(
        f"""
SUITE: Demo
TEST: A
  GET: /x
  EXPECT: json $.modules[*].id {word} ["overview", "history in use"]
"""
    )
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["path"] == "$.modules[*].id"
    assert check["operator"] == "SAME-ITEMS"
    assert check["value"] == ["overview", "history in use"]


def test_examples_inline_json_keeps_types():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Bad name
EXAMPLES: [
  {"case": "one letter", "payload": {"display_name": "J"}},
  {"case": "not text",   "payload": {"display_name": 42}}
]
  POST: /x
  BODY: ${payload}
"""
    )
    test = suite["tests"][0]
    assert test["examples"] == [
        {"case": "one letter", "payload": {"display_name": "J"}},
        {"case": "not text", "payload": {"display_name": 42}},
    ]
    assert test["steps"][0]["data"] == "${payload}"


def test_examples_json_array_on_next_line():
    suite = parse_dsl(
        """
SUITE: Demo
TEST: Codes
EXAMPLES:
[{"code": 200}, {"code": 404}]
  GET: /x
"""
    )
    assert suite["tests"][0]["examples"] == [{"code": 200}, {"code": 404}]
    assert len(suite["tests"][0]["steps"]) == 1


def test_examples_json_file(tmp_path):
    (tmp_path / "rows.json").write_text('[{"case": "a", "n": 1}, {"case": "b", "n": 2}]', encoding="utf-8")
    suite_path = tmp_path / "s.sapi"
    suite_path.write_text("SUITE: Demo\nTEST: T\nEXAMPLES: rows.json\n  GET: /x/${n}\n", encoding="utf-8")
    suite = TestParser().parse(str(suite_path))
    assert suite["tests"][0]["examples"] == [{"case": "a", "n": 1}, {"case": "b", "n": 2}]


@pytest.mark.parametrize(
    "rows, message",
    [
        ("[]", "non-empty array of objects"),
        ('{"case": "a"}', "wrap the rows in"),
        ('[{"case": "a"}, 3]', "row 2 must be a non-empty object"),
        ('[{"bad key": 1}]', "not a valid variable name"),
        ('[{"case": "a"},]', "Invalid JSON"),
    ],
)
def test_examples_json_errors(rows, message):
    with pytest.raises(ParseError, match=message):
        parse_dsl(f"SUITE: Demo\nTEST: T\nEXAMPLES: {rows}\n  GET: /x\n")


def test_cookie_keywords_attach_like_headers():
    suite = parse_dsl(
        """
SUITE: Demo
COOKIE: theme=dark
TEST: A
COOKIE: a="1 2" PATH /auth DOMAIN api.example.com
  GET: /x
  CLEAR-COOKIES: a, b
  CLEAR-COOKIES:
"""
    )
    test = suite["tests"][0]
    assert test["cookie_ops"] == [
        {"kind": "set", "name": "theme", "value": "dark", "path": None, "domain": None},
        {"kind": "set", "name": "a", "value": "1 2", "path": "/auth", "domain": "api.example.com"},
    ]
    assert test["steps"][0]["cookie_ops"] == [{"kind": "clear", "names": ["a", "b"]}, {"kind": "clear", "names": []}]


@pytest.mark.parametrize(
    "line, expected",
    [
        ("cookie sid exists", {"name": "sid", "operator": "EXISTS"}),
        ("cookie sid not exists", {"name": "sid", "operator": "ABSENT"}),
        ("cookie sid HttpOnly", {"name": "sid", "attribute": "httponly", "operator": "SET"}),
        ("cookie sid not secure", {"name": "sid", "attribute": "secure", "operator": "NOT SET"}),
        ("cookie sid samesite lax", {"name": "sid", "attribute": "samesite", "operator": "==", "value": "lax"}),
        ("cookie sid samesite != none", {"name": "sid", "attribute": "samesite", "operator": "!=", "value": "none"}),
        ("cookie sid path == /auth", {"name": "sid", "attribute": "path", "operator": "==", "value": "/auth"}),
        ("cookie sid max-age != 0", {"name": "sid", "attribute": "max-age", "operator": "!=", "value": "0"}),
        ('cookie sid == "a b"', {"name": "sid", "attribute": "value", "operator": "==", "value": "a b"}),
        ("cookie sid matches ^s-", {"name": "sid", "attribute": "value", "operator": "MATCHES", "value": "^s-"}),
    ],
)
def test_expect_cookie_forms(line, expected):
    suite = parse_dsl(f"SUITE: Demo\nTEST: A\n  GET: /x\n  EXPECT: {line}\n")
    check = suite["tests"][0]["steps"][0]["checks"][0]
    assert check["type"] == "COOKIE"
    assert {key: check[key] for key in expected} == expected


@pytest.mark.parametrize(
    "text, message",
    [
        ("  COOKIE: novalue", "COOKIE must look like"),
        ("  CLEAR-COOKIES", "CLEAR-COOKIES needs a colon"),
        ("  EXPECT: cookie sid", "EXPECT cookie must look like"),
        ("  EXPECT: cookie sid flavour == x", "EXPECT cookie must look like"),
    ],
)
def test_cookie_parse_errors(text, message):
    with pytest.raises(ParseError, match=message):
        parse_dsl(f"SUITE: Demo\nTEST: A\n  GET: /x\n{text}\n")


def test_fmt_keeps_suite_cookie_at_top_level_and_indents_test_cookies():
    from snapapi.fmt import format_text

    text = "SUITE: C\nCOOKIE: theme=dark\nTEST: T\nCOOKIE: a=1\nGET: /x\nCLEAR-COOKIES:\nEXPECT: cookie sid httponly\n"
    assert format_text(text) == (
        "SUITE: C\nCOOKIE: theme=dark\nTEST: T\n  COOKIE: a=1\n  GET: /x\n  CLEAR-COOKIES:\n  EXPECT: cookie sid httponly\n"
    )
