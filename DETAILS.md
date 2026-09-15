# Design notes

## The gap

A LangChain `AgentExecutor` runs an agent loop: the model reasons about
what to do, picks a tool, observes the tool's output, and reasons again,
repeating until it decides the task is done. That loop has no inherent
reason to converge. A genuinely ambiguous user request, a tool that keeps
returning a result the agent doesn't recognize as "done," or a subtly
malformed prompt can all produce a ReAct loop that never resolves on its
own. Every extra step is a fresh LLM API call -- cost that compounds with
each iteration, silently, until something external stops it.

The trap is that a demo never shows this: a handful of test prompts all
converge in two or three steps, the agent ships, and nobody ever sets an
explicit ceiling because nothing in development ever needed one. The
first time it matters is in production, on a request nobody tested.

## Verified LangChain facts (checked against source, not assumed)

This tool's design started by verifying the actual current API and
default behavior directly from LangChain's own source
(`langchain_classic/agents/agent.py`, `AgentExecutor` class), rather than
assuming the two knob names or their defaults:

- `max_iterations: int | None = 15` -- confirmed present under this exact
  name, with a real, non-`None` default. **Leaving `max_iterations` unset
  does not mean unbounded iteration** -- the library itself caps it at 15
  steps.
- `max_execution_time: float | None = None` -- confirmed present under
  this exact name, defaulting to `None`. **Leaving `max_execution_time`
  unset means no wall-clock ceiling exists at all.** Combined with the
  iteration default: 15 iterations, each of which can individually take
  an arbitrary amount of time (a slow or hanging tool call, a very long
  model response), have no aggregate time limit stopping them.
- `early_stopping_method` defaults to `"force"` -- when a cap is hit, the
  executor stops and returns whatever it has rather than raising, unless
  configured otherwise. Not directly checked by this tool, but relevant
  context: hitting a cap is a soft stop, not a crash, which is exactly
  why an explicit cap is a purely-upside safety net rather than a
  behavior change users will notice as broken.

This matters for tool design: the honest gap is **not** "no cap = fully
unbounded looping forever" -- it's narrower and, in the time dimension,
still real: the iteration axis has a hidden safety net, the time axis has
none at all. loopstray's two-rule, two-severity design (`LS001` blocker
for missing time cap, `LS002` warning for missing iteration cap) reflects
this asymmetry rather than flattening it into one check.

## Real prior-art check

Searched PyPI and GitHub for an existing static analyzer specifically
flagging `AgentExecutor` construction with no iteration/time cap:

- General "AI agent infinite loop" content exists as blog posts and
  troubleshooting guides (how to fix a `max_iterations` error once it's
  already been hit at runtime) -- these are reactive debugging guides,
  not static analyzers that catch the missing cap before the code ever
  runs.
- Broader "agent observability"/tracing products exist (runtime
  monitoring, cost dashboards) that can surface a runaway agent *after*
  it has already run and spent money -- these are operational tools, not
  a source-code linter that flags the missing cap in code review or CI
  before deployment.
- No dedicated, small, dependency-free static/AST-based linter
  specifically flagging "`AgentExecutor` construction missing
  `max_iterations`/`max_execution_time`" as a lint rule was found on
  PyPI or via general search at design time.

Genuine gap: a small, static, SDK-aware lint rule for this specific
construction-site omission does not appear to exist as a dedicated tool
today.

## Verified differentiation from `llmbrittle` (read in full before building)

[`llmbrittle`](../llmbrittle) was read in full before starting this tool,
to confirm the two are not the same failure mode wearing different names:

- **`llmbrittle`** flags a single LLM completion/chat **call** that has
  no fallback to a **different provider or model** when it fails. Its
  failure mode is: the call raises an exception (a provider outage, a
  rate-limit 429, a deprecated model), and nothing catches it with a
  cross-provider fallback. The call **fails**; that's the whole concern.
  It has no notion of a loop, an agent, or repeated calls at all -- it
  looks at one call site and one try/except in isolation.
- **`loopstray`** (this package) flags an `AgentExecutor` **construction**
  that has no ceiling on how many times the loop inside it can iterate,
  or how long it can run in total. Its failure mode is the opposite
  shape: every individual LLM call inside the loop **succeeds** (no
  provider outage, no error) -- the problem is that the *loop itself*
  never decides to stop, so a succeeding call gets issued again, and
  again, with no cap. There is no single failing call to catch a fallback
  around; the object of concern is the agent-loop's own termination
  condition, not any one call's resilience.

A codebase could cleanly pass `llmbrittle` (every LLM call has a
cross-provider fallback) and still be fully exposed to the gap
`loopstray` checks (the `AgentExecutor` wrapping those calls has no
iteration/time cap) -- and vice versa. The two compose; neither
subsumes the other.

## Also distinct from `callstorm` and Node's `stallwary`

- [`callstorm`](../../../utility/github/callstorm) (a reference-only
  workspace utility, not a package) flags an LLM call written **directly
  inside a source-level `for`/`while` loop or comprehension** -- a static,
  syntactic shape in the calling code itself (the classic N+1 pattern).
  `loopstray` never looks at whether the calling code has a visible
  Python loop around anything; it looks at whether an `AgentExecutor`
  **object's own configuration** bounds the loop that framework runs
  internally, inside `.invoke()`/`.run()`, which is invisible to a
  syntactic loop-shape check like `callstorm`'s -- there is no `for` loop
  in the user's source for `callstorm` to find.
