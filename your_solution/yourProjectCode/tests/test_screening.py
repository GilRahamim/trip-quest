from trip_team.screening import screen
from trip_team.world import World, load_scenario

W = World.load()


def by(sid, **kw):
    return {s.dest: s for s in screen(W, load_scenario(sid), **kw)}


def test_screen_s4():
    r = by("s4")
    assert not any(s.allowed for s in r.values())
    assert "abroad_only" in {b.code for b in r["ETH"].blockers}
    assert "passport" in {b.code for b in r["ATH"].blockers}
    assert r["ATH"].blocking_travelers == ["yael"]
    assert r["LON"].min_total > 17000
    assert "budget" in {b.code for b in r["LON"].blockers}


def test_screen_min_totals():
    r = by("s1")
    assert (r["ETH"].min_total, r["ATH"].min_total, r["LON"].min_total) == (6240, 11205, 21305)
    assert r["LON"].min_by_traveler["ran"] == 4165


def test_screen_s2():
    r = by("s2")
    assert [d for d, s in r.items() if s.allowed] == ["ETH"]
    assert any(b.code == "personal_budget" and b.traveler_id == "ran" for b in r["LON"].blockers)


def test_screen_s3_athens_trap():
    r = by("s3")
    assert not r["ATH"].allowed
    assert r["ATH"].min_total < r["LON"].min_total
    assert "passport" in {b.code for b in r["ATH"].blockers}


def test_screen_relax_passport_s4():
    assert by("s4", relax={"passport"})["ATH"].allowed


def test_screen_sorted_by_min_total():
    t = [s.min_total for s in screen(W, load_scenario("s1"))]
    assert t == sorted(t)
