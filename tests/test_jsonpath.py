from snapapi.jsonpath import extract
from snapapi.exceptions import JsonPathError
import pytest


def test_dot_path():
    data = {"data": {"email": "jane@example.com", "id": 2}}
    assert extract(data, "$.data.email") == "jane@example.com"
    assert extract(data, "$.data.id") == 2


def test_numeric_index_dot_and_bracket():
    data = {"items": [{"id": 10}, {"id": 20}]}
    assert extract(data, "$.items.0.id") == 10
    assert extract(data, "$.items[1].id") == 20


def test_root():
    assert extract({"a": 1}, "$") == {"a": 1}


def test_missing_path():
    with pytest.raises(JsonPathError, match="not found"):
        extract({"a": 1}, "$.b.c")


def test_requires_dollar():
    with pytest.raises(JsonPathError, match="must start with"):
        extract({"a": 1}, "a.b")


def test_wildcard_map():
    data = {"items": [{"id": 10}, {"id": 20}]}
    assert extract(data, "$.items[*].id") == [10, 20]


def test_filter_equality():
    data = {"items": [{"id": 1, "status": "open"}, {"id": 2, "status": "closed"}]}
    assert extract(data, '$.items[?(@.status=="open")]') == [{"id": 1, "status": "open"}]
    assert extract(data, "$.items[?(@.id==1)]") == [{"id": 1, "status": "open"}]
    assert extract(data, '$.items[?(@.status=="open")].id') == [1]


def test_filter_root_array():
    data = [{"x": 1}, {"x": 2}]
    assert extract(data, "$[?(@.x==1)]") == [{"x": 1}]


def test_count_matches_scalar_and_null():
    from snapapi.jsonpath import count_matches

    assert count_matches({"id": 1}, "$.id") == 1
    assert count_matches({"id": 1}, "$.missing") == 0
    assert count_matches({"password": None}, "$.password") == 1
    assert count_matches({"a": 1}, "$") == 1


def test_count_matches_wildcard_presence():
    from snapapi.jsonpath import count_matches

    assert count_matches({"items": []}, "$.items[*].password") == 0
    assert count_matches({"items": [{"id": 1}]}, "$.items[*].password") == 0
    assert count_matches({"items": [{"id": 1, "password": "x"}]}, "$.items[*].password") == 1
    assert count_matches(
        {"items": [{"id": 1}, {"id": 2, "password": "x"}]},
        "$.items[*].password",
    ) == 1
    assert count_matches({"items": [{"password": None}]}, "$.items[*].password") == 1
    assert count_matches({"items": [{"id": 1}, {"id": 2}]}, "$.items[*]") == 2


OPENAPI_LIKE = {
    "paths": {
        "/a": {"get": {"ok": 1}},
        "/b": {"post": {"ok": 2}, "put": {"ok": 3}},
    },
    "list": [{"ok": 1}, {"ok": 1}],
    "codes": {"422": "unprocessable", "*": "star"},
}


def test_wildcard_over_object_values_in_key_order():
    assert extract(OPENAPI_LIKE, "$.paths.*") == [
        {"get": {"ok": 1}},
        {"post": {"ok": 2}, "put": {"ok": 3}},
    ]
    assert extract(OPENAPI_LIKE, "$.paths[*]") == extract(OPENAPI_LIKE, "$.paths.*")
    assert extract(OPENAPI_LIKE, "$.codes.*") == ["unprocessable", "star"]


def test_several_wildcards_give_one_flat_list():
    assert extract(OPENAPI_LIKE, "$.paths.*.*.ok") == [1, 2, 3]
    assert extract(OPENAPI_LIKE, "$.paths[*][*].ok") == [1, 2, 3]
    data = {"orders": [{"items": [1, 2]}, {"items": [3]}]}
    assert extract(data, "$.orders[*].items[*]") == [1, 2, 3]
    # One wildcard keeps each match whole.
    assert extract(data, "$.orders[*].items") == [[1, 2], [3]]
    filtered = {"rows": [{"t": "a", "v": [1]}, {"t": "b", "v": [2]}, {"t": "a", "v": [3, 4]}]}
    assert extract(filtered, '$.rows[?(@.t=="a")].v[*]') == [1, 3, 4]


def test_quoted_star_is_a_literal_key():
    assert extract(OPENAPI_LIKE, "$.codes['*']") == "star"
    assert extract(OPENAPI_LIKE, '$.codes["422"]') == "unprocessable"
    assert extract(OPENAPI_LIKE, "$.paths['/a'].get.ok") == 1


def test_wildcard_counts_and_strictness_on_objects():
    from snapapi.exceptions import JsonPathError
    from snapapi.jsonpath import count_matches

    assert count_matches(OPENAPI_LIKE, "$.paths.*") == 2
    assert count_matches(OPENAPI_LIKE, "$.paths.*.*.ok") == 3
    missing = {"paths": {"/a": {"get": {"ok": 1}}, "/b": {"post": {}}}}
    # Under a wildcard, a branch without the key is no match (#31).
    assert count_matches(missing, "$.paths.*.*.ok") == 1
    assert extract(missing, "$.paths.*.*.ok") == [1]
    # A wildcard on a scalar, or a missing key with no wildcard, still raises.
    assert count_matches({"a": 5}, "$.a.*") == 0
    with pytest.raises(JsonPathError):
        extract({"a": 5}, "$.a.*")
    with pytest.raises(JsonPathError):
        extract(missing, "$.paths['/b'].post.ok")


def test_wildcard_skips_branches_without_the_key_rfc9535():
    data = {
        "items": [{"id": 1}, {"name": "no id"}, {"id": 3}, 7, None],
        "rows": [{"t": "a", "v": {"x": 1}}, {"t": "a"}, {"t": "b", "v": {"x": 2}}],
        "nested": [{"tags": ["a", "b"]}, {"tags": "not a list"}, {}],
    }
    assert extract(data, "$.items[*].id") == [1, 3]
    assert extract(data, '$.rows[?(@.t=="a")].v.x') == [1]
    assert extract(data, "$.nested[*].tags[*]") == ["a", "b"]
    assert extract(data, "$.items[*].missing") == []
    assert extract(data, "$.items[*].id.deeper") == []
