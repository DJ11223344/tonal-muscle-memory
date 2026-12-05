from datetime import date, timedelta

import pytest

from toneget import metrics as m
from toneget.metrics import SetRecord, WorkoutRecord, MarkerRecord, DateRange

TODAY = date(2026, 3, 31)  # a Tuesday


def S(wid, mid, day, weight=100.0, reps=5, tonal=None, mode="standard"):
    return SetRecord(workout_id=wid, movement_id=mid, day=day, weight=weight, reps=reps,
                     tonal_1rm=tonal, mode=mode)


def W(wid, day, volume=1000.0, reps=10, minutes=30.0, workout_type="Linear", sets=3,
      in_program=True, title=None):
    return WorkoutRecord(id=wid, day=day, volume=volume, reps=reps, minutes=minutes,
                         workout_type=workout_type, sets=sets, in_program=in_program, title=title)


# --- e1RM -----------------------------------------------------------------

def test_estimate_1rm_prefers_tonal():
    assert m.estimate_1rm(100, 5, 120) == 120


def test_estimate_1rm_epley():
    assert m.estimate_1rm(100, 10, None) == pytest.approx(133.33, abs=0.01)


def test_estimate_1rm_nulls():
    assert m.estimate_1rm(None, 5, None) is None
    assert m.estimate_1rm(100, 0, None) is None
    assert m.estimate_1rm(100, 15, None) is None
    assert m.estimate_1rm(100, None, None) is None


def test_estimate_1rm_zero_tonal_falls_back():
    assert m.estimate_1rm(100, 5, 0) == pytest.approx(116.67, abs=0.01)


def test_counts_for_strength_excludes_modes():
    d = date(2026, 3, 1)
    assert m.counts_for_strength(S("w", "m", d))
    assert m.counts_for_strength(S("w", "m", d, mode="spotter"))
    assert m.counts_for_strength(S("w", "m", d, mode=None))
    for mode in ("eccentric", "chains", "iso", "dropset", "warmup"):
        assert not m.counts_for_strength(S("w", "m", d, mode=mode)), mode
    assert not m.counts_for_strength(S("w", "m", d, weight=0))
    assert not m.counts_for_strength(S("w", "m", d, weight=None))
    assert not m.counts_for_strength(S("w", "m", d, reps=0))


def test_session_bests_one_per_workout():
    d1, d2 = date(2026, 3, 1), date(2026, 3, 3)
    sets = [
        S("w2", "bench", d2, tonal=130),
        S("w1", "bench", d1, tonal=120), S("w1", "bench", d1, tonal=125),
        S("w1", "bench", d1, tonal=200, mode="eccentric"),
        S("w1", "row", d1, tonal=90),
    ]
    assert m.session_bests(sets) == {"bench": [(d1, 125), (d2, 130)], "row": [(d1, 90)]}


# --- plateau --------------------------------------------------------------

def _sessions(prior, recent):
    out = [(TODAY - timedelta(days=60 + i), v) for i, v in enumerate(prior)]
    out += [(TODAY - timedelta(days=3 + 5 * i), v) for i, v in enumerate(recent)]
    return sorted(out)


def test_plateau_flat_is_true():
    assert m.is_plateau(_sessions([100], [100, 100.5, 100.9]), TODAY) is True


def test_plateau_one_percent_gain_is_false():
    assert m.is_plateau(_sessions([100], [100, 100.5, 101.0]), TODAY) is False


def test_plateau_insufficient_sessions():
    assert m.is_plateau(_sessions([100], [100, 100]), TODAY) is False


def test_plateau_insufficient_prior():
    assert m.is_plateau(_sessions([], [100, 100, 100]), TODAY) is False


def test_plateau_empty():
    assert m.is_plateau([], TODAY) is False


# --- period totals --------------------------------------------------------

