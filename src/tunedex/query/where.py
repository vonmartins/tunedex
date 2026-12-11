"""Where expressions: ``FIELD OP VALUE`` filters such as ``bpm>=170`` or ``title~remix``."""

import re

from tunedex.model.playlist import Rule
from tunedex.model.unmapped import JSONValue
from tunedex.rules.conditions import Condition, condition, field_kind, from_rule
from tunedex.rules.errors import RuleError

# Longest operators first, so that ``>=`` is not read as ``>`` followed by ``=value``.
_OPERATORS = {
    "!=": "not_equals",
    "!~": "not_contains",
    ">=": "gte",
    "<=": "lte",
    "=": "equals",
    "~": "contains",
    ">": "gt",
    "<": "lt",
}
_EXPRESSION = re.compile(
    r"\s*(?P<field>[a-z_0-9]+)\s*(?P<op>!=|!~|>=|<=|=|~|>|<)(?P<value>.*)", re.DOTALL
)
_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")


def parse_where(text: str) -> Condition:
    """The condition ``text`` describes; ``RuleError`` naming ``text`` when it is not valid.

    ``FIELD=`` with no value matches an empty field and ``FIELD!=`` a field with a value.
    On tags, ``=`` and ``!=`` mean contains and does not contain.
    """
    return from_rule(where_rule(text))


def where_rule(text: str) -> Rule:
    """The smartlist rule ``text`` describes, checked like ``parse_where``."""
    found = _EXPRESSION.fullmatch(text)
    if found is None:
        raise RuleError(f"{text!r}: expected FIELD OP VALUE, such as genre=Techno or bpm>=170")
    field, symbol, value = found["field"], found["op"], found["value"].strip()
    try:
        kind = field_kind(field)
        op = _OPERATORS[symbol]
        if not value and symbol in ("=", "!="):
            rule = Rule(field=field, operator="empty" if symbol == "=" else "not_empty")
        else:
            if kind == "list" and symbol in ("=", "!="):
                op = "contains" if symbol == "=" else "not_contains"
            rule = Rule(field=field, operator=op, values=(text_value(kind, value),))
        condition(rule.field, rule.operator, rule.values)
    except RuleError as error:
        raise RuleError(f"{text!r}: {error}") from None
    return rule


_SYMBOLS = {op: symbol for symbol, op in _OPERATORS.items()}


def rule_where(rule: Rule) -> str | None:
    """The where expression of ``rule``, or None when no expression reads back as it."""
    op, values = rule.operator, rule.values
    if op in ("empty", "not_empty"):
        return f"{rule.field}{'=' if op == 'empty' else '!='}" if not values else None
    try:
        kind = field_kind(rule.field)
    except RuleError:
        return None
    if kind == "list" and op in ("contains", "not_contains"):
        symbol = "=" if op == "contains" else "!="
    elif kind == "list" and op in ("equals", "not_equals"):
        return None
    else:
        symbol = _SYMBOLS.get(op)
    if symbol is None or len(values) != 1:
        return None
    (value,) = values
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    text = value if isinstance(value, str) else repr(value)
    if not text or text != text.strip():
        return None
    expression = f"{rule.field}{symbol}{text}"
    try:
        return expression if where_rule(expression) == rule else None
    except RuleError:
        return None


def text_value(kind: str, value: str) -> JSONValue:
    """``value`` as typed on a command line, as a value of a field of ``kind``."""
    if kind != "number":
        return value
    if not _NUMBER.fullmatch(value):
        raise RuleError(f"expected a number, got {value!r}")
    number = float(value)
    return int(number) if number.is_integer() and "." not in value else number
