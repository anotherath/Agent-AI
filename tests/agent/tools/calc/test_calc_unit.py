"""Unit tests calc tools."""

from __future__ import annotations

import json

import pytest

from agent.tools.calc import calculation_process, get_calc_tools
from agent.tools.calc.calc_diff import get_calc_diff_tool
from agent.tools.calc.calc_evaluate import calc_evaluate
from agent.tools.calc.calc_integrate import get_calc_integrate_tool
from agent.tools.calc.calc_percent_change import calc_percent_change
from agent.tools.calc.calc_solve import calc_solve
from agent.tools.calc.safe import parse_math
from tests.conftest import show_tool_result


def test_calc_registry():
    names = {t.name for t in get_calc_tools()}
    assert names == {
        "calc_evaluate",
        "calc_solve",
        "calc_diff",
        "calc_integrate",
        "calc_percent_change",
    }


def test_calc_evaluate_basic():
    data = json.loads(calc_evaluate("2*(3+4)", numeric=True))
    show_tool_result("calc_evaluate(2*(3+4))", data)
    assert "error" not in data
    assert data["numeric"] == 14


def test_calc_solve_quadratic():
    data = json.loads(calc_solve("x**2 - 4", "x"))
    show_tool_result("calc_solve(x**2 - 4)", data)
    assert set(data["solutions"]) == {"-2", "2"}


def test_calc_percent_change():
    data = json.loads(calc_percent_change(100, 120))
    show_tool_result("calc_percent_change(100->120)", data)
    assert data["percent_change"] == 20.0


def test_calc_evaluate_invalid():
    data = json.loads(calc_evaluate("???"))
    assert "error" in data


def test_calc_math_syntax():
    data = json.loads(calc_evaluate("2^3 + sqrt(4) + sin(pi/2)"))
    assert data["symbolic"] == "11"


@pytest.mark.parametrize("expression", ["x.real", "unknown(2)", "2 and 3", "sin(x, 2)"])
def test_parse_math_rejects_unsupported_syntax(expression):
    with pytest.raises(ValueError, match="không được hỗ trợ"):
        parse_math(expression)


@pytest.mark.parametrize(
    ("expression", "error"),
    [
        ("2" * 1025, "quá dài"),
        ("-" * 40 + "2", "lồng quá sâu"),
        ("2^1001", "Số mũ vượt"),
        ("(2^1000)^1000", "vượt giới hạn kích thước"),
    ],
)
def test_parse_math_limits(expression, error):
    with pytest.raises(ValueError, match=error):
        parse_math(expression)


def test_calc_diff_and_integrate_registered_tools():
    derivative = json.loads(get_calc_diff_tool().invoke({"expression": "x^3"}))
    integral = json.loads(
        get_calc_integrate_tool().invoke(
            {"expression": "x^2", "lower": "0", "upper": "1"}
        )
    )
    assert derivative["symbolic"] == "3*x**2"
    assert integral["symbolic"] == "1/3"


def test_calc_timeout(monkeypatch):
    monkeypatch.setattr(calculation_process, "_TIME_LIMIT_SECONDS", 0.001)
    data = json.loads(calc_evaluate("2 + 3"))
    assert "vượt quá giới hạn" in data["error"]
    assert data["expression"] == "2 + 3"
