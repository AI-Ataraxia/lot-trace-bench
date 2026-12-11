"""Targeted checks for the trap in each of case002-case005."""


# --- case002: open fault, repeated alarm, UP-as-clearance, half-open boundaries

def test_open_fault_window_never_closes(traced):
    r = traced("case002")
    dep = [w for w in r.windows if w.equipment_id == "DEP-03"]
    assert len(dep) == 1 and dep[0].end_ts is None
    assert r.in_scope["LOT-F"][1] == ["ST-0102", "EU-0103"]


def test_repeat_fault_does_not_start_a_new_window(traced):
    r = traced("case002")
    assert not any("ST-0103" in chain for chain in r.chains().values())


def test_up_status_clears_a_fault(traced):
    imp = [w for w in traced("case002").windows if w.equipment_id == "IMP-01"]
    assert [(w.clear_event_id, w.end_ts) for w in imp] == [("ST-0106", "2026-04-07T13:00:00")]


def test_half_open_boundaries(traced):
    r = traced("case002")
    assert "LOT-D" not in r.in_scope  # use ends exactly at fault start
    assert "LOT-G" not in r.in_scope  # use starts exactly at clearance
    assert "LOT-H" in r.in_scope      # use starts before clearance, runs past it


# --- case003: transfers before exposure

def test_split_before_exposure_stays_clean(traced):
    r = traced("case003")
    assert "LOT-M" in r.in_scope
    assert "LOT-M0" not in r.in_scope


def test_pool_split_before_contaminated_merge_stays_clean(traced):
    r = traced("case003")
    exposed_at, chain = r.in_scope["POOL-Q"]
    assert exposed_at == "2026-05-12T13:00:00" and chain[-1] == "MT-0203"
    assert "LOT-Q0" not in r.in_scope
    assert "LOT-Q1" in r.in_scope


# --- case004: multiple tools and windows, double exposure

def test_two_windows_on_one_tool_and_gap_between(traced):
    r = traced("case004")
    etch = [w.fault_event_id for w in r.windows if w.equipment_id == "ETCH-07"]
    assert etch == ["ST-0302", "ST-0304"]
    assert "LOT-T" not in r.in_scope  # ran in the gap between windows
    assert r.in_scope["LOT-U"] == ("2026-06-03T15:00:00", ["ST-0304", "EU-0305"])


def test_double_exposure_keeps_earliest(traced):
    assert traced("case004").in_scope["LOT-R"] == ("2026-06-03T08:30:00", ["ST-0302", "EU-0301"])


def test_pool_chain_follows_first_arrival_not_earliest_parent(traced):
    exposed_at, chain = traced("case004").in_scope["POOL-V"]
    assert exposed_at == "2026-06-03T11:00:00"
    assert chain == ["ST-0307", "EU-0303", "MT-0301"]


# --- case005: same-timestamp relay, shortest chain tie-break

def test_same_timestamp_relay_against_id_order(traced):
    r = traced("case005")
    assert r.in_scope["LOT-X2"][1] == ["ST-0402", "EU-0401", "MT-0402", "MT-0401"]


def test_shortest_chain_wins_on_equal_exposure_time(traced):
    r = traced("case005")
    assert r.in_scope["POOL-Y"] == ("2026-07-21T10:00:00", ["ST-0402", "EU-0401", "MT-0406"])
    assert "LOT-Z" not in r.in_scope and "LOT-Z0" not in r.in_scope
