"""Parse and analyse a Strong CSV export.

Strong has no official API. The official export (Profile > Settings >
Export Workouts) is a CSV with one row per set:

    Date,Workout Name,Duration,Exercise Name,Set Order,Weight,Reps,
    Distance,Seconds,Notes,Workout Notes,RPE

Weights are in kg, as logged in the app. Cardio rows have Weight 0 and
Reps 0 and carry their work in Distance/Seconds instead.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from dataclasses import dataclass, field

COLUMNS = [
    "Date",
    "Workout Name",
    "Duration",
    "Exercise Name",
    "Set Order",
    "Weight",
    "Reps",
    "Distance",
    "Seconds",
    "Notes",
    "Workout Notes",
    "RPE",
]

# The four lifts Jeppe follows week to week during his cut. Names are the
# exact exercise names as they appear in his Strong export.
KEY_LIFTS = [
    "Incline Bench Press (Dumbbell)",
    "Bent Over Row (Barbell)",
    "Lat Pulldown (Cable)",
    "Shoulder Press Seated",
]

_DURATION_RE = re.compile(r"^\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*$")


class StrongError(ValueError):
    """The uploaded CSV is missing, unreadable, or not a Strong export."""


def norm(name: str) -> str:
    return " ".join(name.strip().lower().split())


def _f(row: dict[str, str], key: str) -> float:
    try:
        return float((row.get(key) or "").strip() or 0)
    except ValueError:
        return 0.0


def _parse_date(value: str) -> dt.datetime:
    try:
        return dt.datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise StrongError(f"bad Date in Strong CSV, expected 'YYYY-MM-DD HH:MM:SS', got '{value}'") from None


def parse_duration(value: str) -> int:
    """'1h 6m' -> 66, '45m' -> 45, '' -> 0."""
    match = _DURATION_RE.match(value or "")
    if not match:
        return 0
    hours, minutes = match.groups()
    return int(hours or 0) * 60 + int(minutes or 0)


@dataclass(frozen=True)
class Set:
    started: dt.datetime
    workout_name: str
    duration_minutes: int
    exercise: str
    set_order: int
    weight: float
    reps: float
    distance: float
    seconds: float
    notes: str
    workout_notes: str
    rpe: float | None

    @property
    def volume(self) -> float:
        """Weight lifted in this set; 0 for cardio / bodyweight rows."""
        if self.weight > 0 and self.reps > 0:
            return self.weight * self.reps
        return 0.0

    def summary(self) -> dict:
        return {
            "date": self.started.date().isoformat(),
            "exercise": self.exercise,
            "set": self.set_order,
            "weight_kg": self.weight,
            "reps": self.reps,
            "volume_kg": round(self.volume, 1),
            "rpe": self.rpe,
        }


@dataclass
class Workout:
    started: dt.datetime
    name: str
    duration_minutes: int
    sets: list[Set] = field(default_factory=list)

    @property
    def date(self) -> str:
        return self.started.date().isoformat()

    @property
    def volume(self) -> float:
        return sum(s.volume for s in self.sets)

    @property
    def exercises(self) -> list[str]:
        seen: list[str] = []
        for s in self.sets:
            if s.exercise not in seen:
                seen.append(s.exercise)
        return seen

    def summary(self) -> dict:
        return {
            "date": self.date,
            "workout": self.name,
            "duration_minutes": self.duration_minutes,
            "sets": len(self.sets),
            "exercises": len(self.exercises),
            "volume_kg": round(self.volume, 1),
        }


def parse_csv(text: str) -> list[Workout]:
    """Parse Strong CSV text into workouts, grouped by date + workout name."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise StrongError("empty CSV – export your workouts from Strong first")
    missing = [c for c in COLUMNS if c not in reader.fieldnames]
    if missing:
        raise StrongError(f"not a Strong export, missing columns: {', '.join(missing)}")
    workouts: dict[tuple[str, str], Workout] = {}
    order: list[tuple[str, str]] = []
    for row in reader:
        if not (row.get("Date") or "").strip():
            continue
        started = _parse_date(row["Date"])
        name = (row.get("Workout Name") or "").strip()
        key = (started.date().isoformat(), name)
        if key not in workouts:
            workouts[key] = Workout(started=started, name=name, duration_minutes=parse_duration(row.get("Duration") or ""))
            order.append(key)
        rpe_raw = (row.get("RPE") or "").strip()
        try:
            rpe = float(rpe_raw) if rpe_raw else None
        except ValueError:
            rpe = None
        try:
            set_order = int(float(row.get("Set Order") or 0))
        except ValueError:
            set_order = 0
        workouts[key].sets.append(
            Set(
                started=started,
                workout_name=name,
                duration_minutes=workouts[key].duration_minutes,
                exercise=(row.get("Exercise Name") or "").strip(),
                set_order=set_order,
                weight=_f(row, "Weight"),
                reps=_f(row, "Reps"),
                distance=_f(row, "Distance"),
                seconds=_f(row, "Seconds"),
                notes=(row.get("Notes") or "").strip(),
                workout_notes=(row.get("Workout Notes") or "").strip(),
                rpe=rpe,
            )
        )
    return [workouts[k] for k in sorted(order, key=lambda k: workouts[k].started)]


