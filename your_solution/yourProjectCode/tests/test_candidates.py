from trip_team.candidates import activity_slots, day_windows, hotel_options, transport_options
from trip_team.world import World, load_scenario

W = World.load()


def test_activity_slots_saturday_eth():
    assert {a["id"] for a in activity_slots(W, "ETH", "2027-03-13")} == {"A-ETH-01", "A-ETH-07", "A-ETH-10"}


def test_transport_options_weekday():
    ids = {t["id"] for t in transport_options(W, "ETH", "2027-03-13", "outbound")}
    assert ids == set()  # no Israeli transport on Saturday
    assert "T-ETH-F1" in {t["id"] for t in transport_options(W, "ETH", "2027-03-07", "outbound")}


def test_hotel_options():
    h = hotel_options(W, "ETH")
    assert h and set(h[0]) == {"id", "name", "steps", "quiet", "prices"}


def test_day_windows():
    scn = load_scenario("s1")
    lg = {"transport": [
        {"transport_id": "T-ETH-F1", "date": "2027-03-07", "traveler_ids": ["noa"]},
        {"transport_id": "T-ETH-R2", "date": "2027-03-11", "traveler_ids": ["noa"]}]}
    w = day_windows(W, scn, "ETH", lg)
    assert w["2027-03-07"][0] == "08:55"
    assert w["2027-03-11"][1] == "16:00"