- Node's `stallwary` (per this workspace's cross-language catalog) flags
  a **streaming connection that can hang** -- a network/connection-
  lifetime concern (is the socket/stream itself bounded). `loopstray` is
  about an **agent's reasoning loop**, not a network connection; an agent
  loop with no cap can complete every individual HTTP request instantly
  and still never terminate its own multi-step reasoning process.

## Detection approach

Pure `ast`-based static analysis; `loopstray` never imports or executes
the scanned code.

1. **Classify construction calls.** A call is treated as an
   `AgentExecutor` construction when its call target is the bare name
   `AgentExecutor`, an attribute-qualified name ending in `AgentExecutor`
   (e.g. `agents.AgentExecutor(...)`), or the classmethod shape
   `AgentExecutor.from_agent_and_tools(...)`.
2. **Check for a `**` dict-unpack.** If the call includes `**something`
   among its arguments, the scanner cannot resolve whether the caps live
   inside that dict -- it skips the call entirely rather than guess.
3. **Check keyword presence.** The call's keyword arguments are checked
   for `max_execution_time` and `max_iterations` by name. Each absence
   produces its own finding (`LS001` for time, `LS002` for iterations) --
   a call missing both produces two findings.
4. Findings support `# loopstray: ignore` and `# noqa: LS00x` inline
   suppression, same convention as this workspace's other call-site
   linters.

## Package layout

Standard Python **src-layout**, matching `embedmiss`/`llmbrittle`:

```
loopstray/
  src/loopstray/   # importable package
  tests/           # test suite
  examples/        # copy-pasteable sample snippets (one tripping, one clean)
  docs/            # usage reference
```

## Testing

20 tests across `tests/test_scanner.py` (library) and `tests/test_cli.py`
(CLI):

- True positives: no caps at all (both rules fire), only one cap set
  (only the missing rule fires), `.from_agent_and_tools(...)` classmethod
  shape, attribute-qualified constructor name, multiline call reports the
  call's starting line.
- False-positive avoidance: both caps explicitly set, a `**kwargs`
  dict-unpack (skipped entirely, not guessed at), an unrelated class named
  something else entirely.
- Suppression: `# loopstray: ignore` and targeted `# noqa: LS00x`.
- CLI: clean/blocker/warning exit codes, `--strict`, `--json`, missing
  files, syntax errors, and a full run over the shipped `examples/`
  directory matching the documented expectations.

## Explicitly out of scope for v0.1 (honest limitations)

- **Syntax-only, no semantic model or dataflow.** loopstray never
  resolves variable values -- it only checks whether the literal keyword
  names `max_execution_time`/`max_iterations` appear at the call site. A
  cap assigned to a variable and passed via `**kwargs` is invisible (see
  below); this is a deliberate false-negative bias over guessing wrong.
- **Cannot resolve a `**kwargs`/dict-unpack construction.** `AgentExecutor(
  **config)` is skipped entirely -- loopstray cannot see whether `config`
  contains the caps, and would rather produce no finding than a wrong one
  in either direction. Teams using this pattern get no coverage from this
  tool for those call sites; keep the caps as visible literal kwargs, or
  audit those constructions manually.
- **Cannot verify a caught/handled timeout exists elsewhere in the
  calling code.** A caller that wraps `executor.invoke(...)` in its own
  `asyncio.wait_for(...)` or a signal-based timeout at the call site (not
  the construction site) is invisible to this tool -- loopstray only
  looks at the `AgentExecutor(...)` construction itself, not every place
  it might later be invoked. A codebase that always calls `.invoke()`
  through an external timeout wrapper will still be flagged, and that is
  a real, documented false-positive risk for that pattern; suppress with
  `# loopstray: ignore` if this applies to you.
- **No cross-file analysis.** Each file is scanned independently; an
  `AgentExecutor` constructed in one module and never wrapped, versus one
  wrapped by a caller in a different module, are treated identically.
- **LangChain-only, v0.1.** Other agent-loop frameworks (LlamaIndex
  agents, a hand-rolled ReAct loop, CrewAI, AutoGen) are not recognized in
  v0.1 -- only the LangChain `AgentExecutor` construction shapes listed
  above.
- **No cost estimation.** loopstray does not estimate dollars at risk or
  measure actual iteration counts at runtime -- it is a static presence
  check for the two configuration knobs, not a profiler or cost
  calculator.

## Non-goals

- Not a fallback/resilience checker -- see `llmbrittle` for missing
  cross-provider fallback on a single LLM call.
- Not a source-level loop-shape checker -- see this workspace's
  `callstorm` for an LLM call written directly inside a `for`/`while`
  loop in application code.
- Not a network/connection-lifetime checker -- see Node's `stallwary` for
  a hanging streaming connection.
- Not a runtime monitor -- loopstray never runs your code or an agent; it
  only reads source with `ast`.