def load_csv(path: str) -> list[Workout]:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return parse_csv(f.read())
    except FileNotFoundError:
        raise StrongError("no Strong CSV uploaded yet") from None
    except OSError as exc:
        raise StrongError(f"could not read the uploaded CSV: {exc}") from None


def in_range(workouts: list[Workout], start_date: str | None, end_date: str | None) -> list[Workout]:
    out = workouts
    if start_date:
        out = [w for w in out if w.date >= start_date]
    if end_date:
        out = [w for w in out if w.date <= end_date]
    return out


def best_set(sets: list[Set]) -> Set | None:
    """Heaviest set; ties broken by more reps."""
    lifted = [s for s in sets if s.weight > 0 and s.reps > 0]
    return max(lifted, key=lambda s: (s.weight, s.reps)) if lifted else None


def top_set(sets: list[Set]) -> Set | None:
    """Highest-volume set (weight x reps)."""
    lifted = [s for s in sets if s.volume > 0]
    return max(lifted, key=lambda s: s.volume) if lifted else None


def exercise_history(workouts: list[Workout], exercise: str, start_date: str | None = None, end_date: str | None = None) -> dict:
    """Per-date history for one exercise, matched by normalised name."""
    target = norm(exercise)
    by_date: dict[str, list[Set]] = {}
    for w in in_range(workouts, start_date, end_date):
        for s in w.sets:
            if norm(s.exercise) == target:
                by_date.setdefault(w.date, []).append(s)
    if not by_date:
        return {"exercise": exercise, "dates": [], "sets": 0, "best": None, "latest": None}
    dates = []
    all_sets: list[Set] = []
    for date in sorted(by_date):
        day = sorted(by_date[date], key=lambda s: s.set_order)
        all_sets.extend(day)
        best = best_set(day)
        top = top_set(day)
        dates.append(
            {
                "date": date,
                "sets": [s.summary() for s in day],
                "best_set": best.summary() if best else None,
                "top_set": top.summary() if top else None,
                "volume_kg": round(sum(s.volume for s in day), 1),
            }
        )
    best = best_set(all_sets)
    latest = dates[-1]["best_set"]
    return {
        "exercise": exercise,
        "dates": dates,
        "sets": len(all_sets),
        "best": best.summary() if best else None,
        "latest": latest,
    }


def key_lifts(workouts: list[Workout], start_date: str | None = None, end_date: str | None = None) -> dict:
    """Progress for the four key lifts: best and latest best set, and change."""
    out: dict[str, dict] = {}
    for lift in KEY_LIFTS:
        history = exercise_history(workouts, lift, start_date, end_date)
        dates = history["dates"]
        first_best = dates[0]["best_set"] if dates else None
        latest_best = dates[-1]["best_set"] if dates else None
        change = None
        if first_best and latest_best and len(dates) >= 2:
            change = round(latest_best["weight_kg"] - first_best["weight_kg"], 1)
        out[lift] = {
            "sets": history["sets"],
            "best": history["best"],
            "latest_best": latest_best,
            "first_best": first_best,
            "change_kg": change,
        }
    return out


def workout_summary(workouts: list[Workout], start_date: str | None = None, end_date: str | None = None) -> dict:
    """Sessions, sets and volume for a period, plus counts per workout name."""
    ranged = in_range(workouts, start_date, end_date)
    by_name: dict[str, int] = {}
    for w in ranged:
        by_name[w.name] = by_name.get(w.name, 0) + 1
    total_sets = sum(len(w.sets) for w in ranged)
    total_volume = round(sum(w.volume for w in ranged), 1)
    return {
        "start_date": start_date,
        "end_date": end_date,
        "workouts": len(ranged),
        "sets": total_sets,
        "volume_kg": total_volume,
        "by_workout": by_name,
        "first_date": ranged[0].date if ranged else None,
        "last_date": ranged[-1].date if ranged else None,
    }
