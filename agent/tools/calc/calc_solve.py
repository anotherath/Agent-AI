"""Tool: calc_solve — giải phương trình."""

from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field
from sympy import Eq, Symbol, solve

from agent.tools.calc.calculation_process import run_calculation
from agent.tools.calc.descriptions import (
    CALC_SOLVE,
    CALC_SOLVE_EQUATION,
    CALC_SOLVE_VARIABLE,
)
from agent.tools.calc.safe import parse_math, to_tool_result


class SolveInput(BaseModel):
    equation: str = Field(description=CALC_SOLVE_EQUATION)
    variable: str = Field(default="x", description=CALC_SOLVE_VARIABLE)


def calc_solve(equation: str, variable: str = "x") -> str:
    """Giải phương trình theo một biến."""
    return run_calculation("calc_solve", "equation", equation, variable)


def _solve(equation: str, variable: str) -> str:
    try:
        var = Symbol(variable.strip() or "x")
        text = equation.strip()
        if "=" in text:
            left, right = text.split("=", 1)
            eq = Eq(parse_math(left), parse_math(right))
            solutions = solve(eq, var)
        else:
            solutions = solve(parse_math(text), var)

        return to_tool_result(
            {
                "equation": equation,
                "variable": str(var),
                "solutions": [str(s) for s in solutions],
                "solutions_numeric": [
                    float(s.evalf())
                    if s.is_real is True and s.is_finite is True
                    else str(s.evalf())
                    for s in solutions
                ],
            }
        )
    except Exception as exc:  # noqa: BLE001
        return to_tool_result({"error": str(exc), "equation": equation})


def get_calc_solve_tool() -> StructuredTool:
    return StructuredTool.from_function(
        name="calc_solve",
        description=CALC_SOLVE,
        func=calc_solve,
        args_schema=SolveInput,
    )
