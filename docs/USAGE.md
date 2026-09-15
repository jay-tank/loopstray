# Usage

## CLI

```bash
loopstray <path> [<path> ...] [--json] [--strict]
```

- `<path>` -- one or more files or directories. Directories are scanned
  recursively for `*.py` files (`.git`, `__pycache__`, `.venv`, `venv`,
  `node_modules`, `build`, `dist`, `.tox` are skipped).
- `--json` -- emit findings as a JSON array instead of human-readable text.
- `--strict` -- also exit `1` when only `LS002` (warning) findings are
  present. Without `--strict`, `LS002` alone still exits `0` so teams can
  adopt the tool gradually, starting with the LS001 (no wall-clock cap)
  blocker only.

Exit codes:

| Code | Meaning |
|------|---------|
| 0    | No blocker findings (and no warnings under `--strict`) |
| 1    | An LS001 blocker was found (or any finding, under `--strict`) |
| 2    | No Python files found, or a file failed to parse |

## Example

```
$ loopstray examples/no_caps_agent.py
examples/no_caps_agent.py:13:12: [BLOCKER LS001] AgentExecutor(...) has no max_execution_time set -- no wall-clock ceiling exists; a stuck reasoning loop or a hanging tool call can run indefinitely, burning LLM API cost on every step.
  fix: No max_execution_time is set on this AgentExecutor -- there is no wall-clock ceiling at all (LangChain's own default is unbounded time). A single hanging tool call or a verbose reasoning loop can run for minutes, burning LLM API cost the whole way, before an infrastructure-level timeout (if any) finally kills it. Add max_execution_time=<seconds> to this construction call.
examples/no_caps_agent.py:13:12: [WARN LS002] AgentExecutor(...) has no max_iterations set -- it falls back to LangChain's own hidden default (15), which is invisible in this code and not pinned against future library changes.
  fix: No max_iterations is set on this AgentExecutor. LangChain's own default (15, as of this tool's verified check) still applies, so this is not unbounded -- but that default is invisible in this code and not guaranteed stable across versions. Set max_iterations= explicitly so the ceiling is visible in review and pinned regardless of library defaults changing.
```

## Suppressing a finding

```python
executor = AgentExecutor(agent=agent, tools=tools)  # loopstray: ignore
```

A targeted `# noqa: LS001` or `# noqa: LS002` works too; a bare `# noqa`
silences any rule on that line.

## CI integration

```yaml
- name: Agent-loop cost gate
  run: |
    pip install loopstray
    loopstray src/
```

## Library API

```python
from loopstray import scan_file, scan_source

# From a file on disk
findings = scan_file("mymodule.py")

# From a source string (e.g. in a pre-commit hook operating on staged content)
findings = scan_source(source_text, filename="mymodule.py")

for f in findings:
    print(f.file, f.line, f.col, f.rule, f.severity, f.message)
    print(f.to_dict())
```

`Finding.rule` is `"LS001"` (blocker, no `max_execution_time`) or
`"LS002"` (warning, no `max_iterations`) -- a single construction call
missing both produces two findings, one of each rule.

## Recognised construction shapes

- `AgentExecutor(...)` -- bare name or attribute-qualified
  (`agents.AgentExecutor(...)`).
- `AgentExecutor.from_agent_and_tools(...)` -- the classmethod
  constructor shape.

A call is **skipped entirely** (no finding) when it contains a `**`
dict-unpack (`AgentExecutor(**config)`) -- loopstray cannot resolve
whether `max_execution_time`/`max_iterations` are inside that dict, and
would rather say nothing than guess wrong in either direction.