def test_period_totals_fills_gaps():
    ws = [W("a", date(2026, 3, 2), volume=100, minutes=10), W("b", date(2026, 3, 4), volume=50),
          W("c", date(2026, 3, 18), volume=10)]  # Mon 2nd, Wed 4th, Wed 18th
    out = m.period_totals(ws, "week")
    assert [p.period_start for p in out] == [date(2026, 3, 2), date(2026, 3, 9), date(2026, 3, 16)]
    assert out[0].volume == 150 and out[0].workouts == 2 and out[0].reps == 20
    assert out[0].minutes == 40 and out[0].sets == 6
    assert out[1].volume == 0 and out[1].workouts == 0


def test_period_totals_month():
    ws = [W("a", date(2026, 1, 31)), W("b", date(2026, 3, 1))]
    out = m.period_totals(ws, "month")
    assert [p.period_start for p in out] == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]
    assert [p.workouts for p in out] == [1, 0, 1]


def test_period_totals_empty():
    assert m.period_totals([], "week") == []


def test_workout_group_mapping():
    assert m.workout_group("Linear", True) == "coach"
    assert m.workout_group("Linear", False) == "other"
    assert m.workout_group("DailyLift", False) == "other"
    assert m.workout_group("Custom", False) == "custom"
    assert m.workout_group("FreeLift", False) == "free"
    assert m.workout_group(None, False) == "other"


def test_period_totals_by_group_unknown_type_is_other():
    d = date(2026, 3, 2)
    ws = [W("a", d, volume=100), W("b", d, volume=40, workout_type="Custom", in_program=False),
          W("c", d, volume=7, workout_type="Mystery", in_program=False),
          W("d", date(2026, 3, 16), volume=5, workout_type="Free Lift", in_program=False)]
    out = m.period_totals_by_group(ws, "week")
    assert out[0] == (d, {"coach": 100, "free": 0, "custom": 40, "other": 7})
    assert out[1] == (date(2026, 3, 9), {"coach": 0, "free": 0, "custom": 0, "other": 0})
    assert out[2][1]["free"] == 5


# --- ranges ---------------------------------------------------------------

def test_resolve_range_baseline_default():
    b = date(2026, 1, 15)
    r = m.resolve_range(None, None, None, b, TODAY)
    assert (r.start, r.end, r.preset) == (b, TODAY, "baseline")
    assert m.resolve_range("bogus", None, None, b, TODAY).start == b


def test_resolve_range_baseline_missing_is_all():
    r = m.resolve_range("baseline", None, None, None, TODAY)
    assert r.start is None and r.end == TODAY


def test_resolve_range_presets():
    t = date(2026, 3, 31)
    assert m.resolve_range("4w", None, None, None, t).start == t - timedelta(days=28)
    assert m.resolve_range("3m", None, None, None, t).start == date(2025, 12, 31)
    assert m.resolve_range("6m", None, None, None, t).start == date(2025, 9, 30)  # clamped
    assert m.resolve_range("1y", None, None, None, date(2028, 2, 29)).start == date(2027, 2, 28)
    assert m.resolve_range("all", None, None, date(2026, 1, 1), t).start is None


def test_resolve_range_custom_swapped():
    r = m.resolve_range("custom", "2026-03-10", "2026-02-01", None, TODAY)
    assert (r.start, r.end, r.preset) == (date(2026, 2, 1), date(2026, 3, 10), "custom")


def test_resolve_range_custom_garbage():
    r = m.resolve_range("custom", "zzz", "2020-13-40", None, TODAY)
    assert r.start is None and r.end == TODAY
    r = m.resolve_range("custom", "2026-01-01", None, None, TODAY)
    assert (r.start, r.end) == (date(2026, 1, 1), TODAY)


def test_date_range_contains():
    r = DateRange(date(2026, 1, 1), date(2026, 1, 31))
    assert r.contains(date(2026, 1, 1)) and r.contains(date(2026, 1, 31))
    assert not r.contains(date(2026, 2, 1))
    assert DateRange(None, date(2026, 1, 31)).contains(date(2000, 1, 1))


# --- range change ---------------------------------------------------------

def test_range_change_pct():
    rc = m.range_change([(date(2026, 3, 2), 1357), (date(2026, 1, 1), 438)])
    assert (rc.start, rc.end) == (438, 1357)
    assert rc.pct == pytest.approx(209.8, abs=0.1)


