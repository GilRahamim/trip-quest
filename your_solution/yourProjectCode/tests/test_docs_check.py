import subprocess

from trip_team import docs_check as dc
from trip_team.paths import REPO_ROOT, SOLUTION_DIR


def _first_commit() -> str:
    return subprocess.run(
        ["git", "rev-list", "--max-parents=0", "HEAD"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.split()[0]


def tpl(rel: str) -> str:
    out = subprocess.run(
        ["git", "show", f"{_first_commit()}:your_solution/{rel}"],
        cwd=REPO_ROOT, capture_output=True, check=True,
    ).stdout
    return out.decode("utf-8").replace("\r\n", "\n")


def _filled(template: str) -> str:
    out = []
    for ln in template.splitlines():
        if ln.startswith("> תבנית"):
            continue
        if ln.strip().startswith("(") and ln.strip().endswith(")"):
            out.append("תוכן אמיתי.")
        else:
            out.append(ln)
    return "\n".join(out) + "\n"


RULES = "stage4-travel-agent/rules.md"
FLOG = "stage1-single-agent/failure-log.md"
AGENT = "stage3-agents/_example-agent/agent.md"


def test_missing_heading_is_one_problem():
    t = tpl(RULES)
    cur = _filled(t).replace("## מה הוא לא עושה\n", "")
    assert len(dc.check_headings(t, cur)) == 1


def test_filled_copy_ok():
    t = tpl(RULES)
    assert dc.check_headings(t, _filled(t)) == []


def test_failure_log_extra_failure_and_named_failures_ok():
    t = tpl(FLOG)
    cur = _filled(t).replace("## מה למדתם", "## כשל 4: משהו\nתוכן\n\n## מה למדתם")
    cur = cur.replace("## כשל 1: (שם קצר)", "## כשל 1: x")
    assert dc.check_headings(t, cur) == []


def test_swapped_headings_one_problem():
    t = tpl(RULES)
    a, b = "## מגבלת סבבים", "## מה הוא לא עושה"
    cur = _filled(t).replace(a, "@@").replace(b, a).replace("@@", b)
    assert len(dc.check_headings(t, cur)) == 1


def test_fenced_hash_lines_ignored():
    t = tpl(RULES)
    cur = _filled(t) + "\n```\n# not a heading\n## nor this\n```\n"
    assert dc.check_headings(t, cur) == []


def test_agent_title_excluded_and_final_heading_allowed():
    t = tpl(AGENT)
    cur = _filled(t).replace("# (דוגמה) סוכן מזג אוויר", "# סוכן לוגיסטיקה")
    assert dc.check_headings(t, cur, skip_title=True) == []
    cur += "\n## מה למדתי מהבדיקה הבודדת\nשורה.\n"
    assert dc.check_headings(t, cur, skip_title=True) == []
    assert dc.check_headings(t, cur) != []  # title differs without skip


def _tree(tmp_path, content):
    f = tmp_path / "stage4-travel-agent" / "rules.md"
    f.parent.mkdir(parents=True)
    f.write_text(content, encoding="utf-8")
    return f


def test_untouched_is_pending_and_fails_final(tmp_path):
    t = tpl(RULES)
    _tree(tmp_path, t)
    templates = {"stage4-travel-agent/rules.md": t}
    fails, pend = dc.run_checks(tmp_path, templates, final=False)
    assert fails == [] and pend == ["stage4-travel-agent/rules.md"]
    fails, _ = dc.run_checks(tmp_path, templates, final=True)
    assert len(fails) == 1


def test_template_note_fails(tmp_path):
    t = tpl(RULES)
    _tree(tmp_path, _filled(t) + "\n> תבנית.\n")
    fails, _ = dc.run_checks(tmp_path, {"stage4-travel-agent/rules.md": t}, final=False)
    assert any("תבנית" in f for f in fails)


def test_placeholder_fails_only_final(tmp_path):
    t = tpl(RULES)
    _tree(tmp_path, _filled(t) + "\n(עוד להשלים)\n")
    tm = {"stage4-travel-agent/rules.md": t}
    assert dc.run_checks(tmp_path, tm, final=False)[0] == []
    assert len(dc.run_checks(tmp_path, tm, final=True)[0]) == 1


def test_real_tree_exits_ok():
    assert dc.main([]) == 0
