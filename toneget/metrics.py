"""Pure training metrics: e1RM, plateaus, period totals, ranges, eras, frozen scores.

No I/O. Weights are lbs. Callers pass only non-deleted workouts.
"""

from __future__ import annotations

import calendar
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Literal

Period = Literal["week", "month"]

# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SetRecord:
    workout_id: str
    movement_id: str
    day: date
    weight: float | None
    reps: int | None
    tonal_1rm: float | None
    mode: str | None


@dataclass(frozen=True)
class WorkoutRecord:
    id: str
    day: date
    volume: float
    reps: int
    minutes: float
    workout_type: str | None = None
    sets: int = 0
    in_program: bool = False


@dataclass(frozen=True)
class MarkerRecord:
    date: date
    label: str
    is_baseline: bool
    starts_era: bool


# --------------------------------------------------------------------------
# e1RM and which sets count
# --------------------------------------------------------------------------

# Set modes that distort load (see docs/api-notes.md). Still count toward volume.
NON_STANDARD_MODES: frozenset[str] = frozenset({"warmup", "eccentric", "chains", "dropset", "iso"})


def estimate_1rm(weight: float | None, reps: int | None, tonal_1rm: float | None) -> float | None:
    if tonal_1rm is not None and tonal_1rm > 0:
        return float(tonal_1rm)
    if weight is not None and weight > 0 and reps is not None and 1 <= reps <= 12:
        return weight * (1 + reps / 30)
    return None


def counts_for_strength(s: SetRecord) -> bool:
    return (s.weight is not None and s.weight > 0
            and s.reps is not None and s.reps >= 1
            and s.mode not in NON_STANDARD_MODES)


def set_e1rm(s: SetRecord) -> float | None:
    return estimate_1rm(s.weight, s.reps, s.tonal_1rm) if counts_for_strength(s) else None


def session_bests(sets: Iterable[SetRecord]) -> dict[str, list[tuple[date, float]]]:
    """Per movement: best e1RM per workout, sorted by date. Counting sets only."""
    best: dict[tuple[str, str], tuple[date, float]] = {}
    for s in sets:
        e = set_e1rm(s)
        if e is None:
            continue
        key = (s.movement_id, s.workout_id)
        if key not in best or e > best[key][1]:
            best[key] = (s.day, e)
    out: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for (mid, _), point in best.items():
        out[mid].append(point)
    return {mid: sorted(points) for mid, points in out.items()}


def is_plateau(sessions: list[tuple[date, float]], today: date, weeks: int = 4,
               min_sessions: int = 3, threshold: float = 0.01) -> bool:
    window_start = today - timedelta(weeks=weeks)
    recent = [v for d, v in sessions if d > window_start]
    prior = [v for d, v in sessions if d <= window_start]
    if len(recent) < min_sessions or not prior:
        return False
    return max(recent) < max(prior) * (1 + threshold)


def peak_lifts(sets: Iterable[SetRecord], top: int = 6) -> list[tuple[str, float, float]]:
    """(movement_id, best load, best e1RM), counting sets only, by best load desc."""
    load: dict[str, float] = {}
    e1: dict[str, float] = {}
    for s in sets:
        e = set_e1rm(s)
        if e is None:
            continue
        load[s.movement_id] = max(load.get(s.movement_id, 0.0), s.weight)
        e1[s.movement_id] = max(e1.get(s.movement_id, 0.0), e)
    rows = [(mid, load[mid], e1[mid]) for mid in load]
    rows.sort(key=lambda r: (-r[1], -r[2], r[0]))
    return rows[:top]


# --------------------------------------------------------------------------
# Period totals
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PeriodTotal:
    period_start: date
    volume: float
    reps: int
    workouts: int
    minutes: float
    sets: int = 0


def period_start(d: date, period: Period) -> date:
    if period == "month":
        return d.replace(day=1)
    return d - timedelta(days=d.weekday())


def _next_period(d: date, period: Period) -> date:
    if period == "month":
        return date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return d + timedelta(days=7)


def period_starts(first: date, last: date, period: Period) -> list[date]:
    out, p = [], period_start(first, period)
    end = period_start(last, period)
    while p <= end:
        out.append(p)
        p = _next_period(p, period)
    return out


