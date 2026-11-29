import pytest
from tools import uda_operational_cli as cli


def test_operator_requires_terminal(monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    operator = cli.Operator()
    with pytest.raises(ValueError, match="terminal"):
        operator.confirm()
    assert not operator.guard()


def test_operator_declines(monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    operator = cli.Operator()
    with pytest.raises(ValueError, match="refused"):
        operator.confirm()
    assert not operator.guard()


def test_operator_confirms(monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "FREEZE")
    operator = cli.Operator()
    operator.confirm()
    assert operator.guard()


def test_review_changes_require_new_decision(monkeypatch):
    calls = []
    monkeypatch.setattr("builtins.input", lambda prompt: calls.append(prompt) or "REVIEWED")
    operator = cli.Operator()
    report = {"findings": [{"pid": 42, "indicator": "cwd"}]}
    assert operator.review(report)
    assert operator.review(report)
    assert len(calls) == 1
    assert operator.review({"findings": []})
    assert operator.review(report)
    assert len(calls) == 2


def test_unresolved_findings_refused(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    operator = cli.Operator()
    assert not operator.review({"findings": [{"pid": 42, "indicator": "uninspectable"}]})
    assert operator.reviewed is None


def test_opaque_churn_does_not_repeat_prompt(monkeypatch):
    calls = []
    monkeypatch.setattr("builtins.input", lambda prompt: calls.append(prompt) or "ACCEPT-OPAQUE")
    operator = cli.Operator()
    for pid in range(100, 110):
        assert operator.review({"findings": [{"pid": pid, "indicator": "uninspectable"}]})
    assert len(calls) == 1


def test_new_concrete_access_still_requires_review(monkeypatch):
    answers = iter(["ACCEPT-OPAQUE", "REVIEWED", "no"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    operator = cli.Operator()
    assert operator.review({"findings": [{"pid": 1, "indicator": "uninspectable"}, {"pid": 2, "indicator": "cwd"}]})
    assert not operator.review({"findings": [{"pid": 3, "indicator": "cwd"}]})
