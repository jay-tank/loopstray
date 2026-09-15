import textwrap

from loopstray.scanner import LS001, LS002, scan_source


def _src(code: str) -> str:
    return textwrap.dedent(code)


def test_no_caps_at_all_flags_both():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(agent=agent, tools=tools)
            """
        )
    )
    rules = sorted(f.rule for f in findings)
    assert rules == [LS001, LS002]


def test_both_caps_set_is_clean():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(
                agent=agent, tools=tools,
                max_iterations=10, max_execution_time=30,
            )
            """
        )
    )
    assert findings == []


def test_only_max_iterations_set_flags_ls001_only():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(agent=agent, tools=tools, max_iterations=10)
            """
        )
    )
    assert len(findings) == 1
    assert findings[0].rule == LS001


def test_only_max_execution_time_set_flags_ls002_only():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(agent=agent, tools=tools, max_execution_time=30)
            """
        )
    )
    assert len(findings) == 1
    assert findings[0].rule == LS002


def test_from_agent_and_tools_classmethod_is_flagged():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor.from_agent_and_tools(agent=agent, tools=tools)
            """
        )
    )
    rules = sorted(f.rule for f in findings)
    assert rules == [LS001, LS002]


def test_attribute_qualified_constructor_is_flagged():
    findings = scan_source(
        _src(
            """
            import langchain.agents as agents

            executor = agents.AgentExecutor(agent=agent, tools=tools)
            """
        )
    )
    rules = sorted(f.rule for f in findings)
    assert rules == [LS001, LS002]


def test_double_star_unpack_is_skipped_entirely():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            config = {"max_iterations": 10, "max_execution_time": 30}
            executor = AgentExecutor(agent=agent, tools=tools, **config)
            """
        )
    )
    assert findings == []


def test_unrelated_call_is_ignored():
    findings = scan_source(
        _src(
            """
            def go():
                return SomeOtherExecutor(agent=agent, tools=tools)
            """
        )
    )
    assert findings == []


def test_inline_ignore_suppresses_all_findings_on_line():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(agent=agent, tools=tools)  # loopstray: ignore
            """
        )
    )
    assert findings == []


def test_noqa_targeted_rule_suppresses_only_that_rule():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(agent=agent, tools=tools)  # noqa: LS002
            """
        )
    )
    assert len(findings) == 1
    assert findings[0].rule == LS001


def test_multiline_call_reports_call_start_line():
    findings = scan_source(
        _src(
            """
            from langchain.agents import AgentExecutor

            executor = AgentExecutor(
                agent=agent,
                tools=tools,
            )
            """
        )
    )
    assert len(findings) == 2
    assert findings[0].line == findings[1].line
    assert findings[0].line == 4
