# Examples

- `no_caps_agent.py` -- **LS001 + LS002**. `AgentExecutor(...)` built with
  neither `max_iterations` nor `max_execution_time`. No wall-clock ceiling
  exists at all; the iteration count silently falls back to LangChain's
  own hidden default of 15.
- `clean_bounded_agent.py` -- **clean**. Both `max_iterations` and
  `max_execution_time` are set explicitly, visible in code review and
  pinned regardless of library defaults changing.

Run against both:

```bash
loopstray examples/
```
