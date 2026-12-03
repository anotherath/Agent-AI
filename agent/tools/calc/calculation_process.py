"""Chạy phép tính SymPy trong tiến trình có giới hạn thời gian."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from agent.nodes.util.run_budget import call_timeout
from agent.tools.calc.safe import to_tool_result

_TIME_LIMIT_SECONDS = 5
_MAX_INPUT_BYTES = 8192
_LINUX_ADDRESS_SPACE_LIMIT = 1024**3
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_WORKER_COMMAND = "from agent.tools.calc.calculation_process import worker; worker()"


def run_calculation(
    tool: str, input_name: str, expression: str, *args: str | int | bool | None
) -> str:
    request = json.dumps([tool, expression, *args], ensure_ascii=True)
    if len(request) > _MAX_INPUT_BYTES:
        return to_tool_result({"error": "Đầu vào phép tính quá dài"})
    timeout = min(_TIME_LIMIT_SECONDS, call_timeout("tool"))
    try:
        completed = subprocess.run(
            [sys.executable, "-c", _WORKER_COMMAND],
            input=request,
            capture_output=True,
            encoding="utf-8",
            cwd=_PROJECT_ROOT,
            timeout=timeout,
            check=True,
        )
    except subprocess.TimeoutExpired:
        error = f"Phép tính vượt quá giới hạn {timeout:g} giây"
    except (OSError, subprocess.CalledProcessError):
        error = "Tiến trình tính toán thất bại"
    else:
        return completed.stdout.strip()
    return to_tool_result({"error": error, input_name: expression})


def worker() -> None:
    if sys.platform.startswith("linux"):
        import resource

        soft_limit, hard_limit = resource.getrlimit(resource.RLIMIT_AS)
        if (
            soft_limit == resource.RLIM_INFINITY
            or soft_limit > _LINUX_ADDRESS_SPACE_LIMIT
        ):
            resource.setrlimit(
                resource.RLIMIT_AS, (_LINUX_ADDRESS_SPACE_LIMIT, hard_limit)
            )

    from agent.tools.calc.calc_diff import _diff
    from agent.tools.calc.calc_evaluate import _evaluate
    from agent.tools.calc.calc_integrate import _integrate
    from agent.tools.calc.calc_solve import _solve

    calculations = {
        "calc_diff": _diff,
        "calc_evaluate": _evaluate,
        "calc_integrate": _integrate,
        "calc_solve": _solve,
    }
    tool, *args = json.load(sys.stdin)
    sys.stdout.buffer.write(calculations[tool](*args).encode("utf-8"))