def test_range_change_zero_start_pct_none():
    assert m.range_change([(date(2026, 1, 1), 0), (date(2026, 1, 2), 5)]).pct is None


def test_range_change_empty_none():
    assert m.range_change([]) is None


# --- eras -----------------------------------------------------------------

def test_build_eras_ends_day_before_next():
    mk = [MarkerRecord(date(2026, 2, 1), "Phase 2", False, True),
          MarkerRecord(date(2026, 1, 1), "Phase 1", True, True)]
    eras = m.build_eras(mk, TODAY)
    assert eras == [m.Era("Phase 1", date(2026, 1, 1), date(2026, 1, 31)),
                    m.Era("Phase 2", date(2026, 2, 1), TODAY)]


def test_build_eras_ignores_non_era_markers():
    mk = [MarkerRecord(date(2026, 1, 1), "Era", False, True),
          MarkerRecord(date(2026, 1, 10), "Note", False, False)]
    assert m.build_eras(mk, TODAY) == [m.Era("Era", date(2026, 1, 1), TODAY)]


def test_build_eras_none():
    assert m.build_eras([MarkerRecord(date(2026, 1, 1), "Calibration", True, False)], TODAY) == []


def test_summarize_eras_counts_and_scores():
    eras = [m.Era("A", date(2026, 1, 1), date(2026, 1, 31)), m.Era("B", date(2026, 2, 1), TODAY)]
    ws = [W("1", date(2026, 1, 5), volume=100), W("2", date(2026, 1, 20), volume=50),
          W("3", date(2026, 2, 3), volume=10)]
    hist = [(date(2025, 12, 20), 300), (date(2026, 1, 5), 310), (date(2026, 1, 20), 320),
            (date(2026, 2, 3), 330)]
    a, b = m.summarize_eras(eras, ws, hist)
    assert (a.workouts, a.volume, a.overall_start, a.overall_end) == (2, 150, 300, 320)
    assert (b.workouts, b.volume, b.overall_start, b.overall_end) == (1, 10, 320, 330)


# --- frozen ---------------------------------------------------------------

def test_frozen_regions_flat_60_days():
    hist = {"core": [(TODAY - timedelta(days=120), 1000), (TODAY - timedelta(days=90), 1087),
                     (TODAY - timedelta(days=30), 1087), (TODAY - timedelta(days=1), 1087)]}
    out = m.frozen_regions(hist, TODAY)
    assert out == [m.FrozenScore("core", 1087, TODAY - timedelta(days=90), 90)]


def test_frozen_regions_recent_change_not_frozen():
    hist = {"upper": [(TODAY - timedelta(days=120), 1000), (TODAY - timedelta(days=10), 1010)],
            "lower": []}
    assert m.frozen_regions(hist, TODAY) == []


def test_frozen_muscles_requires_workouts_since():
    stale = TODAY - timedelta(days=100)
    muscles = [("Abs", 300.0, stale), ("Chest", 500.0, TODAY - timedelta(days=5))]
    assert m.frozen_muscles(muscles, [stale - timedelta(days=1)], TODAY) == []
    out = m.frozen_muscles(muscles, [TODAY - timedelta(days=2)], TODAY)
    assert out == [m.FrozenScore("Abs", 300.0, stale, 100)]


# --- imbalance / peaks ----------------------------------------------------

def test_imbalance_ratio():
    hi, lo, ratio = m.imbalance({"Back": 2007, "Biceps": 983, "Chest": 1500})
    assert (hi, lo) == ("Back", "Biceps") and ratio == pytest.approx(2.04, abs=0.01)


def test_imbalance_single_or_zero_none():
    assert m.imbalance({"Back": 100}) is None
    assert m.imbalance({"Back": 100, "Abs": 0}) is None
    assert m.imbalance({}) is None


# --------------------------------------------------------------------------
# Insights
# --------------------------------------------------------------------------

D = date(2026, 3, 1)


def _e1(*pairs):
    """Build session-best lists: (day_offset, e1rm) from D."""
    return [(D + timedelta(days=off), e1) for off, e1 in pairs]