def period_totals(workouts: Iterable[WorkoutRecord], period: Period) -> list[PeriodTotal]:
    ws = list(workouts)
    if not ws:
        return []
    acc: dict[date, list] = defaultdict(lambda: [0.0, 0, 0, 0.0, 0])
    for w in ws:
        a = acc[period_start(w.day, period)]
        a[0] += w.volume or 0
        a[1] += w.reps or 0
        a[2] += 1
        a[3] += w.minutes or 0
        a[4] += w.sets or 0
    days = [w.day for w in ws]
    return [PeriodTotal(p, *acc[p]) if p in acc else PeriodTotal(p, 0.0, 0, 0, 0.0, 0)
            for p in period_starts(min(days), max(days), period)]


GROUPS: tuple[str, ...] = ("coach", "free", "custom", "other")
GROUP_LABELS = {"coach": "Coach programs", "free": "Free lift", "custom": "Custom", "other": "Other"}

# workoutType -> group (owner-confirmed, docs/api-notes.md). "Linear" depends on
# whether the workout is part of a program, see workout_group().
WORKOUT_TYPE_GROUPS: dict[str, str] = {
    "Custom": "custom",
    "DailyLift": "other",
}


def workout_group(workout_type: str | None, in_program: bool) -> str:
    if workout_type == "Linear":
        return "coach" if in_program else "other"
    if workout_type in WORKOUT_TYPE_GROUPS:
        return WORKOUT_TYPE_GROUPS[workout_type]
    if workout_type and "free" in workout_type.lower():
        return "free"
    return "other"


def period_totals_by_group(workouts: Iterable[WorkoutRecord], period: Period
                           ) -> list[tuple[date, dict[str, float]]]:
    ws = list(workouts)
    if not ws:
        return []
    acc: dict[date, dict[str, float]] = defaultdict(lambda: {g: 0 for g in GROUPS})
    for w in ws:
        acc[period_start(w.day, period)][workout_group(w.workout_type, w.in_program)] += w.volume or 0
    days = [w.day for w in ws]
    return [(p, dict(acc[p]) if p in acc else {g: 0 for g in GROUPS})
            for p in period_starts(min(days), max(days), period)]


# --------------------------------------------------------------------------
# Date ranges
# --------------------------------------------------------------------------

RANGE_PRESETS = ("baseline", "4w", "3m", "6m", "1y", "all", "custom")
RANGE_LABELS = {"baseline": "Since baseline", "4w": "Last 4 weeks", "3m": "3 months",
                "6m": "6 months", "1y": "1 year", "all": "All time", "custom": "Custom"}


@dataclass(frozen=True)
class DateRange:
    start: date | None  # None = all time
    end: date
    preset: str = "baseline"

    def contains(self, d: date) -> bool:
        return (self.start is None or d >= self.start) and d <= self.end


def _minus_months(d: date, months: int) -> date:
    y, mth = divmod(d.year * 12 + d.month - 1 - months, 12)
    mth += 1
    return date(y, mth, min(d.day, calendar.monthrange(y, mth)[1]))


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except (ValueError, TypeError):
        return None


def resolve_range(preset: str | None, start: str | None, end: str | None,
                  baseline: date | None, today: date) -> DateRange:
    if preset not in RANGE_PRESETS:
        preset = "baseline"
    if preset == "baseline":
        return DateRange(baseline, today, preset)
    if preset == "4w":
        return DateRange(today - timedelta(days=28), today, preset)
    if preset in ("3m", "6m"):
        return DateRange(_minus_months(today, int(preset[0])), today, preset)
    if preset == "1y":
        return DateRange(_minus_months(today, 12), today, preset)
    if preset == "all":
        return DateRange(None, today, preset)
    s, e = _parse_date(start), _parse_date(end) or today
    if s is not None and s > e:
        s, e = e, s
    return DateRange(s, e, "custom")


# --------------------------------------------------------------------------
# Range change
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RangeChange:
    start: float
    end: float
    pct: float | None


