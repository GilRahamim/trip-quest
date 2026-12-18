import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel

from trip_team import llm


class Out(BaseModel):
    n: int


class _Runnable:
    def __init__(self, replies, calls):
        self.replies, self.calls = replies, calls

    def invoke(self, messages):
        self.calls.append(messages)
        r = self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]
        return Out.model_validate(r)  # invalid dict raises ValidationError


class StubLLM:
    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def with_structured_output(self, schema):
        return _Runnable(self.replies, self.calls)


def test_retry_once_then_valid():
    stub = StubLLM([{"n": "bad"}, {"n": 3}])
    res = llm.structured(Out, "sys", "user", llm=stub)
    assert res.n == 3
    assert len(stub.calls) == 2
    assert "previous output was invalid" not in str(stub.calls[0])
    assert "previous output was invalid" in str(stub.calls[1])


def test_always_invalid_raises_after_two_calls():
    stub = StubLLM([{"n": "bad"}])
    with pytest.raises(llm.AgentOutputError):
        llm.structured(Out, "sys", "user", llm=stub)
    assert len(stub.calls) == 2


def test_cache_dir_written(tmp_path):
    stub = StubLLM([{"n": 1}])
    llm.structured(Out, "sys", "user", llm=stub, cache_dir=tmp_path)
    assert "user" in (tmp_path / "prompt.txt").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "output.json").read_text(encoding="utf-8")) == {"n": 1}


def test_default_model_string(monkeypatch):
    seen = {}
    monkeypatch.delenv("TRIP_LLM", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("TRIP_NO_DOTENV", "1")
    monkeypatch.setattr(llm, "init_chat_model", lambda m, **kw: seen.update(m=m, kw=kw) or "model")
    assert llm.get_llm() == "model"
    assert seen["m"] == "anthropic:claude-sonnet-5-5"
    assert "temperature" not in seen["kw"]  # API rejects temperature=0 on sonnet-5-5


def test_temperature_zero_on_other_models(monkeypatch):
    seen = {}
    monkeypatch.setenv("TRIP_LLM", "anthropic:claude-haiku-4-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("TRIP_NO_DOTENV", "1")
    monkeypatch.setattr(llm, "init_chat_model", lambda m, **kw: seen.update(kw=kw) or "model")
    llm.get_llm()
    assert seen["kw"]["temperature"] == 0


def test_missing_key_clear_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: None)
    with pytest.raises(llm.MissingApiKeyError, match="ANTHROPIC_API_KEY") as exc:
        llm.get_llm()
    assert ".env.example" not in str(exc.value)
    assert "README" in str(exc.value)


def test_cli_stage1_without_key_clean_message():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in __import__("os").environ.items() if k != "ANTHROPIC_API_KEY"}
    env["TRIP_NO_DOTENV"] = "1"
    p = subprocess.run([sys.executable, "-m", "trip_team", "stage1", "s2"], cwd=root,
                       env=env, capture_output=True, text=True)
    assert p.returncode != 0
    assert "ANTHROPIC_API_KEY" in p.stderr
    assert "Traceback" not in p.stderr


def test_empty_trip_llm_falls_back_to_default(monkeypatch):
    seen = {}
    monkeypatch.setenv("TRIP_LLM", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("TRIP_NO_DOTENV", "1")
    monkeypatch.setattr(llm, "init_chat_model", lambda m, **kw: seen.update(m=m) or "model")
    llm.get_llm()
    assert seen["m"] == "anthropic:claude-sonnet-5-5"


def test_no_temperature_on_haiku_5(monkeypatch):
    seen = {}
    monkeypatch.setenv("TRIP_LLM", "anthropic:claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("TRIP_NO_DOTENV", "1")
    monkeypatch.setattr(llm, "init_chat_model", lambda m, **kw: seen.update(kw=kw) or "model")
    llm.get_llm()
    assert "temperature" not in seen["kw"]
