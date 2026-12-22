"""The restricted expression language of a rule's ``when`` field (REQ-DE-100..102).

The text is read by the parser below into a small tree and walked by ``evaluate``;
it is never given to the host language to run (engine spec §3.6, §2). Kinds are worked
out when the expression is compiled, so a bad formula is found when the rule is
built and not on the day a deadline depends on it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

MAX_LENGTH = 500
MAX_DEPTH = 10

STR, INT, DATE, BOOL = "string", "number", "date", "boolean"


class ExpressionError(ValueError):
    """The text is not an expression of the language, or its kinds disagree."""


class Unstated(ValueError):
    """The expression names a fact that the facts do not state."""


_TOKEN = re.compile(
    r"""\s*(?:
        (?P<str>'[^']*'|"[^"]*")
      | (?P<int>\d+)
      | (?P<name>[a-z][a-z0-9_]*)
      | (?P<op>==|!=|<=|>=|<|>|\+|-|\(|\)|\[|\]|,|\.)
    )""",
    re.VERBOSE,
)
_KEYWORDS = {"and", "or", "not", "in", "true", "false"}
_NAMESPACES = {"attributes": STR, "dates": DATE, "done": BOOL}


@dataclass(frozen=True)
class _Tok:
    kind: str  # str, int, name, op, end
    text: str
    pos: int


def _tokens(source: str) -> list[_Tok]:
    out: list[_Tok] = []
    pos = 0
    while True:
        if not source[pos:].strip():
            out.append(_Tok("end", "", len(source)))
            return out
        m = _TOKEN.match(source, pos)
        if m is None:
            bad = pos + len(source[pos:]) - len(source[pos:].lstrip())
            raise ExpressionError(f"unexpected character {source[bad]!r} at position {bad}")
        kind = m.lastgroup or ""
        start = m.start(kind)
        out.append(_Tok(kind, m.group(kind), start))
        pos = m.end()


# A node is a tuple whose first item names it; the second item of every node is its kind.
Node = tuple[Any, ...]


class _Parser:
    def __init__(self, source: str):
        self.toks = _tokens(source)
        self.i = 0
        self.depth = 0

    @property
    def tok(self) -> _Tok:
        return self.toks[self.i]

    def fail(self, message: str, tok: _Tok | None = None) -> ExpressionError:
        t = tok or self.tok
        return ExpressionError(f"{message} at position {t.pos}")

    def take(self) -> _Tok:
        t = self.tok
        self.i += 1
        return t

    def is_word(self, word: str) -> bool:
        return self.tok.kind == "name" and self.tok.text == word

    def is_op(self, op: str) -> bool:
        return self.tok.kind == "op" and self.tok.text == op

    def expect_op(self, op: str) -> None:
        if not self.is_op(op):
            raise self.fail(f"expected {op!r}")
        self.i += 1

    def enter(self) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise self.fail(f"nesting deeper than {MAX_DEPTH} levels")

    def leave(self) -> None:
        self.depth -= 1

    def require(self, node: Node, kind: str, tok: _Tok) -> Node:
        if node[1] != kind:
            raise self.fail(f"expected a {kind}, found a {node[1]}", tok)
        return node

    def parse(self) -> Node:
        start = self.tok
        node = self.parse_or()
        if self.tok.kind != "end":
            raise self.fail(f"unexpected {self.tok.text!r}")
        return self.require(node, BOOL, start)

    def parse_or(self) -> Node:
        start = self.tok
        node = self.require(self.parse_and(), BOOL, start)
        while self.is_word("or"):
            self.take()
            start = self.tok
            right = self.require(self.parse_and(), BOOL, start)
            node = ("or", BOOL, node, right)
        return node

    def parse_and(self) -> Node:
        start = self.tok
        node = self.require(self.parse_not(), BOOL, start)
        while self.is_word("and"):
            self.take()
            start = self.tok
            right = self.require(self.parse_not(), BOOL, start)
            node = ("and", BOOL, node, right)
        return node

    def parse_not(self) -> Node:
        if self.is_word("not"):
            self.take()
            self.enter()
            start = self.tok
            inner = self.require(self.parse_not(), BOOL, start)
            self.leave()
            return ("not", BOOL, inner)
        return self.parse_comparison()

    def parse_comparison(self) -> Node:
        left = self.parse_sum()
        if self.tok.kind == "op" and self.tok.text in ("==", "!=", "<", "<=", ">", ">="):
            op = self.take()
            right = self.parse_sum()
            if left[1] != right[1]:
                raise self.fail(f"cannot compare a {left[1]} with a {right[1]}", op)
            if op.text not in ("==", "!=") and left[1] not in (DATE, INT):
                raise self.fail(f"{op.text!r} compares dates or numbers, not a {left[1]}", op)
            return ("cmp", BOOL, op.text, left, right)
        if self.is_word("in"):
            op = self.take()
            if left[1] not in (STR, INT):
                raise self.fail(f"'in' takes a string or a number, not a {left[1]}", op)
            self.expect_op("[")
            items: list[Any] = []
            while True:
                lit = self.tok
                node = self.parse_atom()
                if node[0] != "lit" or node[1] != left[1]:
                    raise self.fail(f"a list holds {left[1]} literals only", lit)
                items.append(node[2])
                if self.is_op(","):
                    self.take()
                    continue
                break
            self.expect_op("]")
            return ("in", BOOL, left, tuple(items))
        return left

    def parse_sum(self) -> Node:
        node = self.parse_atom()
        while self.tok.kind == "op" and self.tok.text in ("+", "-"):
            op = self.take()
            right = self.parse_atom()
            kinds = (node[1], right[1])
            if kinds == (INT, INT):
                kind = INT
            elif kinds == (DATE, INT):
                kind = DATE
            elif kinds == (DATE, DATE) and op.text == "-":
                kind = INT
            else:
                raise self.fail(f"cannot apply {op.text!r} to a {kinds[0]} and a {kinds[1]}", op)
            node = ("sum", kind, op.text, node, right)
        return node

    def parse_atom(self) -> Node:
        t = self.take()
        if t.kind == "str":
            return ("lit", STR, t.text[1:-1])
        if t.kind == "int":
            return ("lit", INT, int(t.text))
        if t.kind == "op" and t.text == "(":
            self.enter()
            node = self.parse_or()
            self.expect_op(")")
            self.leave()
            return node
        if t.kind == "name":
            if t.text in ("true", "false"):
                return ("lit", BOOL, t.text == "true")
            if t.text == "anchor":
                return ("anchor", DATE)
            if t.text in _NAMESPACES:
                self.expect_op(".")
                name = self.take()
                if name.kind != "name" or name.text in _KEYWORDS:
                    raise self.fail(f"expected a name after '{t.text}.'", name)
                return ("ref", _NAMESPACES[t.text], t.text, name.text)
            raise self.fail(f"unknown name {t.text!r}", t)
        raise self.fail(f"unexpected {t.text!r}" if t.kind != "end" else "unexpected end", t)


@dataclass(frozen=True)
class Compiled:
    source: str
    root: Node


def compile_expression(source: str) -> Compiled:
    """Read and kind-check an expression, or raise ``ExpressionError``."""
    # The type is checked before the cache, which would fail on a list or a mapping.
    if not isinstance(source, str) or not source.strip():
        raise ExpressionError("an expression is non-empty text")
    if len(source) > MAX_LENGTH:
        raise ExpressionError(f"an expression is at most {MAX_LENGTH} characters")
    return _parsed(source)


@lru_cache(maxsize=4096)
def _parsed(source: str) -> Compiled:
    return Compiled(source, _Parser(source).parse())


def evaluate(
    compiled: Compiled,
    anchor: date,
    attributes: Mapping[str, str],
    acts_done: frozenset[str],
    dates: Mapping[str, date],
) -> bool:
    """Judge the expression on the facts; a fact it names but they omit raises ``Unstated``.

    Every operand is evaluated, never skipped, so a missing fact cannot be hidden by
    another operand and the order of a formula does not change its answer.
    """

    def walk(node: Node) -> Any:
        tag = node[0]
        if tag == "lit":
            return node[2]
        if tag == "anchor":
            return anchor
        if tag == "ref":
            _, _, space, name = node
            if space == "done":
                return name in acts_done
            source = attributes if space == "attributes" else dates
            if name not in source:
                raise Unstated(f"{space}.{name} is not stated")
            return source[name]
        if tag == "not":
            return not walk(node[2])
        if tag in ("and", "or"):
            left, right = walk(node[2]), walk(node[3])
            return (left and right) if tag == "and" else (left or right)
        if tag == "sum":
            _, kind, op, a, b = node
            left, right = walk(a), walk(b)
            if isinstance(left, date) and isinstance(right, date):
                return (left - right).days
            if isinstance(left, date):
                return left + timedelta(days=right if op == "+" else -right)
            return left + right if op == "+" else left - right
        if tag == "in":
            return walk(node[2]) in node[3]
        _, _, op, a, b = node
        left, right = walk(a), walk(b)
        return {
            "==": left == right,
            "!=": left != right,
            "<": left < right,
            "<=": left <= right,
            ">": left > right,
            ">=": left >= right,
        }[op]

    try:
        return bool(walk(compiled.root))
    except OverflowError:
        raise ExpressionError("date arithmetic leaves the range of dates") from None