def range_change(values: list[tuple[date, float]]) -> RangeChange | None:
    vals = sorted((d, v) for d, v in values if v is not None)
    if not vals:
        return None
    first, last = vals[0][1], vals[-1][1]
    pct = None if not first else (last - first) / first * 100
    return RangeChange(first, last, pct)


# --------------------------------------------------------------------------
# Eras
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Era:
    label: str
    start: date
    end: date


@dataclass(frozen=True)
class EraSummary:
    era: Era
    workouts: int
    volume: float
    overall_start: float | None
    overall_end: float | None


def build_eras(markers: list[MarkerRecord], today: date) -> list[Era]:
    starts = sorted((mk for mk in markers if mk.starts_era), key=lambda mk: mk.date)
    eras = []
    for i, mk in enumerate(starts):
        end = starts[i + 1].date - timedelta(days=1) if i + 1 < len(starts) else max(today, mk.date)
        eras.append(Era(mk.label, mk.date, max(end, mk.date)))
    return eras


def _as_of(history: list[tuple[date, float]], d: date) -> float | None:
    """Last value on or before d (history sorted ascending)."""
    val = None
    for hd, v in history:
        if hd > d:
            break
        val = v
    return val


def summarize_eras(eras: list[Era], workouts: Iterable[WorkoutRecord],
                   strength_history: list[tuple[date, float]]) -> list[EraSummary]:
    ws = list(workouts)
    hist = sorted(strength_history)
    out = []
    for era in eras:
        inside = [w for w in ws if era.start <= w.day <= era.end]
        start = _as_of(hist, era.start)
        if start is None:
            first_in = [v for d, v in hist if era.start <= d <= era.end]
            start = first_in[0] if first_in else None
        end = _as_of(hist, era.end)
        out.append(EraSummary(era, len(inside), sum(w.volume or 0 for w in inside), start, end))
    return out


# --------------------------------------------------------------------------
# Insights (Overview cards)
# --------------------------------------------------------------------------

INSIGHT_TOP = 3  # headline + two runners-up
INSIGHT_MIN_PCT = 1.0  # smaller changes are noise (and would display as "+0%"); same 1% as plateaus


def _plural(n: float | int, unit: str) -> str:
    text = f"{n:g}" if isinstance(n, int) else f"{n:.1f}".removesuffix(".0")
    return f"{text} {unit}" if text == "1" else f"{text} {unit}s"


def span_label(first: date, end: date) -> str:
    """'12 Days', '3 Months', '1.4 Years' for the inclusive span first..end."""
    days = (end - first).days + 1
    if days >= 365:
        return _plural(days / 365.25, "Year")
    if days >= 30:
        return _plural(round(days / 30.44), "Month")
    return _plural(max(days, 1), "Day")


def lift_gains(bests: dict[str, list[tuple[date, float]]]) -> list[tuple[str, float]]:
    """Biggest % rise from first to latest session best (lifts with >= 2 sessions)."""
    rows = [(mid, (ss[-1][1] - ss[0][1]) / ss[0][1] * 100)
            for mid, ss in bests.items() if len(ss) >= 2 and ss[0][1] > 0]
    rows = [r for r in rows if r[1] >= INSIGHT_MIN_PCT]
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows[:INSIGHT_TOP]


def lift_slips(bests: dict[str, list[tuple[date, float]]]) -> list[tuple[str, float]]:
    """Lifts whose latest session best is below their peak: % below peak, biggest first."""
    rows = []
    for mid, ss in bests.items():
        if len(ss) < 2:
            continue
        peak = max(v for _, v in ss)
        pct = (peak - ss[-1][1]) / peak * 100 if peak > 0 else 0.0
        if pct >= INSIGHT_MIN_PCT:
            rows.append((mid, pct))
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows[:INSIGHT_TOP]


def recent_prs(bests: dict[str, list[tuple[date, float]]], today: date,
               days: int = 30) -> list[tuple[str, date, float]]:
    """Sessions in (today-days, today] that beat every earlier session of that lift. Newest first."""
    window_start = today - timedelta(days=days)
    out = []
    for mid, ss in bests.items():
        best = None
        for d, v in ss:
            if best is not None and v > best and window_start < d <= today:
                out.append((mid, d, v))
            best = v if best is None else max(best, v)
    out.sort(key=lambda r: (r[1], r[2]), reverse=True)
    return out


