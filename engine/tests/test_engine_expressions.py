"""The `when` expression and its place in a rule and a pack. Verifies engine spec §3.6;
Kalends REQ-DE-100..103.

The rules here are synthetic: no jurisdiction figure is encoded (AGENTS.md).
"""

from datetime import date

import pytest

from kalends_engine.expressions import (
    MAX_DEPTH,
    MAX_LENGTH,
    ExpressionError,
    Unstated,
    compile_expression,
    evaluate,
)
from kalends_engine.fixtures import run_fixtures
from kalends_engine.pack import PackError, checksum_of, parse_pack
from kalends_engine.rules import Facts, MissingFact, RuleError, Skipped
from tests.test_engine_pack import RULE, pack
from tests.test_engine_rules import CAL, make

ANCHOR = date(2025, 1, 2)


def holds(source, attributes=None, done=(), dates=None):
    return evaluate(
        compile_expression(source), ANCHOR, attributes or {}, frozenset(done), dates or {}
    )


@pytest.mark.parametrize(
    "source",
    [
        "attributes.size ==",
        "attributes.size = 'a'",
        "attributes.size == 'a",
        "(true",
        "true)",
        "true true",
        "in ['a']",
        "attributes.size in []",
        "attributes.size in ['a',]",
        "attributes.size in [attributes.other]",
        "dates.a == 'x'",
        "dates.a + 'x' > anchor",
        "dates.a + dates.b > 1",
        "anchor - 1",
        "attributes.size < 'b'",
        "1 and true",
        "not 1",
        "dates.a in ['x']",
        "attributes.",
        "attributes.and == 'a'",
        "unknown.thing == 1",
        "anchor",
        "'text'",
        "",
        "   ",
    ],
)
def test_req_de_100_a_malformed_or_mistyped_expression_is_refused(source):
    with pytest.raises(ExpressionError):
        compile_expression(source)
    with pytest.raises(RuleError, match="when"):
        make(when=source)


def test_req_de_100_the_error_gives_the_position():
    with pytest.raises(ExpressionError, match="position 16"):
        compile_expression("attributes.size ? 'a'")
    with pytest.raises(ExpressionError, match="position 8"):
        compile_expression("dates.a == 'x'")


def test_req_de_100_size_and_depth_are_limited():
    compile_expression("true" + " and true" * 50)
    with pytest.raises(ExpressionError, match=str(MAX_LENGTH)):
        compile_expression("true" + " and true" * 200)
    ok = "(" * MAX_DEPTH + "true" + ")" * MAX_DEPTH
    compile_expression(ok)
    with pytest.raises(ExpressionError, match="nesting"):
        compile_expression("(" + ok + ")")
    with pytest.raises(ExpressionError, match="nesting"):
        compile_expression("not " * (MAX_DEPTH + 1) + "true")


def test_req_de_100_a_pack_entry_error_names_the_rule():
    doc = pack()
    doc["rules"] = [{**RULE, "when": "dates.a == 'x'"}]
    with pytest.raises(PackError, match=r"rules\[0\] \(T-1\).*when.*position 8"):
        parse_pack(doc)


@pytest.mark.parametrize(
    ("source", "attributes", "done", "dates", "expected"),
    [
        ("true", {}, (), {}, True),
        ("false", {}, (), {}, False),
        ("attributes.size == 'small'", {"size": "small"}, (), {}, True),
        ('attributes.size != "small"', {"size": "small"}, (), {}, False),
        ("attributes.size in ['small', 'micro']", {"size": "micro"}, (), {}, True),
        ("attributes.size in ['small', 'micro']", {"size": "large"}, (), {}, False),
        ("done.filed", {}, ("filed",), {}, True),
        ("done.filed", {}, (), {}, False),
        ("dates.p < anchor", {}, (), {"p": date(2025, 1, 1)}, True),
        ("dates.p <= anchor", {}, (), {"p": date(2025, 1, 2)}, True),
        ("dates.p > anchor", {}, (), {"p": date(2025, 1, 2)}, False),
        ("dates.p + 30 >= anchor + 30", {}, (), {"p": date(2025, 1, 2)}, True),
        ("anchor - 1 == dates.p", {}, (), {"p": date(2025, 1, 1)}, True),
        ("anchor - dates.p == 10", {}, (), {"p": date(2024, 12, 23)}, True),
        ("1 + 2 - 1 in [2, 5]", {}, (), {}, True),
        ("true == false", {}, (), {}, False),
        # not binds tighter than and, and tighter than or
        ("not false and false", {}, (), {}, False),
        ("true or false and false", {}, (), {}, True),
        ("(true or false) and false", {}, (), {}, False),
        ("not (true and false)", {}, (), {}, True),
    ],
)
def test_req_de_101_the_language_evaluates_as_stated(source, attributes, done, dates, expected):
    assert holds(source, attributes, done, dates) is expected


