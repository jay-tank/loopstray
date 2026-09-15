import json
import textwrap

from loopstray.cli import main


def _write(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(textwrap.dedent(content))
    return p


def test_cli_exits_zero_when_clean(tmp_path, capsys):
    _write(
        tmp_path,
        "clean.py",
        """
        from langchain.agents import AgentExecutor

        executor = AgentExecutor(
            agent=agent, tools=tools,
            max_iterations=10, max_execution_time=30,
        )
        """,
    )
    code = main([str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert out == ""


def test_cli_exits_one_on_ls001(tmp_path, capsys):
    _write(
        tmp_path,
        "loop.py",
        """
        from langchain.agents import AgentExecutor

        executor = AgentExecutor(agent=agent, tools=tools)
        """,
    )
    code = main([str(tmp_path)])
    assert code == 1
    out = capsys.readouterr().out
    assert "LS001" in out
    assert "loop.py" in out


def test_cli_ls002_alone_exits_zero_without_strict(tmp_path, capsys):
    _write(
        tmp_path,
        "bare.py",
        """
        from langchain.agents import AgentExecutor

        executor = AgentExecutor(agent=agent, tools=tools, max_execution_time=30)
        """,
    )
    code = main([str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "LS002" in out


def test_cli_ls002_fails_with_strict(tmp_path, capsys):
    _write(
        tmp_path,
        "bare.py",
        """
        from langchain.agents import AgentExecutor

        executor = AgentExecutor(agent=agent, tools=tools, max_execution_time=30)
        """,
    )
    code = main([str(tmp_path), "--strict"])
    assert code == 1


def test_cli_json_output(tmp_path, capsys):
    _write(
        tmp_path,
        "loop.py",
        """
        from langchain.agents import AgentExecutor

        executor = AgentExecutor(agent=agent, tools=tools)
        """,
    )
    code = main([str(tmp_path), "--json"])
    assert code == 1
    out = capsys.readouterr().out
    data = json.loads(out)
    assert len(data) == 2
    rules = sorted(d["rule"] for d in data)
    assert rules == ["LS001", "LS002"]


def test_cli_no_python_files_found(tmp_path, capsys):
    code = main([str(tmp_path)])
    assert code == 2
    err = capsys.readouterr().err
    assert "no Python files found" in err


def test_cli_syntax_error_reported(tmp_path, capsys):
    _write(tmp_path, "bad.py", "def f(:\n")
    code = main([str(tmp_path)])
    assert code == 2
    err = capsys.readouterr().err
    assert "syntax error" in err


def test_cli_examples_directory_matches_expectations(tmp_path, capsys):
    import pathlib

    examples_dir = pathlib.Path(__file__).resolve().parents[1] / "examples"
    code = main([str(examples_dir), "--json"])
    out = capsys.readouterr().out
    data = json.loads(out)
    rules = sorted(set(f["rule"] for f in data))
    assert rules == ["LS001", "LS002"]
    assert code == 1