def weakest_muscles(scores: dict[str, float]) -> list[tuple[str, float, float]]:
    """(muscle, score, % of strongest), weakest first; needs >= 2 muscles."""
    if len(scores) < 2:
        return []
    top = max(scores.values())
    if top <= 0:
        return []
    rows = sorted(scores.items(), key=lambda kv: (kv[1], kv[0]))
    return [(name, score, score / top * 100) for name, score in rows[:INSIGHT_TOP]]


def month_volumes(workouts: Iterable[WorkoutRecord], today: date) -> tuple[float, float]:
    """(volume this calendar month to date, volume in the previous calendar month)."""
    this_start = today.replace(day=1)
    prev_start = (this_start - timedelta(days=1)).replace(day=1)
    this = prev = 0.0
    for w in workouts:
        if this_start <= w.day <= today:
            this += w.volume or 0
        elif prev_start <= w.day < this_start:
            prev += w.volume or 0
    return this, prev


def daily_minutes(workouts: Iterable[WorkoutRecord], today: date,
                  days: int = 30) -> tuple[float, float | None]:
    """(minutes per calendar day over (today-days, today], mean session minutes)."""
    start = today - timedelta(days=days)
    mins = [w.minutes or 0 for w in workouts if start < w.day <= today]
    return sum(mins) / days, (sum(mins) / len(mins) if mins else None)


# --------------------------------------------------------------------------
# Frozen scores, imbalance
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class FrozenScore:
    name: str
    value: float
    since: date
    days: int


def frozen_regions(history: dict[str, list[tuple[date, float]]], today: date,
                   min_days: int = 60) -> list[FrozenScore]:
    out = []
    for name, points in history.items():
        pts = sorted((d, v) for d, v in points if v is not None)
        if not pts:
            continue
        value = pts[-1][1]
        since = pts[-1][0]
        for d, v in reversed(pts):
            if v != value:
                break
            since = d
        days = (today - since).days
        if days >= min_days:
            out.append(FrozenScore(name, value, since, days))
    return out


def frozen_muscles(muscles: list[tuple[str, float, date]], workout_days: list[date], today: date,
                   min_days: int = 60) -> list[FrozenScore]:
    out = []
    for name, score, updated in muscles:
        if updated is None:
            continue
        days = (today - updated).days
        if days >= min_days and any(d > updated for d in workout_days):
            out.append(FrozenScore(name, score, updated, days))
    return out


def imbalance(scores: dict[str, float]) -> tuple[str, str, float] | None:
    vals = {k: v for k, v in scores.items() if v is not None}
    if len(vals) < 2:
        return None
    hi = max(vals, key=vals.get)
    lo = min(vals, key=vals.get)
    if not vals[lo]:
        return None
    return hi, lo, vals[hi] / vals[lo]


# --------------------------------------------------------------------------
# My strength score (docs/superpowers/specs/2026-11-18-my-strength-score-design.md)
# --------------------------------------------------------------------------

SCORE_WINDOW_DAYS = 28
MODIFIER_MIN, MODIFIER_MAX = 0.10, 5.00

MUSCLE_REGIONS: dict[str, str] = {
    "Back": "upper", "Chest": "upper", "Shoulders": "upper", "Biceps": "upper", "Triceps": "upper",
    "Quads": "lower", "Glutes": "lower", "Hamstrings": "lower", "Calves": "lower",
    "Abs": "core", "Obliques": "core",
}
SCORE_REGIONS: tuple[str, ...] = ("upper", "lower", "core")


@dataclass(frozen=True)
class ScorePoint:
    day: date
    value: float
    stale: bool = False      # no anchor session in the window; value carried forward
    estimated: bool = False  # before the anchor's first session; first value back-filled


@dataclass(frozen=True)
class MuscleConfig:
    muscle: str
    anchors: tuple[str, ...]  # 0-2 movement ids
    modifier: float = 1.0


