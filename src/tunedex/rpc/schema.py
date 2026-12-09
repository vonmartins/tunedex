"""The JSON Schemas of the protocol, shipped in the package, and parameter checks.

Each method has ``<method>.params.json`` and ``<method>.result.json``; each notification
has ``notification.<name>.params.json``. Shared types are in ``defs.json``. Parameter
schemas use only the keywords :func:`problems` checks, so the server needs no schema
library; the tests check every message against every schema with a full validator.
"""

import functools
import json
from importlib import resources
from typing import Any, cast

from tunedex.model.unmapped import JSONValue

DEFS = "defs.json"
BASE_URI = "https://schemas.tunedex.invalid/rpc/1/"
"""The base of the schemas' ``$id``. The ``.invalid`` domain never resolves: nothing is fetched."""


def stem(name: str) -> str:
    """The file name stem of a method's or a notification's schemas."""
    return f"notification.{name[2:]}" if name.startswith("$/") else name


@functools.cache
def load(file: str) -> dict[str, Any]:
    """The schema in ``file``; ``FileNotFoundError`` when the package has no such file."""
    text = (resources.files("tunedex.rpc") / "schemas" / file).read_text(encoding="utf-8")
    return cast("dict[str, Any]", json.loads(text))


def files() -> list[str]:
    """Every schema file in the package."""
    folder = resources.files("tunedex.rpc") / "schemas"
    return sorted(entry.name for entry in folder.iterdir() if entry.name.endswith(".json"))


def params_schema(name: str) -> dict[str, Any]:
    return load(f"{stem(name)}.params.json")


def result_schema(name: str) -> dict[str, Any]:
    return load(f"{stem(name)}.result.json")


_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


def problems(value: JSONValue, schema: dict[str, Any], where: str = "params") -> list[str]:
    """What is wrong with ``value`` against ``schema``, each naming where; empty when valid.

    Checks ``type``, ``enum``, ``minimum``, ``maximum``, ``minLength``, ``minItems``,
    ``properties``, ``required``, ``additionalProperties`` and ``items``.
    """
    expected = schema.get("type")
    if expected is not None:
        kinds = [expected] if isinstance(expected, str) else cast("list[str]", expected)
        if not any(_is(value, kind) for kind in kinds):
            return [f"{where}: expected {' or '.join(kinds)}"]
    if "enum" in schema and value not in schema["enum"]:
        options = ", ".join(json.dumps(option) for option in schema["enum"])
        return [f"{where}: expected one of {options}"]
    found: list[str] = []
    if isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            found.append(f"{where}: must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            found.append(f"{where}: must be at most {schema['maximum']}")
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        found.append(f"{where}: must not be empty")
    if isinstance(value, dict):
        properties = cast("dict[str, dict[str, Any]]", schema.get("properties", {}))
        for name in schema.get("required", []):
            if name not in value:
                found.append(f"{where}.{name}: required")
        for name, item in value.items():
            if name in properties:
                found += problems(item, properties[name], f"{where}.{name}")
            elif schema.get("additionalProperties") is False:
                found.append(f"{where}.{name}: unknown parameter")
    if isinstance(value, list) and len(value) < schema.get("minItems", 0):
        found.append(f"{where}: must not be empty")
    if isinstance(value, list) and "items" in schema:
        items = cast("dict[str, Any]", schema["items"])
        for index, item in enumerate(value):
            found += problems(item, items, f"{where}[{index}]")
    return found


def _is(value: JSONValue, kind: str) -> bool:
    if isinstance(value, bool):
        return kind == "boolean"
    if kind == "number" and isinstance(value, float):
        return True
    return isinstance(value, _TYPES[kind])
