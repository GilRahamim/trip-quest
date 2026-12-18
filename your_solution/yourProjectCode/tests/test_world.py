from trip_team.world import World, load_scenario, d, dow, tmin, hhmm, add_months, trip_dates, hours_for

W = World.load()


def test_counts():
    assert len(W.transport) == 14
    assert len(W.hotels) == 9
    assert len(W.acts) == 30


def test_dow():
    assert dow(d("2027-03-13")) == "sat"


def test_trip_dates():
    dates = trip_dates(load_scenario("s2"))
    assert dates[0] == d("2027-03-11")
    assert len(dates) == 5


def test_add_months():
    assert add_months(d("2027-03-25"), 3) == d("2027-06-25")
    assert add_months(d("2027-11-30"), 3) == d("2028-02-29")


def test_hours_for():
    assert hours_for(W.acts["A-ETH-02"], "fri") == ("08:00", "14:00")
    assert hours_for(W.acts["A-ETH-02"], "sun") == (W.acts["A-ETH-02"]["open"], W.acts["A-ETH-02"]["close"])


def test_time_helpers():
    assert tmin("08:30") == 510
    assert hhmm(510) == "08:30"
