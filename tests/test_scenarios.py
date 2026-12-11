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


# --- case006: rework loop

def test_rework_return_exposes_parent_from_merge_time(traced):
    exposed_at, chain = traced("case006").in_scope["LOT-K"]
    assert exposed_at == "2026-08-04T12:15:00"
    assert chain == ["ST-0502", "EU-0502", "MT-0503"]


def test_child_split_before_rework_returned_stays_clean(traced):
    r = traced("case006")
    assert "LOT-K2" not in r.in_scope
    assert "LOT-K3" in r.in_scope


def test_cycle_does_not_rewrite_direct_chain(traced):
    # LOT-K -> LOT-K-RW -> LOT-K is a loop; LOT-K-RW keeps its own direct exposure.
    assert traced("case006").in_scope["LOT-K-RW"] == ("2026-08-04T10:30:00", ["ST-0502", "EU-0502"])


# --- case007: deep genealogy

def test_exposure_reaches_the_seventh_generation(traced):
    r = traced("case007")
    assert all(f"LOT-N{i}" in r.in_scope for i in range(7))
    assert len(r.in_scope["LOT-N6"][1]) == 8


def test_earlier_inherited_exposure_beats_later_direct(traced):
    exposed_at, chain = traced("case007").in_scope["LOT-N6"]
    assert exposed_at == "2026-09-15T14:00:00"
    assert "EU-0602" not in chain


def test_earlier_direct_exposure_beats_later_inherited(traced):
    assert traced("case007").in_scope["LOT-J"] == ("2026-09-15T15:00:00", ["ST-0604", "EU-0603"])


def test_pre_exposure_side_branch_merged_back_stays_clean(traced):
    assert "LOT-B1" not in traced("case007").in_scope


# --- case008: downstream fault, no equipment carryover

def test_healthy_tool_does_not_carry_exposure(traced):
    assert "LOT-Q" not in traced("case008").in_scope


def test_downstream_fault_alone_exposes(traced):
    r = traced("case008")
    assert r.in_scope["LOT-R"] == ("2026-10-06T13:40:00", ["ST-0705", "EU-0705"])
    assert "LOT-S" not in r.in_scope


def test_lot_hit_by_both_faults_keeps_first(traced):
    assert traced("case008").in_scope["LOT-P"][1] == ["ST-0702", "EU-0701"]


# --- case009: timestamp formats and offsets

def test_offsets_are_converted_to_utc(traced):
    r = traced("case009")
    assert r.in_scope["LOT-T1"][0] == "2026-11-03T11:30:00"  # 13:30+02:00
    assert r.in_scope["LOT-T2"][0] == "2026-11-03T10:30:00"  # 07:30-03:00
    assert "LOT-T3" not in r.in_scope                         # 11:00-02:00 = 13:00Z, after clearance


def test_transfer_times_compared_in_utc(traced):
    r = traced("case009")
    assert "LOT-U1" in r.in_scope     # 08:00-05:00 = 13:00Z, after pool exposed at 12:30Z
    assert "LOT-T2A" not in r.in_scope  # 12:15+02:00 = 10:15Z, before LOT-T2 exposed at 10:30Z


def test_mixed_formats_parse_to_same_window(traced):
    (w,) = traced("case009").windows
    assert (w.start_ts, w.end_ts) == ("2026-11-03T10:00:00", "2026-11-03T12:00:00")


# --- case010: status sequencing

def test_fault_as_first_status_row_opens_a_window(traced):
    assert traced("case010").in_scope["LOT-AA"][1] == ["ST-0901", "EU-0901"]


def test_clearance_without_fault_opens_nothing(traced):
    r = traced("case010")
    assert not [w for w in r.windows if w.equipment_id == "PVD-02"]
    assert "LOT-AB" not in r.in_scope


def test_first_non_fault_status_ends_window(traced):
    r = traced("case010")
    (w,) = [w for w in r.windows if w.equipment_id == "PVD-03"]
    assert (w.clear_event_id, w.end_ts) == ("ST-0906", "2026-12-01T11:30:00")
    assert "LOT-AD" in r.in_scope and "LOT-AC" not in r.in_scope


def test_window_on_unused_tool_is_reported_but_exposes_nothing(traced):
    r = traced("case010")
    assert [w.fault_event_id for w in r.windows if w.equipment_id == "METRO-02"] == ["ST-0909"]
    assert not any(c[0] == "ST-0909" for c in r.chains().values())


def test_use_spanning_whole_window_exposed_from_fault(traced):
    assert traced("case010").in_scope["LOT-AE"] == ("2026-12-01T14:00:00", ["ST-0911", "EU-0905"])


# --- case011: chain extends the source's chosen chain; diamond

def test_chain_extends_source_chain_not_a_shorter_side_path(traced):
    r = traced("case011")
    assert r.in_scope["LOT-X"][1] == ["ST-1002", "EU-1001", "MT-1001", "MT-1002", "MT-1003"]
    assert r.in_scope["LOT-Y"] == ("2026-12-02T12:00:00", r.in_scope["LOT-X"][1] + ["MT-1004"])


def test_diamond_decided_by_arrival_time_not_id(traced):
    r = traced("case011")
    assert r.in_scope["POOL-DD"] == ("2026-12-02T13:30:00", ["ST-1004", "EU-1003", "MT-1006", "MT-1007"])
    assert "LOT-E0" not in r.in_scope
