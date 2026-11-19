from datetime import date

from toneget import metrics as m
from toneget.metrics import SetRecord


def d(day: int) -> date:
    return date(2026, 3, day)


def apr(day: int) -> date:
    return date(2026, 4, day)


def test_anchor_series_window_carry_and_backfill():
    s = m.anchor_series([(d(5), 100.0), (d(10), 90.0)], start=d(1), end=apr(10))
    by = {p.day: p for p in s}
    assert len(s) == 41                                     # one point per day, start..end
    assert by[d(1)] == m.ScorePoint(d(1), 100.0, estimated=True)   # back-filled from first session
    assert by[d(4)].estimated and by[d(4)].value == 100.0
    assert by[d(5)] == m.ScorePoint(d(5), 100.0)
    assert by[d(12)].value == 100.0                         # best in window; 90 doesn't lower it
    assert by[apr(1)] == m.ScorePoint(apr(1), 100.0)        # 1 Apr window = 5 Mar..1 Apr
    assert by[apr(2)] == m.ScorePoint(apr(2), 90.0)         # 5 Mar left the window -> score falls
    assert by[apr(6)] == m.ScorePoint(apr(6), 90.0)         # 10 Mar still in the window
    assert by[apr(7)] == m.ScorePoint(apr(7), 90.0, stale=True)


def test_anchor_series_stale_after_window():
    s = m.anchor_series([(d(1), 100.0)], start=d(1), end=d(31))
    by = {p.day: p for p in s}
    assert not by[d(28)].stale and by[d(29)] == m.ScorePoint(d(29), 100.0, stale=True)
    assert by[d(31)].stale and by[d(31)].value == 100.0     # no cutoff


def test_anchor_series_is_linear_in_days_and_sessions():
    import time
    from datetime import timedelta
    start = date(2020, 1, 1)
    sessions = [(start + timedelta(days=i), 100.0 + i % 7) for i in range(3000)]
    t = time.perf_counter()
    s = m.anchor_series(sessions, start, start + timedelta(days=3099))
    assert time.perf_counter() - t < 0.2   # quadratic scan takes seconds here
    assert len(s) == 3100 and s[-1].stale


def test_anchor_series_start_after_window_emptied_carries_last_value():
    s = m.anchor_series([(d(1), 80.0), (d(2), 100.0)], start=apr(20), end=apr(21))
    assert s == [m.ScorePoint(apr(20), 100.0, stale=True), m.ScorePoint(apr(21), 100.0, stale=True)]


def test_anchor_series_no_data_is_empty():
    assert m.anchor_series([], d(1), d(31)) == []
    assert m.anchor_series([(d(20), 50.0)], d(1), d(10)) == []   # first session after end


def test_muscle_series_mean_times_modifier_and_flags():
    a = [m.ScorePoint(d(1), 100.0), m.ScorePoint(d(2), 100.0, stale=True)]
    b = [m.ScorePoint(d(1), 60.0, estimated=True), m.ScorePoint(d(2), 80.0)]
    assert m.muscle_series([a, b], 0.5) == [m.ScorePoint(d(1), 40.0, estimated=True),
                                            m.ScorePoint(d(2), 45.0, stale=True)]
    assert m.muscle_series([a, []], 1.0) == a               # anchor with no data is ignored
    assert m.muscle_series([[], []], 1.0) == []


def test_rank_candidates_sessions_then_best_then_name():
    sessions = {"x": [(d(1), 50.0), (d(2), 50.0)], "y": [(d(1), 90.0)],
                "z": [(d(1), 90.0)], "w": [(d(3), 10.0), (d(4), 10.0)]}
    names = {"x": "Row", "y": "b Pull", "z": "A Pull", "w": "Apple"}
    assert m.rank_candidates(sessions, names) == ["x", "w", "z", "y"]


def test_my_scores_regions_overall_and_unknown_muscle():
    sets = [SetRecord("w1", "bench", d(1), 100, 5, 120.0, "standard"),
            SetRecord("w1", "row", d(1), 100, 5, 80.0, "standard"),
            SetRecord("w1", "squat", d(1), 100, 5, 200.0, "standard"),
            SetRecord("w1", "grip", d(1), 100, 5, 999.0, "standard"),
            SetRecord("w1", "bench", d(1), 200, 5, 500.0, "warmup")]      # not counting
    cfg = [m.MuscleConfig("Chest", ("bench",)), m.MuscleConfig("Back", ("row",), 2.0),
           m.MuscleConfig("Quads", ("squat",)), m.MuscleConfig("Forearms", ("grip",)),
           m.MuscleConfig("Abs", ())]
    out = m.my_scores(sets, cfg, d(1), d(3))
    assert set(out.muscles) == {"Chest", "Back", "Quads", "Forearms"}
    assert out.muscles["Chest"][0].value == 120.0
    assert out.regions["upper"][0].value == 140.0          # mean(120, 80*2)
    assert out.regions["lower"][0].value == 200.0
    assert "core" not in out.regions                       # no data -> left out
    assert out.regions["overall"][0].value == 170.0        # mean(upper, lower); Forearms ignored
    assert len(out.regions["overall"]) == 3


def test_my_scores_no_sets():
    assert m.my_scores([], [m.MuscleConfig("Chest", ("bench",))], d(1), d(3)) == m.MyScores({}, {})


def test_points_slices_to_range():
    s = [m.ScorePoint(d(i), float(i)) for i in range(1, 6)]
    assert m.points(s, m.DateRange(d(2), d(4))) == [(d(2), 2.0), (d(3), 3.0), (d(4), 4.0)]
    assert m.points(s, m.DateRange(None, d(1))) == [(d(1), 1.0)]
