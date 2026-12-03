"""Tests for blast-radius context."""

from types import SimpleNamespace

from agent.blast_radius import compute_blast_radius


def test_external_caller_detected():
    parser = SimpleNamespace(
        symbols=[SimpleNamespace(name="foo", file_path="src/a.py")],
        call_graph=[
            SimpleNamespace(caller="bar", caller_file="src/b.py", caller_line=5, callees=["foo"]),
            SimpleNamespace(caller="baz", caller_file="src/a.py", caller_line=9, callees=["foo"]),  # internal, ignored
        ],
    )
    br = compute_blast_radius(parser, ["src/a.py"])
    assert br.changed_symbols == ["foo"]
    assert len(br.external_callers) == 1
    assert br.external_callers[0]["caller_file"] == "src/b.py"
    assert br.symbol_dependents["foo"] == ["src/b.py:5"]
    assert "Blast radius" in br.to_prompt_context()


def test_no_external_callers():
    parser = SimpleNamespace(symbols=[], call_graph=[])
    br = compute_blast_radius(parser, ["x.py"])
    assert br.external_callers == []
    assert br.to_prompt_context().startswith("No external callers")


def test_dotted_callee_matches():
    parser = SimpleNamespace(
        symbols=[SimpleNamespace(name="method", file_path="src/a.py")],
        call_graph=[SimpleNamespace(caller="x", caller_file="src/b.py", caller_line=1, callees=["obj.method"])],
    )
    br = compute_blast_radius(parser, ["src/a.py"])
    assert len(br.external_callers) == 1
