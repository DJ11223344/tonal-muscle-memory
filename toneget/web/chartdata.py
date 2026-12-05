"""Builds the JSON payloads that design-system/components/bundle.js renders.

Payload: {type, stacked?, datasets:[{label, color, data:[{x,y}], dash?}],
          xmin, xmax, markers?, eras?, callouts, eraLabels?, unit?, yZero?}
`color` names a CSS custom property suffix (--c-<color>).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

from .. import metrics as m

REGION_LABELS = {"overall": "Overall", "upper": "Upper", "lower": "Lower", "core": "Core"}


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def overlays(markers: list[m.MarkerRecord], eras: list[m.Era], overlay: str) -> dict:
    out = {}
    if overlay in ("markers", "both"):
        out["markers"] = [{"date": iso(mk.date), "label": mk.label, "is_baseline": mk.is_baseline}
                          for mk in markers]
    if overlay in ("eras", "both"):
        out["eras"] = [{"label": e.label, "start": iso(e.start), "end": iso(e.end)} for e in eras]
    return out


def strength_chart(history: dict[str, list[tuple[date, float]]], frozen: list[m.FrozenScore],
                   xmin: date, xmax: date, extra: dict,
                   regions: Iterable[str] = ("overall", "upper", "lower", "core")) -> dict:
    datasets = []
    for key in regions:
        pts = history.get(key) or []
        datasets.append({"label": REGION_LABELS[key], "color": key, "dash": key == "core",
                         "data": [{"x": iso(d), "y": v} for d, v in pts]})
    callouts = []
    for f in frozen:
        x = min(max(f.since, xmin), xmax)
        callouts.append({"date": iso(x), "value": f.value,
                         "text": f"{REGION_LABELS.get(f.name, f.name)} frozen at {f.value:,.0f} ({f.days} days)"})
    return {"type": "line", "datasets": datasets, "xmin": iso(xmin), "xmax": iso(xmax),
            "callouts": callouts, "endLabels": True, "eraLabels": True, **extra}


def group_volume_chart(by_group: list[tuple[date, dict[str, float]]], xmin: date, xmax: date,
                       extra: dict, period: str = "month") -> dict:
    datasets = [{"label": m.GROUP_LABELS[g], "color": g,
                 "data": [{"x": iso(p), "y": vals[g]} for p, vals in by_group]}
                for g in m.GROUPS]
    return {"type": "bar", "stacked": True, "datasets": datasets, "xmin": iso(xmin),
            "xmax": iso(xmax), "callouts": [], "unit": period, "yZero": True, "eraLabels": False,
            "yLabel": "lbs", "alignEnd": True, **extra}


def series_bar_chart(label: str, points: list[tuple[date, float]], period: str, color: str = "accent",
                     unit_label: str = "") -> dict:
    xmin = points[0][0] if points else None
    xmax = (points[-1][0] + timedelta(days=6 if period == "week" else 27)) if points else None
    return {"type": "bar", "datasets": [{"label": label, "color": color,
                                          "data": [{"x": iso(d), "y": v} for d, v in points]}],
            "xmin": iso(xmin), "xmax": iso(xmax), "callouts": [], "unit": period, "yZero": True,
            "yLabel": unit_label}


def line_chart(datasets: list[dict], xmin: date | None, xmax: date | None, extra: dict,
               callouts: list | None = None, y_label: str = "") -> dict:
    return {"type": "line", "datasets": datasets, "xmin": iso(xmin), "xmax": iso(xmax),
            "callouts": callouts or [], "endLabels": True, "eraLabels": True, "yLabel": y_label, **extra}