@pytest.mark.parametrize(
    "source",
    [
        "__import__('os').system('x') == 1",
        "attributes.size.upper() == 'A'",
        "attributes.__class__ == 'a'",
        "(lambda: true)()",
        "open('x') == 1",
        "[1][0] == 1",
        "attributes['size'] == 'a'",
        "x = true",
        "true if true else false",
        "Attributes.size == 'a'",
    ],
)
def test_req_de_101_nothing_that_could_run_in_the_host_language_parses(source):
    with pytest.raises(ExpressionError):
        compile_expression(source)


def test_req_de_101_date_arithmetic_leaving_the_calendar_is_an_error_not_a_crash():
    with pytest.raises(ExpressionError, match="range"):
        holds("anchor + 999999999 > anchor")


def facts(**kw):
    return Facts(kw.get("attributes", {}), frozenset(kw.get("done", ())), kw.get("dates", {}))


def test_req_de_102_a_false_when_skips_with_the_expression_as_the_reason():
    rule = make(when="attributes.size == 'small'")
    result = rule.evaluate(ANCHOR, CAL, facts(attributes={"size": "large"}))
    assert isinstance(result, Skipped)
    assert "attributes.size == 'small'" in result.reason and result.rule_id == "TEST-001"
    assert not isinstance(rule.evaluate(ANCHOR, CAL, facts(attributes={"size": "small"})), Skipped)


def test_req_de_102_when_is_tested_after_requires_and_unless_done():
    rule = make(requires=(("lang", "fr"),), unless_done="paid", when="attributes.size == 'small'")
    # requires is tested first, so its reason is the one given even though when is false too.
    result = rule.evaluate(ANCHOR, CAL, facts(attributes={"lang": "en", "size": "large"}))
    assert "lang" in result.reason
    done = rule.evaluate(
        ANCHOR, CAL, facts(attributes={"lang": "fr", "size": "large"}, done=("paid",))
    )
    assert "paid" in done.reason
    # An unstated fact that only when needs is not reached when an earlier condition skips.
    assert isinstance(rule.evaluate(ANCHOR, CAL, facts(attributes={"lang": "en"})), Skipped)


@pytest.mark.parametrize(
    "source",
    [
        "attributes.size == 'small'",
        "false and attributes.size == 'small'",
        "attributes.size == 'small' and false",
        "true or dates.p > anchor",
        "dates.p > anchor or true",
    ],
)
def test_req_de_102_a_missing_fact_is_an_error_even_when_another_operand_decides(source):
    with pytest.raises(Unstated):
        holds(source)
    with pytest.raises(MissingFact, match="TEST-001"):
        make(when=source).evaluate(ANCHOR, CAL, facts())


def test_req_de_102_an_unrecorded_act_is_false_and_not_missing():
    assert isinstance(make(when="done.filed").evaluate(ANCHOR, CAL, facts()), Skipped)
    assert not isinstance(make(when="not done.filed").evaluate(ANCHOR, CAL, facts()), Skipped)


def test_req_de_102_the_order_of_a_formula_does_not_change_its_answer():
    for a, b in (("true", "dates.p > anchor"), ("false", "dates.p > anchor")):
        for source in (f"{a} and {b}", f"{b} and {a}", f"{a} or {b}", f"{b} or {a}"):
            with pytest.raises(Unstated):
                holds(source)


def test_req_de_103_a_rule_without_when_is_unchanged():
    rule = make()
    assert rule.when is None
    assert not isinstance(rule.evaluate(ANCHOR, CAL, facts()), Skipped)


def test_req_de_103_a_pack_rule_carries_when_and_the_checksum_covers_it():
    doc = pack()
    doc["rules"] = [{**RULE, "when": "attributes.size == 'small'"}]
    assert parse_pack(doc).rules[0].when == "attributes.size == 'small'"
    other = pack()
    other["rules"] = [{**RULE, "when": "attributes.size == 'micro'"}]
    plain = pack()
    assert len({checksum_of(doc), checksum_of(other), checksum_of(plain)}) == 3


def test_req_de_103_a_fixture_with_facts_expects_the_skip_and_the_date():
    doc = pack()
    doc["rules"] = [{**RULE, "when": "attributes.size == 'small'"}]
    doc["fixtures"] = [
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-31",
            "facts": {"attributes": {"size": "large"}},
            "expected": {"skipped": True},
        },
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-31",
            "facts": {"attributes": {"size": "small"}},
            "expected": {"nominal": "2024-02-29", "due": "2024-02-29"},
        },
    ]
    assert [r.passed for r in run_fixtures(parse_pack(doc))] == [True, True]


def test_req_de_102_date_arithmetic_out_of_range_is_not_a_missing_fact():
    rule = make(when="anchor + 999999999 > anchor")
    with pytest.raises(ExpressionError, match="range") as raised:
        rule.evaluate(ANCHOR, CAL, facts())
    assert not isinstance(raised.value, MissingFact)