def test_peak_lifts_ranks_by_pct_of_all_time_best():
    # Curl at 100% of its best outranks a heavier deadlift at 80% of its best.
    range_bests = {
        "curl": _e1((0, 50.0)),
        "deadlift": _e1((0, 200.0)),
        "bench": _e1((7, 90.0)),
    }
    all_bests = {
        "curl": _e1((-30, 50.0), (-14, 45.0), (0, 50.0)),          # 3 sessions, at peak
        "deadlift": _e1((-60, 250.0), (-30, 240.0), (0, 200.0)),    # 80% of peak
        "bench": _e1((-40, 100.0), (-20, 95.0), (7, 90.0)),         # 90% of peak
        "once": _e1((0, 999.0)),                                    # < min_sessions
    }
    rows = m.peak_lifts(range_bests, all_bests, top=6, min_sessions=3)
    assert [r[0] for r in rows] == ["curl", "bench", "deadlift"]
    assert rows[0] == ("curl", 50.0, 50.0, 100.0, D)
    assert rows[1][3] == 90.0
    assert rows[2][3] == 80.0


def test_best_sets_returns_the_set_behind_each_best_e1rm():
    sets = [
        S("w1", "curl", D, weight=20, reps=10),                        # 26.67
        S("w2", "curl", D + timedelta(7), weight=21, reps=15, tonal=32.1),  # Tonal's 32.1 wins
        S("w2", "curl", D + timedelta(7), weight=25, reps=3),          # 27.5
        S("w3", "bench", D, weight=100, reps=5),                       # 116.67
        S("w4", "bench", D + timedelta(7), weight=100, reps=5),        # tie: latest wins
        S("w4", "bench", D + timedelta(7), weight=500, reps=1, mode="eccentric"),  # doesn't count
    ]
    best = m.best_sets(sets)
    assert (best["curl"].weight, best["curl"].reps, m.set_e1rm(best["curl"])) == (21, 15, 32.1)
    assert best["bench"].workout_id == "w4" and best["bench"].weight == 100
    assert m.best_sets([]) == {}


def test_peak_lifts_skips_below_min_sessions_and_missing():
    range_bests = {"a": _e1((0, 100.0)), "b": _e1((0, 50.0))}
    all_bests = {"a": _e1((-10, 100.0), (0, 100.0))}  # only 2 sessions
    assert m.peak_lifts(range_bests, all_bests, min_sessions=3) == []


def test_span_label_units_and_plurals():
    assert m.span_label(D, D) == "1 Day"
    assert m.span_label(D, D + timedelta(days=11)) == "12 Days"
    assert m.span_label(D, D + timedelta(days=28)) == "29 Days"
    assert m.span_label(D, D + timedelta(days=29)) == "1 Month"
    assert m.span_label(D, D + timedelta(days=91)) == "3 Months"
    assert m.span_label(D, D + timedelta(days=363)) == "12 Months"
    assert m.span_label(D, D + timedelta(days=364)) == "1 Year"
    assert m.span_label(D, D + timedelta(days=511)) == "1.4 Years"


def test_lift_gains_needs_two_sessions_and_positive():
    bests = {"a": [(D, 100.0), (D + timedelta(7), 150.0)],      # +50%
             "b": [(D, 100.0), (D + timedelta(7), 110.0)],      # +10%
             "c": [(D, 100.0), (D + timedelta(7), 90.0)],       # down: not a gain
             "d": [(D, 100.0)],                                 # single session
             "e": [(D, 100.0), (D + timedelta(7), 120.0)],
             "f": [(D, 100.0), (D + timedelta(7), 105.0)]}
    assert m.lift_gains(bests) == [("a", 50.0), ("e", 20.0), ("b", 10.0)]


def test_lift_slips_latest_below_peak():
    bests = {"a": [(D, 100.0), (D + timedelta(7), 200.0), (D + timedelta(14), 150.0)],  # 25% below
             "b": [(D, 100.0), (D + timedelta(7), 90.0)],                               # 10% below
             "c": [(D, 100.0), (D + timedelta(7), 120.0)],                              # at peak
             "d": [(D, 100.0)]}
    assert m.lift_slips(bests) == [("a", 25.0), ("b", 10.0)]


