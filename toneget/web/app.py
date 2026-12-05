"""ToneGet web app. LAN-only, no login; read-only toward Tonal.

Its only writes are markers, per-movement preferences, bodyweight and my-score
reference overrides. It never loads credentials (no .env, no credentials.env)
and never calls the Tonal API.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse

from flask import Flask, abort, g, redirect, render_template, request, send_from_directory
from markupsafe import Markup

from .. import config, db, queries
from .. import metrics as m
from . import chartdata

OVERLAYS = ("markers", "eras", "both")
SCORES = ("tonal", "mine")  # whose strength score Overview/Muscles show
SYNC_STALE_AFTER = timedelta(hours=36)
NAV = [("Overview", "/"), ("Lifts", "/lifts"), ("Muscles", "/muscles"),
       ("Workouts", "/workouts"), ("Markers", "/markers")]

# The UI's styles, scripts, font and logo come from the repo's design-system/ folder,
# served at /ds/. Only the runtime files are exposed, not the docs or previews.
DESIGN_SYSTEM_DIR = Path(__file__).resolve().parents[2] / "design-system"
DESIGN_SYSTEM_FILES = ("tokens.css", "components/bundle.css", "components/bundle.js")
DESIGN_SYSTEM_DIRS = ("fonts/", "assets/", "licenses/")


def create_app(db_path: Path | None = None, today: date | None = None) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = Path(db_path) if db_path else config.db_path()
    app.config["TODAY"] = today

    # ------------------------------------------------------------------ infra
    def conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def _close(_exc):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    def today_() -> date:
        return app.config["TODAY"] or date.today()

    def range_for_request() -> m.DateRange:
        rng = m.resolve_range(request.args.get("range"), request.args.get("start"),
                              request.args.get("end"), queries.latest_baseline(conn(), today_()), today_())
        return queries.clamp(conn(), rng)

    def overlay_for_request() -> str:
        v = request.args.get("overlay")
        return v if v in OVERLAYS else "both"

    def score_for_request() -> str:
        v = request.args.get("score")
        return v if v in SCORES else "tonal"

    def keep_params(rng: m.DateRange, overlay: str, score: str = "tonal") -> dict:
        p = {"range": rng.preset}
        if rng.preset == "custom":
            if rng.start:
                p["start"] = rng.start.isoformat()
            p["end"] = rng.end.isoformat()
        if overlay != "both":
            p["overlay"] = overlay
        if score != "tonal":
            p["score"] = score
        return p

    def link(path: str, **extra) -> str:
        """URL for `path` keeping the current range/overlay (+ extra params; None drops)."""
        params = dict(g.keep)
        for k, v in extra.items():
            if v is None:
                params.pop(k, None)
            else:
                params[k] = v
        return f"{path}?{urlencode(params)}" if params else path

    def sync_status() -> dict:
        last = db.last_successful_sync(conn())
        latest = conn().execute("SELECT status, error, started_at FROM sync_runs ORDER BY id DESC LIMIT 1").fetchone()
        now = datetime.now(timezone.utc)
        status = {"last": last, "stale": last is None or now - last > SYNC_STALE_AFTER,
                  "failed": latest is not None and latest["status"] == "failed",
                  "error": latest["error"] if latest is not None else None}
        if last is None:
            status["text"] = "No successful sync yet"
            status["short"] = "Never synced"
        else:
            age = now - last
            hours = age.total_seconds() / 3600
            ago = f"{hours:.0f} h ago" if hours < 48 else f"{age.days} days ago"
            status["text"] = f"Last sync {last.astimezone():%Y-%m-%d %H:%M} ({ago})"
            status["short"] = ("Synced just now" if hours < 1 else f"Synced {hours:.0f}h ago" if hours < 48
                               else f"Synced {age.days} days ago")
        # Top-bar pill colour: failed beats never beats stale beats ok.
        status["state"] = ("failed" if status["failed"] else "never" if last is None
                           else "stale" if status["stale"] else "ok")
        return status

    @app.before_request
    def _same_origin_posts():
        # No login on the LAN, so refuse form posts that a browser marks as
        # coming from another site (basic CSRF protection).
        if request.method == "POST":
            origin = request.headers.get("Origin")
            # "null" comes from sandboxed iframes and similar opaque origins: refuse it too.
            if origin and (origin == "null" or urlparse(origin).netloc != request.host):
                abort(403)

    @app.before_request
    def _request_context():
        if request.endpoint in ("static", "design_system"):
            return  # CSS/JS need no range, overlay or database
        g.rng = range_for_request()
        g.overlay = overlay_for_request()
        g.score = score_for_request()
        g.keep = keep_params(g.rng, g.overlay, g.score)
        g.today = today_()
        g.data_start = db.data_start(conn())

    @app.context_processor
    def _inject():
        if "rng" not in g:
            return {}
        c = conn()
        sex = db.sex(c)
        saved_bw = db.bodyweight_lbs(c)
        return {"rng": g.rng, "overlay": g.overlay, "score": g.score, "today": g.today, "link": link,
                "nav": NAV, "data_start": g.data_start,
                "sync": sync_status(), "range_presets": m.RANGE_PRESETS,
                "range_labels": m.RANGE_LABELS, "overlays": OVERLAYS,
                "sex": sex, "bodyweight": m.effective_bodyweight(saved_bw, sex),
                "bodyweight_is_default": saved_bw is None,
                "extra_params": {k: v for k, v in request.args.items()
                                 if k not in ("range", "start", "end", "overlay", "score", "page")}}

    @app.get("/ds/<path:filename>")
    def design_system(filename):
        if ".." in filename.split("/") or (
                filename not in DESIGN_SYSTEM_FILES and not filename.startswith(DESIGN_SYSTEM_DIRS)):
            abort(404)
        return send_from_directory(DESIGN_SYSTEM_DIR, filename)  # rejects ../ escapes

    # ---------------------------------------------------------------- filters
    @app.template_filter("num")
    def _num(v, digits=0):
        return "–" if v is None else f"{v:,.{digits}f}"

    @app.template_filter("load")
    def _load(v):
        """A set's weight: 21.0 -> '21', 22.5 -> '22.5'."""
        return "–" if v is None else f"{v:,.1f}".removesuffix(".0")

    @app.template_filter("hm")
    def _hm(minutes):
        """21.4 -> '21m', 65 -> '1h 05m'."""
        if minutes is None:
            return "–"
        total = round(minutes)
        h, mins = divmod(total, 60)
        return f"{h}h {mins:02d}m" if h else f"{mins}m"

    @app.template_filter("compact")
    def _compact(v):
        if v is None:
            return "–"
        for div, suffix, digits in ((1e6, "M", 2), (1e3, "k", 1)):
            if abs(v) >= div:
                return f"{v / div:.{digits}f}".rstrip("0").rstrip(".") + suffix
        return f"{v:,.0f}"

    @app.template_filter("change")
    def _change(rc):
        if rc is None:
            return "no data in range"
        text = f"{rc.start:,.0f} → {rc.end:,.0f}"
        if rc.pct is not None:
            text += f" ({rc.pct:+.1f}%)"
        return text

    @app.template_filter("d")
    def _d(v, fmt="%d %b %Y"):
        return v.strftime(fmt) if v else "–"

    @app.template_filter("chartjson")
    def _chartjson(payload):
        # Safe inside <script type="application/json">: escape "<" so "</script>" can't appear.
        return Markup(json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c"))

    app.jinja_env.globals["group_labels"] = m.GROUP_LABELS

    # ------------------------------------------------------------- shared bits
    def x_bounds(rng: m.DateRange, *date_lists) -> tuple[date, date]:
        if rng.start:
            return rng.start, rng.end
        firsts = [min(ds) for ds in date_lists if ds]
        return (min(firsts) if firsts else rng.end - timedelta(days=30)), rng.end

    def plateau_sessions() -> dict[str, list[tuple[date, float]]]:
        """Session bests from the active baseline to today (spec §5).

        Plateau calls never depend on the displayed range, so pre-calibration
        data can't skew them and a short range can't hide them.
        """
        c = conn()
        rng = m.DateRange(queries.latest_baseline(c, g.today), g.today, "baseline")
        excluded = queries.excluded_movements(c)
        return m.session_bests(s for s in queries.load_sets(c, rng) if s.movement_id not in excluded)

    def eras_and_markers():
        markers = queries.load_markers(conn())
        return markers, m.build_eras(markers, g.today)

    def my_region_history(scores: m.MyScores, rng: m.DateRange) -> dict[str, list[tuple[date, float]]]:
        """My region series as (day, value) pairs in rng, rounded for display."""
        return {k: [(d, round(v, 1)) for d, v in m.points(scores.regions.get(k, []), rng)]
                for k in queries.REGIONS}

    # ----------------------------------------------------------------- routes
    @app.get("/")
    def overview():
        c = conn()
        rng = g.rng
        has_any = c.execute(
            "SELECT EXISTS(SELECT 1 FROM workouts WHERE deleted_at IS NULL)"
            " OR EXISTS(SELECT 1 FROM strength_history)").fetchone()[0] == 1
        workouts = queries.load_workouts(c, rng)
        sets = queries.load_sets(c, rng)
        everything = m.DateRange(None, g.today, "all")
        mine_empty = False
        if g.score == "mine":
            scores, _, _, _ = queries.load_my_scores(c, g.today)
            mine_empty = not scores.regions
            hist = my_region_history(scores, rng)
            full_hist = my_region_history(scores, everything)
        else:
            hist = queries.load_region_history(c, rng)
            full_hist = queries.load_region_history(c, everything)
        markers, eras = eras_and_markers()
        excluded = queries.excluded_movements(c)
        names = queries.movement_names(c)
        overlay = chartdata.overlays(markers, eras, g.overlay)

        xmin, xmax = x_bounds(rng, [w.day for w in workouts], [d for d, _ in hist["overall"]])
        frozen = [] if g.score == "mine" else m.frozen_regions(full_hist, g.today)
        strength = chartdata.strength_chart(hist, frozen, xmin, xmax, overlay)
        volume = chartdata.group_volume_chart(m.period_totals_by_group(workouts, "month"), xmin, xmax, overlay)

        period = request.args.get("period") if request.args.get("period") in ("week", "month") else "week"
        totals = m.period_totals(workouts, period)
        work = {
            "work-volume": chartdata.series_bar_chart("Volume", [(t.period_start, t.volume) for t in totals], period, unit_label="lbs"),
            "work-reps": chartdata.series_bar_chart("Reps", [(t.period_start, t.reps) for t in totals], period),
            "work-workouts": chartdata.series_bar_chart("Workouts", [(t.period_start, t.workouts) for t in totals], period),
            "work-minutes": chartdata.series_bar_chart("Minutes", [(t.period_start, round(t.minutes)) for t in totals], period, unit_label="min"),
        }

        strength_sets = [s for s in sets if s.movement_id not in excluded]
        plateaus = sorted(
            ({"id": mid, "name": names.get(mid, mid), "sessions": len(ss), "best": max(v for _, v in ss)}
             for mid, ss in plateau_sessions().items() if m.is_plateau(ss, g.today)),
            key=lambda p: p["name"].lower())

        all_workouts = queries.load_workouts(c, everything)
        era_cards = m.summarize_eras(eras, all_workouts, full_hist["overall"])

        # Insight cards (spec "Round 2"). Excluded lifts never count.
        def named(rows):
            return [{"id": r[0], "name": names.get(r[0], r[0]), **extra} for r, extra in rows]
        range_bests = m.session_bests(strength_sets)
        all_bests = m.session_bests(s for s in queries.load_sets(c, everything) if s.movement_id not in excluded)
        peak_sets = m.best_sets(strength_sets)
        peaks = [{"id": mid, "name": names.get(mid, mid), "e1rm": e1, "best": all_e1,
                  "pct": pct, "day": day, "weight": peak_sets[mid].weight, "reps": peak_sets[mid].reps}
                 for mid, e1, all_e1, pct, day in m.peak_lifts(range_bests, all_bests)]
        prs = m.recent_prs(all_bests, g.today)
        gains_rng = m.DateRange(g.today - timedelta(days=89), g.today, "custom")
        gains_bests = m.session_bests(
            s for s in queries.load_sets(c, gains_rng) if s.movement_id not in excluded)
        if g.score == "mine":
            muscle_hist = {k: [(p.day, p.value) for p in pts] for k, pts in scores.muscles.items()}
        else:
            muscle_hist = queries.load_muscle_snapshots(c, everything)
        this_month, last_month = m.month_volumes(all_workouts, g.today)
        per_day, per_session = m.daily_minutes(all_workouts, g.today)
        top_wo = m.top_workout(all_workouts, g.today)
        off_peak = m.muscles_off_peak(muscle_hist)
        insights = {
            "gains": named((r, {"pct": r[1]}) for r in m.lift_gains(gains_bests)),
            "slips": named((r, {"pct": r[1]}) for r in m.lift_slips(range_bests)),
            "prs": named((r, {"day": r[1], "e1rm": r[2]}) for r in prs[:m.INSIGHT_TOP]),
            "pr_count": len(prs),
            "weak": [{"name": n, "score": cur, "peak": peak, "pct": pct}
                     for n, cur, peak, pct in off_peak],
            "weak_has_history": any(pts for pts in muscle_hist.values()),
            "this_month": this_month, "last_month": last_month,
            "per_day": per_day, "per_session": per_session,
            "top_workout": ({"id": top_wo.id, "title": top_wo.title or m.GROUP_LABELS[
                                m.workout_group(top_wo.workout_type, top_wo.in_program)],
                            "volume": top_wo.volume, "day": top_wo.day}
                           if top_wo else None),
        }
        headline = None
        if workouts:
            span_start = workouts[0].day
            n_eras = sum(1 for e in eras if e.end >= span_start and e.start <= rng.end)
            headline = {"span": m.span_label(span_start, rng.end), "eras": n_eras}

        kpi = {
            "volume": sum(w.volume for w in workouts),
            "workouts": len(workouts),
            "first": workouts[0].day if workouts else None,
            "last": workouts[-1].day if workouts else None,
            "sets": sum(w.sets for w in workouts),
            "strength_sets": sum(1 for s in strength_sets if m.counts_for_strength(s)),
            "reps": sum(w.reps for w in workouts),
            "hours": sum(w.minutes for w in workouts) / 60,
            "overall": m.range_change(hist["overall"]),
            "upper": m.range_change(hist["upper"]),
            "lower": m.range_change(hist["lower"]),
        }
        return render_template(
            "overview.html", has_any=has_any, kpi=kpi, xmin=xmin, xmax=xmax,
            charts={"strength": strength, "volume": volume, **work}, work_ids=list(work),
            period=period, plateaus=plateaus, peaks=peaks, era_cards=era_cards, frozen=frozen,
            insights=insights, headline=headline,
            mine_empty=mine_empty, show_score_toggle=True)

    # ------------------------------------------------------------------ lifts
    LIFT_SORTS = {
        "name": (lambda r: r["name"].lower(), False),
        "sessions": (lambda r: r["sessions"], True),
        "best": (lambda r: r["best"] or 0, True),
        "change": (lambda r: r["pct"] if r["pct"] is not None else float("-inf"), True),
        "plateau": (lambda r: (r["plateau"], r["sessions"]), True),
    }

    def movement_exists(c, mid: str) -> bool:
        return c.execute("SELECT EXISTS(SELECT 1 FROM movements WHERE id=?)"
                         " OR EXISTS(SELECT 1 FROM sets WHERE movement_id=?)", (mid, mid)).fetchone()[0] == 1

    @app.get("/lifts")
    def lifts():
        c = conn()
        sets = queries.load_sets(c, g.rng)
        names = queries.movement_names(c)
        excluded = queries.excluded_movements(c)
        bests = m.session_bests(sets)
        plateau_bests = plateau_sessions()
        rows = []
        for mid in {s.movement_id for s in sets}:
            ss = bests.get(mid, [])
            first, last = (ss[0][1], ss[-1][1]) if ss else (None, None)
            multi = len(ss) >= 2
            rows.append({
                "id": mid, "name": names.get(mid, mid), "sessions": len(ss),
                "best": max(v for _, v in ss) if ss else None,
                "change": (last - first) if multi else None,
                "pct": ((last - first) / first * 100) if multi and first else None,
                "plateau": m.is_plateau(plateau_bests.get(mid, []), g.today),
                "excluded": mid in excluded,
            })
        sort = request.args.get("sort") if request.args.get("sort") in LIFT_SORTS else "sessions"
        key, desc = LIFT_SORTS[sort]
        rows.sort(key=lambda r: r["name"].lower())
        rows.sort(key=key, reverse=desc)
        return render_template("lifts.html", rows=[r for r in rows if not r["excluded"]],
                               excluded_rows=[r for r in rows if r["excluded"]], sort=sort)

    @app.get("/lifts/<movement_id>")
    def lift_detail(movement_id):
        c = conn()
        if not movement_exists(c, movement_id):
            abort(404)
        sets = [s for s in queries.load_sets(c, g.rng) if s.movement_id == movement_id]
        best_by_workout: dict[str, tuple[float, m.SetRecord]] = {}
        for s in sets:
            e = m.set_e1rm(s)
            if e is not None and (s.workout_id not in best_by_workout or e > best_by_workout[s.workout_id][0]):
                best_by_workout[s.workout_id] = (e, s)
        sessions = sorted(((s.day, e, s) for e, s in best_by_workout.values()), key=lambda t: t[0])
        running, best_so_far = [], None
        for d, e, _ in sessions:
            best_so_far = e if best_so_far is None else max(best_so_far, e)
            running.append((d, best_so_far))
        markers, eras = eras_and_markers()
        xmin, xmax = x_bounds(g.rng, [d for d, _, _ in sessions])
        chart = chartdata.line_chart(
            [{"label": "Session best", "color": "upper", "points": True,
              "data": [{"x": chartdata.iso(d), "y": round(e, 1)} for d, e, _ in sessions]},
             {"label": "Running best", "color": "overall", "step": True,
              "data": [{"x": chartdata.iso(d), "y": round(v, 1)} for d, v in running]}],
            xmin, xmax, chartdata.overlays(markers, eras, g.overlay), y_label="lbs")
        row = c.execute("SELECT * FROM movements WHERE id=?", (movement_id,)).fetchone()
        excluded = bool(row and row["excluded_from_strength"])
        ss = [(d, e) for d, e, _ in sessions]
        return render_template(
            "lift_detail.html", movement_id=movement_id, name=queries.movement_name(c, movement_id),
            api_name=row["name"] if row else None, override=row["name_override"] if row else None,
            muscle_group=row["muscle_group"] if row else None, excluded=excluded,
            sessions=list(reversed(sessions)), chart=chart, total_sets=len(sets),
            plateau=m.is_plateau(plateau_sessions().get(movement_id, []), g.today),
            change=m.range_change(ss))

    @app.post("/lifts/<movement_id>/prefs")
    def lift_prefs(movement_id):
        c = conn()
        if not movement_exists(c, movement_id):
            abort(404)
        override = (request.form.get("name_override") or "").strip()[:80] or None
        db.set_movement_prefs(c, movement_id, override, request.form.get("excluded") == "on")
        return redirect(link(f"/lifts/{movement_id}"))

    # ---------------------------------------------------------------- muscles
    REGION_KEYS = {"Upper Body": "upper", "Lower Body": "lower", "Core": "core", "Overall": "overall"}

    REGION_NAMES = {"upper": "Upper Body", "lower": "Lower Body", "core": "Core"}

    def split_estimated(name: str, color: str, pts: list[m.ScorePoint]) -> list[dict]:
        """Dashed 'estimated' lead-in plus a solid measured line, sharing the boundary day."""
        def data(ps):
            return [{"x": chartdata.iso(p.day), "y": round(p.value, 1)} for p in ps]
        est = [p for p in pts if p.estimated]
        measured = [p for p in pts if not p.estimated]
        out = []
        if est:
            out.append({"label": f"{name} (estimated)", "color": color, "dash": True,
                        "data": data(est + measured[:1])})
        if measured:
            out.append({"label": name, "color": color, "data": data(measured)})
        return out

    def _fmt_vs_median(pct: float) -> str:
        if pct < 0:
            return f"−{abs(pct) * 100:.0f}% vs median"
        if pct > 0:
            return f"+{pct * 100:.0f}% vs median"
        return "0% vs median"

    def muscles_mine():
        c = conn()
        scores, settings, bw, _bw_default = queries.load_my_scores(c, g.today)
        markers, eras = eras_and_markers()
        overlay = chartdata.overlays(markers, eras, g.overlay)
        hist = my_region_history(scores, g.rng)
        xmin, xmax = x_bounds(g.rng, [d for d, _ in hist["overall"]])
        regions_chart = chartdata.strength_chart(hist, [], xmin, xmax, overlay)

        # Prefer the last point in the selected range; if the muscle has history
        # but none in range, fall back to the full-series latest (spec).
        latest_scores: dict[str, float | None] = {}
        rows = []
        for s in settings:
            full = scores.muscles.get(s.muscle, [])
            in_range = [p for p in full if g.rng.contains(p.day)]
            last = in_range[-1] if in_range else (full[-1] if full else None)
            latest_scores[s.muscle] = last.value if last else None
            rows.append({
                "name": s.muscle,
                "score": last.value if last else None,
                "region": REGION_NAMES.get(s.region, "No region"),
                "key": s.region or "other",
                "change": m.range_change([(p.day, p.value) for p in in_range]),
                "test_lift": s.test_lift_name,
                "stale": bool(last and last.stale),
                "frozen": None,
                "vs_median": None,
                "lagging": False,
            })
        bal = m.balance_vs_median(latest_scores)
        for r in rows:
            if r["name"] in bal:
                pct, lagging = bal[r["name"]]
                r["vs_median"] = _fmt_vs_median(pct)
                r["lagging"] = lagging
        rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), r["name"]))
        top = max((r["score"] or 0 for r in rows), default=0) or 1
        for r in rows:
            r["pct"] = (r["score"] or 0) / top * 100

        trends = []
        for i, name in enumerate(sorted(scores.muscles)):
            pts = [p for p in scores.muscles[name] if g.rng.contains(p.day)]
            if len(pts) >= 2:
                region = m.MUSCLE_REGIONS.get(name, "overall")
                trends.append((f"muscle-{i}", name, chartdata.line_chart(
                    split_estimated(name, region, pts), pts[0].day, max(pts[-1].day, g.rng.end), overlay)))

        has_scores = bool(scores.muscles)
        counting = any(
            m.counts_for_strength(s)
            for s in queries.load_sets(c, m.DateRange(None, date.max, "all")))
        has_any = has_scores or counting
        return render_template(
            "muscles.html", has_any=has_any, regions_chart=regions_chart,
            ranked=rows, imbalance=None, trends=trends,
            snapshot_date=None, settings=settings,
            need_bodyweight=False, show_score_toggle=True,
        )

    @app.get("/muscles")
    def muscles():
        if g.score == "mine":
            return muscles_mine()
        c = conn()
        everything = m.DateRange(None, g.today, "all")
        hist = queries.load_region_history(c, g.rng)
        full_hist = queries.load_region_history(c, everything)
        markers, eras = eras_and_markers()
        overlay = chartdata.overlays(markers, eras, g.overlay)
        xmin, xmax = x_bounds(g.rng, [d for d, _ in hist["overall"]])
        regions_chart = chartdata.strength_chart(hist, m.frozen_regions(full_hist, g.today), xmin, xmax, overlay)

        latest = queries.latest_muscle_scores(c)
        workout_days = [w.day for w in queries.load_workouts(c, everything)]
        frozen = {f.name: f for f in m.frozen_muscles(
            [(r["muscle"], r["score"], queries.local_day(r["updated_at"])) for r in latest],
            workout_days, g.today)}
        top = max((r["score"] or 0 for r in latest), default=0) or 1
        ranked = [{"name": r["muscle"], "score": r["score"], "region": r["region"],
                   "key": REGION_KEYS.get(r["region"], "other"), "pct": (r["score"] or 0) / top * 100,
                   "frozen": frozen.get(r["muscle"])} for r in latest]
        imb = m.imbalance({r["muscle"]: r["score"] for r in latest})

        trends = []
        for i, (name, pts) in enumerate(sorted(queries.load_muscle_snapshots(c, g.rng).items())):
            if len(pts) >= 2:
                region = next((r["key"] for r in ranked if r["name"] == name), "overall")
                trends.append((f"muscle-{i}", name, chartdata.line_chart(
                    [{"label": name, "color": region, "data": [{"x": chartdata.iso(d), "y": v} for d, v in pts]}],
                    pts[0][0], max(pts[-1][0], g.rng.end), overlay)))
        has_any = bool(latest) or any(full_hist.values())
        return render_template("muscles.html", has_any=has_any, regions_chart=regions_chart,
                               ranked=ranked, imbalance=imb, trends=trends,
                               snapshot_date=latest[0]["snapshot_date"] if latest else None,
                               need_bodyweight=False, settings=None,
                               show_score_toggle=True)

    @app.post("/settings/bodyweight")
    def save_bodyweight():
        c = conn()
        sex = (request.form.get("sex") or "").strip()
        if sex not in ("male", "female"):
            abort(400, "sex must be male or female")
        raw = (request.form.get("bodyweight") or "").strip()
        try:
            lbs = float(raw)
        except ValueError:
            abort(400, "bodyweight must be a number")
        if not (m.BODYWEIGHT_MIN <= lbs <= m.BODYWEIGHT_MAX) or lbs != lbs:  # nan
            abort(400, f"bodyweight must be between {m.BODYWEIGHT_MIN:.0f} and {m.BODYWEIGHT_MAX:.0f} lbs")
        db.set_sex(c, sex)
        db.set_bodyweight_lbs(c, lbs)
        ref = request.headers.get("Referer")
        if ref:
            parsed = urlparse(ref)
            if parsed.netloc == request.host and parsed.path.startswith("/") and not parsed.path.startswith("//"):
                return redirect(parsed.path + (("?" + parsed.query) if parsed.query else ""))
        return redirect(link("/"))

    @app.post("/settings/my-score")
    def save_my_score():
        c = conn()
        setting = next((s for s in queries.score_settings(c) if s.muscle == request.form.get("muscle")), None)
        if setting is None:
            abort(404)
        if request.form.get("clear"):
            db.clear_score_ref_override(c, setting.muscle)
            return redirect(link("/muscles"))
        note = (request.form.get("note") or "").strip()
        if not note:
            abort(400, "note is required when saving a reference override")
        try:
            reference_lbs = float(request.form.get("reference_lbs", ""))
        except ValueError:
            abort(400, "reference_lbs must be a number")
        if not (reference_lbs > 0) or reference_lbs != reference_lbs:
            abort(400, "reference_lbs must be greater than 0")
        db.save_score_ref_override(c, setting.muscle, reference_lbs, note)
        return redirect(link("/muscles"))

    # --------------------------------------------------------------- workouts
    @app.get("/workouts")
    def workouts():
        c = conn()
        sort = request.args.get("sort") if request.args.get("sort") in queries.WORKOUT_SORTS else "date"
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            page = 1
        per_page = 50
        _, total = queries.list_workouts(c, g.rng, sort, 1, per_page)
        pages = max(1, -(-total // per_page))
        page = min(page, pages)
        rows, _ = queries.list_workouts(c, g.rng, sort, page, per_page)
        for r in rows:
            r["group"] = m.GROUP_LABELS[m.workout_group(r["workout_type"], bool(r["program_id"]))]
        return render_template("workouts.html", rows=rows, total=total, page=page, pages=pages, sort=sort)

    @app.get("/workouts/<workout_id>")
    def workout_detail(workout_id):
        c = conn()
        w = queries.get_workout(c, workout_id)
        if w is None:
            abort(404)
        sets = []
        for s in queries.workout_sets(c, workout_id):
            rec = m.SetRecord(workout_id, s["movement_id"], w["day"], s["weight"], s["rep_count"],
                              s["one_rep_max"], s["mode"])
            sets.append({**dict(s), "e1rm": m.estimate_1rm(s["weight"], s["rep_count"], s["one_rep_max"]),
                         "counts": m.counts_for_strength(rec)})
        group = m.GROUP_LABELS[m.workout_group(w["workout_type"], bool(w["program_id"]))]
        return render_template("workout_detail.html", w=w, sets=sets, group=group)

    # ---------------------------------------------------------------- markers
    def marker_form() -> tuple[dict, str | None]:
        f = request.form
        values = {"date": (f.get("date") or "").strip(), "label": (f.get("label") or "").strip(),
                  "is_baseline": f.get("is_baseline") == "on", "starts_era": f.get("starts_era") == "on",
                  "note": (f.get("note") or "").strip()[:500]}
        try:
            values["d"] = date.fromisoformat(values["date"])
        except ValueError:
            return values, "Enter a valid date (YYYY-MM-DD)."
        if not values["label"]:
            return values, "Label is required."
        if len(values["label"]) > 80:
            return values, "Label must be 80 characters or fewer."
        return values, None

    def render_markers(error: str | None = None, form: dict | None = None, edit_id: int | None = None,
                       status: int = 200):
        c = conn()
        rows = db.list_markers(c)
        eras = {(e.start, e.label): e for e in m.build_eras(queries.load_markers(c), g.today)}
        items = []
        for r in rows:
            d = date.fromisoformat(r["date"])
            era = eras.get((d, r["label"])) if r["starts_era"] else None
            items.append({**dict(r), "d": d, "era_end": era.end if era else None,
                          "era_ongoing": bool(era and era.end >= g.today)})
        baseline = queries.latest_baseline(c, g.today)
        return render_template("markers.html", markers=items, error=error, form=form or {},
                               edit_id=edit_id, baseline=baseline), status

    @app.get("/markers")
    def markers():
        return render_markers()

    @app.post("/markers")
    def add_marker():
        values, error = marker_form()
        if error:
            return render_markers(error, values, status=400)
        db.add_marker(conn(), values["d"], values["label"], values["is_baseline"],
                      values["starts_era"], values["note"])
        return redirect(link("/markers"))

    def marker_exists(marker_id: int) -> bool:
        return conn().execute("SELECT 1 FROM markers WHERE id=?", (marker_id,)).fetchone() is not None

    @app.post("/markers/<int:marker_id>")
    def edit_marker(marker_id):
        if not marker_exists(marker_id):
            abort(404)
        values, error = marker_form()
        if error:
            return render_markers(error, values, edit_id=marker_id, status=400)
        db.update_marker(conn(), marker_id, values["d"], values["label"], values["is_baseline"],
                         values["starts_era"], values["note"])
        return redirect(link("/markers"))

    @app.post("/settings/data-start")
    def set_data_start():
        value = (request.form.get("data_start") or "").strip()
        if not value:
            db.set_data_start(conn(), None)
        else:
            try:
                d = date.fromisoformat(value)
            except ValueError:
                return render_markers("Enter a valid data start date (YYYY-MM-DD), or leave it empty.",
                                      status=400)
            db.set_data_start(conn(), d)
        return redirect(link("/markers"))

    @app.post("/markers/<int:marker_id>/delete")
    def remove_marker(marker_id):
        if not marker_exists(marker_id):
            abort(404)
        db.delete_marker(conn(), marker_id)
        return redirect(link("/markers"))

    return app
