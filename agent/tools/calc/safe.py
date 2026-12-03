"""Đọc cú pháp toán giới hạn và chuẩn hóa kết quả SymPy."""

from __future__ import annotations

import ast
import json
import math
import operator
import re
from typing import Any

from sympy import (
    Abs,
    E,
    Float,
    I,
    Integer,
    N,
    Symbol,
    acos,
    asin,
    atan,
    cos,
    exp,
    log,
    oo,
    pi,
    simplify,
    sin,
    sqrt,
    tan,
)
from sympy.core.expr import Expr

_MAX_EXPRESSION_LENGTH = 1024
_MAX_NODES = 128
_MAX_DEPTH = 24
_MAX_EXPONENT = 1000
_MAX_POWER_BITS = 8192
_MATH_CHARACTERS = re.compile(r"[\w\s.+*/^(),-]+")

_CONSTANTS = {"pi": pi, "E": E, "e": E, "I": I, "oo": oo}
_FUNCTIONS = {
    "sqrt": (sqrt, (1,)),
    "sin": (sin, (1,)),
    "cos": (cos, (1,)),
    "tan": (tan, (1,)),
    "asin": (asin, (1,)),
    "acos": (acos, (1,)),
    "atan": (atan, (1,)),
    "exp": (exp, (1,)),
    "log": (log, (1, 2)),
    "ln": (log, (1,)),
    "Abs": (Abs, (1,)),
    "abs": (Abs, (1,)),
}
_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def parse_math(expression: str) -> Expr:
    """Dựng đối tượng SymPy từ cây cú pháp với phép toán được hỗ trợ."""
    if len(expression) > _MAX_EXPRESSION_LENGTH:
        raise ValueError("Biểu thức quá dài")
    text = expression.strip()
    if not text:
        raise ValueError("Biểu thức trống")
    if not _MATH_CHARACTERS.fullmatch(text):
        raise ValueError("Cú pháp toán không được hỗ trợ")
    try:
        source = text.replace("^", "**")
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        raise ValueError("Cú pháp toán không được hỗ trợ") from None
    if sum(1 for _ in ast.walk(tree)) > _MAX_NODES:
        raise ValueError("Biểu thức có quá nhiều thành phần")
    return _build_expression(tree.body, source=source, depth=0)


def _build_expression(node: ast.expr, *, source: str, depth: int) -> Expr:
    if depth > _MAX_DEPTH:
        raise ValueError("Biểu thức lồng quá sâu")

    def build_child(child: ast.expr) -> Expr:
        return _build_expression(child, source=source, depth=depth + 1)

    if isinstance(node, ast.Constant):
        if type(node.value) is int and node.value.bit_length() <= 256:
            return Integer(node.value)
        if type(node.value) is float and math.isfinite(node.value):
            literal = ast.get_source_segment(source, node)
            if literal is not None:
                return Float(literal.replace("_", ""))
        raise ValueError("Chỉ hỗ trợ số nguyên và số thập phân hữu hạn trong giới hạn")
    if isinstance(node, ast.Name) and node.id[0].isalpha():
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        if node.id not in {"True", "False", "None"}:
            return Symbol(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = build_child(node.operand)
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp):
        operation = _OPERATORS.get(type(node.op))
        if operation is not None:
            return operation(build_child(node.left), build_child(node.right))
        if isinstance(node.op, ast.Pow):
            return _power(build_child(node.left), build_child(node.right))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and not node.keywords
    ):
        entry = _FUNCTIONS.get(node.func.id)
        if entry is not None:
            function, arities = entry
            if len(node.args) in arities:
                return function(*(build_child(arg) for arg in node.args))
    raise ValueError("Cú pháp hoặc hàm toán không được hỗ trợ")


def _power(base: Expr, exponent: Expr) -> Expr:
    if (
        exponent.is_number
        and exponent.is_extended_real
        and (Abs(exponent) - _MAX_EXPONENT).is_positive
    ):
        raise ValueError(f"Số mũ vượt giới hạn ±{_MAX_EXPONENT}")
    if base.is_Rational and exponent.is_Integer:
        base_bits = max(int(base.p).bit_length(), int(base.q).bit_length())
        if base_bits * abs(int(exponent)) > _MAX_POWER_BITS:
            raise ValueError("Kết quả lũy thừa vượt giới hạn kích thước")
    return base**exponent


def expr_to_result(
    expr: Any,
    *,
    numeric: bool = False,
    precision: int = 15,
) -> dict[str, Any]:
    """Chuẩn hóa output cho agent."""
    simplified = simplify(expr)
    payload: dict[str, Any] = {
        "symbolic": str(simplified),
        "latex": None,
    }
    try:
        from sympy import latex

        payload["latex"] = latex(simplified)
    except Exception:
        payload["latex"] = str(simplified)

    if numeric:
        try:
            payload["numeric"] = float(N(simplified, precision))
        except Exception:
            payload["numeric"] = str(N(simplified, precision))
    return payload


def to_tool_result(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


__all__ = ["parse_math", "expr_to_result", "to_tool_result"]
