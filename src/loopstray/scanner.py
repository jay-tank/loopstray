"""Scanner for LangChain ``AgentExecutor`` construction sites missing a
wall-clock or iteration ceiling.

The scanner parses source with the standard-library ``ast`` module and
**never imports or executes the target code**. It flags a construction of
``AgentExecutor(...)`` or ``AgentExecutor.from_agent_and_tools(...)`` that
is missing the ``max_execution_time`` and/or ``max_iterations`` keyword
argument.

Verified against LangChain's own source (``langchain_classic/agents/agent.py``,
current as of this tool's design):

  - ``max_iterations: int | None = 15`` -- there IS a hidden default cap on
    iteration count. An AgentExecutor built with no ``max_iterations`` kwarg
    at all is not infinitely-looping on iteration count alone; it inherits
    this library default of 15 steps.
  - ``max_execution_time: float | None = None`` -- there is NO default
    wall-clock cap. An AgentExecutor built with no ``max_execution_time``
    kwarg has no ceiling on total run time at all: 15 iterations, each
    stuck on a slow/hanging tool call or a verbose multi-thousand-token
    reasoning step, can still run for minutes and burn real LLM API cost
    with nothing to stop it early.

This is why loopstray treats the two omissions at different severities
(see rules below) rather than only flagging "neither is set" -- the
honest, verified default behavior is asymmetric between the two knobs.

Rules:
  LS001 (blocker) -- ``max_execution_time`` is absent from the
      construction call. No wall-clock ceiling exists at all (the library
      default is unbounded time), regardless of whether an iteration cap
      is present -- a single slow tool call or a verbose reasoning step
      can still run indefinitely / until an infrastructure-level timeout
      finally kills the request, usually far later and at far higher cost
      than an explicit cap would have allowed.
  LS002 (warning) -- ``max_iterations`` is absent from the construction
      call. Lower confidence than LS001: the library's own hidden default
      of 15 iterations still applies, so this is not unbounded looping --
      but relying on an undocumented-in-your-own-code library default
      is fragile (it is not visible in code review, and is not guaranteed
      stable across LangChain versions) and 15 iterations of tool calls
      can still be a meaningfully expensive, invisible-until-the-bill
      surprise for an agent that never converges.

A construction call is skipped entirely (no finding, not even a
false-negative-safe guess) when it contains a ``**`` dict-unpack
(``AgentExecutor(**config)``) -- the scanner cannot resolve whether
``max_execution_time``/``max_iterations`` are inside that dict. This is a
documented, honest limitation, not a bug.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass
from typing import List, Optional, Tuple

LS001 = "LS001"
LS002 = "LS002"
BLOCKER = "blocker"
WARN = "warn"

INLINE_IGNORE = "loopstray: ignore"
NOQA = "noqa"

_TIME_KWARG = "max_execution_time"
_ITER_KWARG = "max_iterations"

_FIX_LS001 = (
    "No max_execution_time is set on this AgentExecutor -- there is no "
    "wall-clock ceiling at all (LangChain's own default is unbounded "
    "time). A single hanging tool call or a verbose reasoning loop can "
    "run for minutes, burning LLM API cost the whole way, before an "
    "infrastructure-level timeout (if any) finally kills it. Add "
    "max_execution_time=<seconds> to this construction call."
)
_FIX_LS002 = (
    "No max_iterations is set on this AgentExecutor. LangChain's own "
    "default (15, as of this tool's verified check) still applies, so "
    "this is not unbounded -- but that default is invisible in this code "
    "and not guaranteed stable across versions. Set max_iterations= "
    "explicitly so the ceiling is visible in review and pinned regardless "
    "of library defaults changing."
)


@dataclass
class Finding:
    file: str
    line: int
    col: int
    rule: str
    severity: str
    message: str
    fix: str

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "line": self.line,
            "col": self.col,
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "fix": self.fix,
        }

    def __str__(self) -> str:
        tag = "BLOCKER" if self.severity == BLOCKER else "WARN"
        return (
            f"{self.file}:{self.line}:{self.col}: [{tag} {self.rule}] "
            f"{self.message}"
        )


def _attr_chain(func: ast.AST) -> Tuple[Tuple[str, ...], Optional[str]]:
    """Return (trailing attribute names, root Name id) for a call target."""
    parts: List[str] = []
    cur = func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    parts.reverse()
    root = cur.id if isinstance(cur, ast.Name) else None
    return tuple(parts), root


def _is_agent_executor_call(func: ast.AST) -> Optional[str]:
    """Return a human label for an AgentExecutor construction call, or None.

    Matches a direct ``AgentExecutor(...)`` call (bare name, or an
    attribute tail such as ``agents.AgentExecutor(...)``), and the
    classmethod-style ``AgentExecutor.from_agent_and_tools(...)``.
    """
    path, root = _attr_chain(func)
    if not path:
        # bare call: AgentExecutor(...)
        if isinstance(func, ast.Name) and func.id == "AgentExecutor":
            return "AgentExecutor(...)"
        return None
    if path[-1] == "AgentExecutor":
        return "AgentExecutor(...)"
    if len(path) >= 2 and path[-2] == "AgentExecutor" and path[-1] == "from_agent_and_tools":
        return "AgentExecutor.from_agent_and_tools(...)"
    # `AgentExecutor.from_agent_and_tools(...)` where AgentExecutor is the
    # root Name (bound via `from x import AgentExecutor`) rather than an
    # attribute itself -- path is just ("from_agent_and_tools",) here.
    if path == ("from_agent_and_tools",) and root == "AgentExecutor":
        return "AgentExecutor.from_agent_and_tools(...)"
    return None


def _has_double_star(call: ast.Call) -> bool:
    return any(kw.arg is None for kw in call.keywords)


def _has_kwarg(call: ast.Call, name: str) -> bool:
    return any(kw.arg == name for kw in call.keywords)


def _find_agent_executor_calls(node: ast.AST) -> List[Tuple[ast.Call, str]]:
    out: List[Tuple[ast.Call, str]] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            label = _is_agent_executor_call(child.func)
            if label is not None:
                out.append((child, label))
    return out


def _scan_python(source: str, filename: str) -> List[Finding]:
    tree = ast.parse(source, filename=filename)
    findings: List[Finding] = []

    for call, label in _find_agent_executor_calls(tree):
        if _has_double_star(call):
            # Cannot resolve whether the caps are inside the unpacked dict.
            # Honest limitation: skip rather than guess.
            continue

        has_time = _has_kwarg(call, _TIME_KWARG)
        has_iters = _has_kwarg(call, _ITER_KWARG)

        if not has_time:
            findings.append(
                Finding(
                    file=filename,
                    line=call.lineno,
                    col=call.col_offset + 1,
                    rule=LS001,
                    severity=BLOCKER,
                    message=(
                        f"{label} has no max_execution_time set -- no "
                        "wall-clock ceiling exists; a stuck reasoning loop "
                        "or a hanging tool call can run indefinitely, "
                        "burning LLM API cost on every step."
                    ),
                    fix=_FIX_LS001,
                )
            )
        if not has_iters:
            findings.append(
                Finding(
                    file=filename,
                    line=call.lineno,
                    col=call.col_offset + 1,
                    rule=LS002,
                    severity=WARN,
                    message=(
                        f"{label} has no max_iterations set -- it falls "
                        "back to LangChain's own hidden default (15), "
                        "which is invisible in this code and not pinned "
                        "against future library changes."
                    ),
                    fix=_FIX_LS002,
                )
            )

    return _apply_inline_ignore(findings, source)


def _line_suppresses(line: str, rule: str) -> bool:
    if INLINE_IGNORE in line:
        return True
    idx = line.find(NOQA)
    if idx == -1:
        return False
    rest = line[idx + len(NOQA):].lstrip()
    if not rest.startswith(":"):
        return True
    return rule in rest


def _apply_inline_ignore(findings: List[Finding], source: str) -> List[Finding]:
    lines = source.splitlines()
    kept: List[Finding] = []
    for f in findings:
        idx = f.line - 1
        if 0 <= idx < len(lines) and _line_suppresses(lines[idx], f.rule):
            continue
        kept.append(f)
    return kept


PY_EXT = ".py"
_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist", ".tox"}


def scan_source(source: str, filename: str = "<string>") -> List[Finding]:
    """Scan one Python source string and return sorted findings."""
    findings = _scan_python(source, filename)
    findings.sort(key=lambda f: (f.line, f.col, f.rule))
    return findings


def scan_file(path: str) -> List[Finding]:
    """Scan a single Python file on disk and return sorted findings."""
    with open(path, "r", encoding="utf-8") as fh:
        source = fh.read()
    return scan_source(source, filename=str(path))


def iter_python_files(paths: List[str]) -> List[str]:
    files: List[str] = []
    for raw in paths:
        if os.path.isdir(raw):
            for root, dirs, names in os.walk(raw):
                dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
                for name in sorted(names):
                    if name.endswith(PY_EXT):
                        files.append(os.path.join(root, name))
        elif raw.endswith(PY_EXT):
            files.append(raw)
    return sorted(files)
