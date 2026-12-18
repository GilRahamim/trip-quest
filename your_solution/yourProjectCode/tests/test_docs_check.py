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


# --- per-file extras ---------------------------------------------------------

def test_extras_are_per_file():
    assert dc.extras_for(FLOG) == dc.FAILURE_EXTRAS
    assert dc.extras_for("stage3-agents/logistics/agent.md") == dc.AGENT_EXTRAS
    assert dc.extras_for(RULES) == dc.NO_EXTRAS


def test_wrong_file_extra_fails(tmp_path):
    t = tpl(RULES)
    tm = {RULES: t}
    _tree(tmp_path, _filled(t) + "\n## מה למדתי מהבדיקה הבודדת\nשורה.\n")
    fails, _ = dc.run_checks(tmp_path, tm, final=False)
    assert any("כותרת לא מורשית" in f for f in fails)
    t2 = tpl(AGENT)
    cur = _filled(t2).replace("# (דוגמה) סוכן מזג אוויר", "# סוכן") + "\n## כשל 4: x\n"
    assert dc.check_headings(t2, cur, skip_title=True,
                             extras=dc.extras_for("stage3-agents/x/agent.md")) != []


def test_failure_extras_out_of_order_or_repeated_fail():
    t = tpl(FLOG)
    base = _filled(t)
    swapped = base.replace("## מה למדתם", "## כשל 5: b\nx\n\n## כשל 4: a\nx\n\n## מה למדתם")
    assert dc.check_headings(t, swapped, extras=dc.FAILURE_EXTRAS) != []
    twice = base.replace("## מה למדתם", "## כשל 4: a\nx\n\n## כשל 4: b\nx\n\n## מה למדתם")
    assert dc.check_headings(t, twice, extras=dc.FAILURE_EXTRAS) != []
    after = base + "\n## כשל 4: a\nx\n"
    assert dc.check_headings(t, after, extras=dc.FAILURE_EXTRAS) != []
    ok = base.replace("## מה למדתם", "## כשל 4: a\nx\n\n## כשל 5: b\nx\n\n## מה למדתם")
    assert dc.check_headings(t, ok, extras=dc.FAILURE_EXTRAS) == []


def test_agent_final_extra_must_be_last_and_once():
    t = tpl(AGENT)
    base = _filled(t).replace("# (דוגמה) סוכן מזג אוויר", "# סוכן")
    early = base.replace("## הוראות לסוכן (הפרומפט)",
                         "## מה למדתי מהבדיקה הבודדת\nx\n\n## הוראות לסוכן (הפרומפט)")
    assert dc.check_headings(t, early, skip_title=True, extras=dc.AGENT_EXTRAS) != []
    twice = base + "\n## מה למדתי מהבדיקה הבודדת\nx\n\n## מה למדתי מהבדיקה הבודדת\ny\n"
    assert dc.check_headings(t, twice, skip_title=True, extras=dc.AGENT_EXTRAS) != []


# --- --final: placeholders in headings, agent folders --------------------------

def test_heading_placeholder_fails_final(tmp_path):
    t = tpl(FLOG)
    cur = _filled(t).replace("## כשל 2: (שם קצר)", "## כשל 2: x").replace(
        "## כשל 3: (שם קצר)", "## כשל 3: y")
    f = tmp_path / FLOG
    f.parent.mkdir(parents=True)
    f.write_text(cur, encoding="utf-8")  # כשל 1 still has "(שם קצר)"
    tm = {FLOG: t}
    assert dc.run_checks(tmp_path, tm, final=False)[0] == []
    fails = dc.run_checks(tmp_path, tm, final=True)[0]
    assert len(fails) == 1 and "(שם קצר)" in fails[0]


def test_agent_title_placeholder_fails_final(tmp_path):
    t = tpl(AGENT)
    rel = "stage3-agents/logistics/agent.md"
    f = tmp_path / rel
    f.parent.mkdir(parents=True)
    f.write_text(_filled(t), encoding="utf-8")  # title still "# (דוגמה) ..."
    fails = dc.run_checks(tmp_path, {rel: t}, final=True)[0]
    assert any("(דוגמה)" in x for x in fails)
    f.write_text(_filled(t).replace("# (דוגמה) סוכן מזג אוויר", "# סוכן לוגיסטיקה"),
                 encoding="utf-8")
    assert dc.run_checks(tmp_path, {rel: t}, final=True)[0] == []


def test_fixed_paren_headings_are_not_placeholders():
    t = tpl(AGENT)
    cur = _filled(t).replace("# (דוגמה) סוכן מזג אוויר", "# סוכן")
    assert dc.heading_placeholders(t, cur, skip_title=True) == []


def test_agent_dir_required(tmp_path):
    (tmp_path / "stage3-agents" / "_example-agent").mkdir(parents=True)
    assert len(dc.agent_dir_failures(tmp_path)) == 1
    d = tmp_path / "stage3-agents" / "logistics"
    d.mkdir()
    assert len(dc.agent_dir_failures(tmp_path)) == 3  # 3 files missing
    for name in ("agent.md", "test_input.json", "test_output.json"):
        (d / name).write_text("x", encoding="utf-8")
    assert dc.agent_dir_failures(tmp_path) == []


def test_real_tree_has_agent_dirs():
    assert dc.agent_dir_failures(SOLUTION_DIR) == []


# --- fences and missing template ----------------------------------------------

def test_longer_outer_fence_wraps_inner_fence():
    t = tpl(RULES)
    cur = _filled(t) + "\n````\n```\ncode\n```\n# not a heading\n````\n"
    assert dc.check_headings(t, cur) == []
    assert "# not a heading" not in list(dc._outside_fences(cur))


def test_missing_template_clean_error(monkeypatch, capsys):
    monkeypatch.setattr(dc, "_FIXED", ["nope/missing.md"])
    assert dc.main([]) == 2
    err = capsys.readouterr().err
    assert "nope/missing.md" in err and "Traceback" not in err
