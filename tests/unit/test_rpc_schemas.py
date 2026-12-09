"""The shipped JSON Schemas cover the protocol exactly, and the server can check params."""

from typing import Any

import pytest
from jsonschema import Draft202012Validator

from tunedex.rpc import schema
from tunedex.rpc.server import NOTIFICATIONS, all_method_names

# Keywords ``schema.problems`` checks, plus annotations that check nothing.
CHECKED = {"type", "enum", "minimum", "maximum", "minLength", "properties", "required"}
CHECKED |= {"additionalProperties", "items", "minItems"}
ANNOTATIONS = {"$schema", "$id", "title", "description"}


def expected_files() -> set[str]:
    files = {schema.DEFS}
    for name in all_method_names():
        files |= {f"{schema.stem(name)}.params.json", f"{schema.stem(name)}.result.json"}
    files |= {f"{schema.stem(name)}.params.json" for name in NOTIFICATIONS}
    return files


def missing_and_extra(files: set[str]) -> tuple[set[str], set[str]]:
    expected = expected_files()
    return expected - files, files - expected


def test_every_method_and_notification_has_its_schemas() -> None:
    assert missing_and_extra(set(schema.files())) == (set(), set())


def test_a_removed_schema_file_is_noticed() -> None:
    files = set(schema.files()) - {"library.tracks.result.json"}

    assert missing_and_extra(files) == ({"library.tracks.result.json"}, set())


@pytest.mark.parametrize("name", schema.files())
def test_schema_is_valid_and_identified(name: str) -> None:
    document = schema.load(name)

    Draft202012Validator.check_schema(document)
    assert document["$id"] == schema.BASE_URI + name


def keywords(node: Any, found: set[str]) -> set[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            if key == "properties":
                for item in value.values():
                    keywords(item, found)
            elif key == "items":
                keywords(value, found)
    return found


@pytest.mark.parametrize("name", [*all_method_names(), "$/cancel"])
def test_params_schemas_use_only_what_the_server_checks(name: str) -> None:
    used = keywords(schema.params_schema(name), set())

    assert used <= CHECKED | ANNOTATIONS


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"limit": 10}, []),
        ({"limit": True}, ["params.limit: expected integer"]),
        ({"limit": 1.5}, ["params.limit: expected integer"]),
        ({"sort": {"field": ""}}, ["params.sort.field: must not be empty"]),
        ({"where": ["a", 2]}, ["params.where[1]: expected string"]),
        ({"tracks": []}, ["params.tracks: must not be empty"]),
        (None, ["params: expected object"]),
    ],
)
def test_server_param_checks(value: Any, expected: list[str]) -> None:
    assert schema.problems(value, schema.params_schema("library.tracks")) == expected


def test_server_param_checks_agree_with_a_full_validator() -> None:
    import itertools

    candidates: list[Any] = [None, 0, -1, 1, 5001, "x", "", True, 1.5, [], ["a"], [1], {}]
    params_schema = schema.params_schema("library.tracks")
    validator = Draft202012Validator(params_schema)
    for name, value in itertools.product(
        ["tracks", "where", "under", "missing", "offset", "limit", "unknown"], candidates
    ):
        document = {name: value}
        assert (not schema.problems(document, params_schema)) == validator.is_valid(document), (
            document
        )


def test_shipped_schemas_match_their_generator() -> None:
    import rpc_schemas

    expected = {name: rpc_schemas.text(body) for name, body in rpc_schemas.render().items()}
    shipped = {name: schema.load(name) for name in schema.files()}

    assert set(shipped) == set(expected)
    for name, body in shipped.items():
        assert rpc_schemas.text(body) == expected[name], (
            f"{name} is out of date; regenerate the schemas with:"
            " uv run python scripts/rpc_schemas.py src/tunedex/rpc/schemas"
        )