def test_recent_prs_beat_all_earlier_sessions_in_window():
    today = date(2026, 3, 31)
    bests = {"a": [(date(2026, 1, 1), 100.0), (date(2026, 3, 10), 110.0), (date(2026, 3, 20), 120.0)],
             "b": [(date(2026, 1, 1), 100.0), (date(2026, 3, 25), 100.0)],   # tie is not a PR
             "c": [(date(2026, 3, 28), 300.0)],                              # first-ever session
             "d": [(date(2026, 1, 1), 100.0), (date(2026, 2, 20), 130.0)]}   # PR outside window
    assert m.recent_prs(bests, today) == [("a", date(2026, 3, 20), 120.0), ("a", date(2026, 3, 10), 110.0)]


def test_muscles_off_peak_biggest_gap_first():
    hist = {
        "Back": [(D - timedelta(30), 1000.0), (D, 900.0)],     # 10% below
        "Biceps": [(D - timedelta(30), 500.0), (D, 400.0)],    # 20% below
        "Chest": [(D - timedelta(30), 800.0), (D, 760.0)],     # 5% below
        "Abs": [(D - timedelta(30), 600.0), (D, 600.0)],       # at peak
        "Shoulders": [(D, 700.0)],                              # single point: at peak
    }
    assert m.muscles_off_peak(hist) == [
        ("Biceps", 400.0, 500.0, 20.0),
        ("Back", 900.0, 1000.0, 10.0),
        ("Chest", 760.0, 800.0, 5.0),
    ]


def test_muscles_off_peak_ignores_noise_and_empty():
    hist = {"Back": [(D - timedelta(7), 100.0), (D, 99.5)]}  # 0.5% below
    assert m.muscles_off_peak(hist) == []
    assert m.muscles_off_peak({}) == []
    assert m.muscles_off_peak({"Back": []}) == []


def test_top_workout_highest_volume_in_window():
    today = date(2026, 3, 31)
    ws = [
        W("old", today - timedelta(days=31), volume=9999, title="Too old"),
        W("a", today - timedelta(days=10), volume=2000, title="Heavy day"),
        W("b", today - timedelta(days=5), volume=1500, title="Medium"),
        W("c", today, volume=2000, title="Tie more recent"),
    ]
    top = m.top_workout(ws, today, days=30)
    assert top is not None and top.id == "c" and top.volume == 2000
    assert m.top_workout([], today) is None
    assert m.top_workout([W("edge", today - timedelta(days=30), volume=100)], today) is None


def test_month_volumes_this_and_previous_calendar_month():
    ws = [W("1", date(2026, 2, 1), volume=100), W("2", date(2026, 2, 28), volume=50),
          W("3", date(2026, 3, 1), volume=30), W("4", date(2026, 3, 31), volume=20),
          W("5", date(2026, 1, 31), volume=999)]
    assert m.month_volumes(ws, date(2026, 3, 31)) == (50.0, 150.0)
    assert m.month_volumes(ws, date(2026, 1, 15)) == (0.0, 0.0)  # Jan 31 is after Jan 15


def test_daily_minutes_counts_rest_days():
    today = date(2026, 3, 31)
    ws = [W("1", date(2026, 3, 31), minutes=60), W("2", date(2026, 3, 2), minutes=30),
          W("3", date(2026, 3, 1), minutes=999)]  # 30 days ago: outside (today-30, today]
    assert m.daily_minutes(ws, today) == (3.0, 45.0)
    assert m.daily_minutes([], today) == (0.0, None)


def test_gains_and_slips_ignore_sub_one_percent_noise():
    bests = {"a": [(D, 100.0), (D + timedelta(7), 100.4)],   # +0.4%: would display "+0%"
             "b": [(D, 100.0), (D + timedelta(7), 99.9)]}    # -0.1%: would display "-0%"
    assert m.lift_gains(bests) == []
    assert m.lift_slips(bests) == []
