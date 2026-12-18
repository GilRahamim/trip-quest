import json

import pytest

from trip_team import stage1


class Reply:
    def __init__(self, content):
        self.content = content


class FakeLLM:
    def __init__(self, content):
        self.content = content

    def invoke(self, messages):
        return Reply(self.content)


def test_parse_reply_plain_and_fenced():
    assert stage1.parse_reply('{"a": 1}') == {"a": 1}
    assert stage1.parse_reply('text\n```json\n{"a": 2}\n```\nbye') == {"a": 2}


def test_parse_reply_content_blocks():
    blocks = [{"type": "text", "text": '{"a":'}, {"type": "text", "text": " 3}"}]
    assert stage1.parse_reply(blocks) == {"a": 3}


def test_run_single_agent_saves_files(tmp_path):
    plan = stage1.run_single_agent("s2", llm=FakeLLM('```json\n{"x": 1}\n```'), runs_dir=tmp_path)
    assert plan == {"x": 1}
    assert json.loads((tmp_path / "trip_plan_s2.json").read_text(encoding="utf-8")) == {"x": 1}
    assert (tmp_path / "raw_s2.txt").read_text(encoding="utf-8") == '```json\n{"x": 1}\n```'


def test_raw_is_joined_text_for_blocks(tmp_path):
    blocks = [{"type": "text", "text": '{"x":'}, {"type": "text", "text": " 1}"}]
    stage1.run_single_agent("s2", llm=FakeLLM(blocks), runs_dir=tmp_path)
    assert (tmp_path / "raw_s2.txt").read_text(encoding="utf-8") == '{"x": 1}'


def test_non_json_reply_saves_raw_and_raises(tmp_path):
    with pytest.raises(stage1.PlanParseError):
        stage1.run_single_agent("s2", llm=FakeLLM("sorry, I cannot"), runs_dir=tmp_path)
    assert (tmp_path / "raw_s2.txt").read_text(encoding="utf-8") == "sorry, I cannot"
    assert not (tmp_path / "trip_plan_s2.json").exists()


def test_non_dict_reply_raises(tmp_path):
    with pytest.raises(stage1.PlanParseError):
        stage1.run_single_agent("s2", llm=FakeLLM("[1, 2]"), runs_dir=tmp_path)


def test_run_and_report_continues_after_parse_failure(tmp_path, capsys):
    replies = {"s2": "not json", "s3": "{}"}

    class PerScenario:
        def __init__(self):
            self.n = 0

        def invoke(self, messages):
            sid = ["s2", "s3"][self.n]
            self.n += 1
            return Reply(replies[sid])

    stage1.run_and_report(["s2", "s3"], llm=PerScenario(), runs_dir=tmp_path)
    out = capsys.readouterr().out
    assert "s2" in out and "parse" in out.lower()
    assert "== s3" in out


def test_evaluate_infeasible_structure_and_relaxes_string():
    from trip_team.world import World, load_scenario
    plan = {"status": "infeasible", "violated_constraints": ["x"], "question_for_human": "q",
            "alternatives": [{"relaxes": "budget"}, {"relaxes": ["bogus"]}]}
    out = stage1.evaluate_plan(World.load(), load_scenario("s4"), plan)
    assert any("alternative 1" in o and "relaxes" in o for o in out)
    assert any("alternative 2" in o for o in out)


def test_evaluate_non_dict_alternative_is_violation_not_crash():
    from trip_team.world import World, load_scenario
    plan = {"status": "infeasible", "violated_constraints": ["x"], "question_for_human": "q",
            "alternatives": ["go to London", None]}
    out = stage1.evaluate_plan(World.load(), load_scenario("s4"), plan)
    assert any(o.startswith("alternative 1:") and "object" in o for o in out)
    assert any(o.startswith("alternative 2:") and "object" in o for o in out)


def test_evaluate_infeasible_missing_parts():
    from trip_team.world import World, load_scenario
    out = stage1.evaluate_plan(World.load(), load_scenario("s4"), {"status": "infeasible"})
    assert len(out) == 3