@dataclass(frozen=True)
class MyScores:
    muscles: dict[str, list[ScorePoint]]  # only muscles with data
    regions: dict[str, list[ScorePoint]]  # "upper"/"lower"/"core"/"overall", only with data


def rank_candidates(sessions: dict[str, list[tuple[date, float]]], names: dict[str, str]) -> list[str]:
    """Most sessions first, then higher best e1RM, then name (case-insensitive)."""
    return sorted(sessions, key=lambda mid: (-len(sessions[mid]),
                                             -max((v for _, v in sessions[mid]), default=0.0),
                                             names.get(mid, mid).lower(), mid))


def anchor_series(sessions: list[tuple[date, float]], start: date, end: date,
                  window_days: int = SCORE_WINDOW_DAYS) -> list[ScorePoint]:
    """One point per day from start to end: best value in the trailing window,
    else the previous value (stale), else the first session's value (estimated)."""
    day_max: dict[date, float] = {}
    for sd, v in sessions:
        if sd <= end:
            day_max[sd] = max(v, day_max.get(sd, v))
    if not day_max or start > end:
        return []
    days = sorted(day_max)
    first_day = days[0]
    span = timedelta(days=window_days - 1)

    def window_best_scan(d: date) -> float:
        return max(day_max[sd] for sd in days if d - span <= sd <= d)

    # Sliding-window max over session days: a deque of days with decreasing values.
    window: deque[date] = deque()
    i = 0  # next session day not yet pushed
    out: list[ScorePoint] = []
    carried: float | None = None
    d = start
    while d <= end:
        while i < len(days) and days[i] <= d:
            while window and day_max[window[-1]] <= day_max[days[i]]:
                window.pop()
            window.append(days[i])
            i += 1
        while window and window[0] < d - span:
            window.popleft()
        if window:
            carried = day_max[window[0]]
            out.append(ScorePoint(d, carried))
        elif d > first_day:
            # Nothing in the window: carry the previous day's value. If the series
            # starts after the window emptied, that is the value on the last day
            # that had one (last session + window).
            if carried is None:
                carried = window_best_scan(days[i - 1] + span)
            out.append(ScorePoint(d, carried, stale=True))
        else:
            out.append(ScorePoint(d, day_max[first_day], estimated=True))
        d += timedelta(days=1)
    return out


def _combine(series: list[list[ScorePoint]], scale: float = 1.0) -> list[ScorePoint]:
    by_day: dict[date, list[ScorePoint]] = defaultdict(list)
    for s in series:
        for p in s:
            by_day[p.day].append(p)
    return [ScorePoint(day, sum(p.value for p in ps) / len(ps) * scale,
                       stale=any(p.stale for p in ps), estimated=any(p.estimated for p in ps))
            for day, ps in sorted(by_day.items())]


def muscle_series(per_anchor: list[list[ScorePoint]], modifier: float) -> list[ScorePoint]:
    """Mean of the anchors that have data, times the modifier. Flags are OR'd."""
    return _combine([s for s in per_anchor if s], modifier)


def mean_series(series: list[list[ScorePoint]]) -> list[ScorePoint]:
    """Per day, the mean over the series that have that day. Flags are OR'd."""
    return _combine([s for s in series if s])


def my_scores(sets: Iterable[SetRecord], configs: list[MuscleConfig], start: date, end: date) -> MyScores:
    bests = session_bests(sets)
    muscles: dict[str, list[ScorePoint]] = {}
    for cfg in configs:
        s = muscle_series([anchor_series(bests.get(a, []), start, end) for a in cfg.anchors], cfg.modifier)
        if s:
            muscles[cfg.muscle] = s
    regions: dict[str, list[ScorePoint]] = {}
    for region in SCORE_REGIONS:
        s = mean_series([pts for name, pts in muscles.items() if MUSCLE_REGIONS.get(name) == region])
        if s:
            regions[region] = s
    if regions:
        regions["overall"] = mean_series(list(regions.values()))
    return MyScores(muscles, regions)


def points(series: list[ScorePoint], rng: DateRange) -> list[tuple[date, float]]:
    return [(p.day, p.value) for p in series if rng.contains(p.day)]
