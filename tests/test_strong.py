"""Tests for Strong CSV parsing, analysis and upload validation.

All data here is invented and tiny - never Jeppe's real export.
"""

from __future__ import annotations

import pytest

from strong_mcp.config import Config
from strong_mcp.server import create_app, validate_and_store
from strong_mcp.strong import (
    StrongError,
    exercise_history,
    key_lifts,
    parse_csv,
    workout_summary,
)

SAMPLE_CSV = """Date,Workout Name,Duration,Exercise Name,Set Order,Weight,Reps,Distance,Seconds,Notes,Workout Notes,RPE
2026-12-01 17:00:00,"Mandag (PUSH)",1h 0m,"Incline Bench Press (Dumbbell)",1,40.0,8.0,0,0.0,,,8
2026-12-01 17:00:00,"Mandag (PUSH)",1h 0m,"Incline Bench Press (Dumbbell)",2,40.0,7.0,0,0.0,,,9
2026-12-01 17:00:00,"Mandag (PUSH)",1h 0m,"Shoulder Press Seated",1,55.0,8.0,0,0.0,,,8
2026-12-01 17:00:00,"Mandag (PUSH)",1h 0m,"Running (Treadmill)",1,0,0,5,0.0,,,0
2026-12-03 17:30:00,"Onsdag (PULL)",55m,"Bent Over Row (Barbell)",1,100.0,8.0,0,0.0,,,8
2026-12-03 17:30:00,"Onsdag (PULL)",55m,"Bent Over Row (Barbell)",2,100.0,6.0,0,0.0,,,9
2026-12-03 17:30:00,"Onsdag (PULL)",55m,"Lat Pulldown (Cable)",1,100.0,10.0,0,0.0,,,8
2026-12-08 17:00:00,"Mandag (PUSH)",1h 5m,"Incline Bench Press (Dumbbell)",1,42.0,8.0,0,0.0,,,8
2026-12-08 17:00:00,"Mandag (PUSH)",1h 5m,"Incline Bench Press (Dumbbell)",2,42.0,6.0,0,0.0,,,9
2026-12-08 17:00:00,"Mandag (PUSH)",1h 5m,"Shoulder Press Seated",1,55.0,9.0,0,0.0,,,8
"""


def test_parse_groups_sets_into_workouts():
    workouts = parse_csv(SAMPLE_CSV)
    assert len(workouts) == 3
    assert workouts[0].name == "Mandag (PUSH)"
    assert workouts[0].date == "2026-12-01"
    assert workouts[0].duration_minutes == 60
    assert len(workouts[0].sets) == 4
    assert workouts[1].duration_minutes == 55
    assert workouts[2].duration_minutes == 65


def test_volume_ignores_cardio_rows():
    workouts = parse_csv(SAMPLE_CSV)
    # 40*8 + 40*7 + 55*8 = 1040; the treadmill row adds 0
    assert workouts[0].volume == 1040.0
    assert workouts[1].volume == 100 * 8 + 100 * 6 + 100 * 10


def test_exercise_history_best_and_latest():
    workouts = parse_csv(SAMPLE_CSV)
    history = exercise_history(workouts, "Incline Bench Press (Dumbbell)")
    assert history["sets"] == 4
    assert len(history["dates"]) == 2
    assert history["best"]["weight_kg"] == 42.0
    assert history["best"]["reps"] == 8.0
    assert history["latest"]["weight_kg"] == 42.0
    assert history["dates"][0]["volume_kg"] == 600.0


def test_exercise_history_unknown_exercise():
    workouts = parse_csv(SAMPLE_CSV)
    history = exercise_history(workouts, "Squat (Barbell)")
    assert history["dates"] == []
    assert history["best"] is None


def test_exercise_history_date_filter():
    workouts = parse_csv(SAMPLE_CSV)
    history = exercise_history(workouts, "Incline Bench Press (Dumbbell)", start_date="2026-12-08")
    assert len(history["dates"]) == 1
    assert history["dates"][0]["date"] == "2026-12-08"


def test_key_lifts_change():
    workouts = parse_csv(SAMPLE_CSV)
    lifts = key_lifts(workouts)
    incline = lifts["Incline Bench Press (Dumbbell)"]
    assert incline["change_kg"] == 2.0  # 40 kg on 1 Dec -> 42 kg on 8 Dec
    assert incline["latest_best"]["weight_kg"] == 42.0
    assert lifts["Lat Pulldown (Cable)"]["best"]["weight_kg"] == 100.0
    # Only one date for the row: no change can be computed
    assert lifts["Lat Pulldown (Cable)"]["change_kg"] is None


def test_workout_summary():
    workouts = parse_csv(SAMPLE_CSV)
    summary = workout_summary(workouts)
    assert summary["workouts"] == 3
    assert summary["sets"] == 10
    assert summary["by_workout"] == {"Mandag (PUSH)": 2, "Onsdag (PULL)": 1}
    assert summary["first_date"] == "2026-12-01"
    assert summary["last_date"] == "2026-12-08"


def test_parse_rejects_wrong_columns():
    with pytest.raises(StrongError, match="missing columns"):
        parse_csv("Date,Exercise\n2026-12-01 17:00:00,Bench\n")


def test_parse_rejects_empty_csv():
    with pytest.raises(StrongError):
        parse_csv("")


def test_validate_and_store_round_trip(tmp_path):
    config = Config(public_url="http://localhost:8000", passcode="test", data_dir=str(tmp_path))
    result = validate_and_store(config, "strong.csv", SAMPLE_CSV.encode())
    assert result["workouts"] == 3
    assert result["first_date"] == "2026-12-01"
    assert result["last_date"] == "2026-12-08"
    assert result["exercises"] == 5
    assert (tmp_path / "strong.csv").exists()


def test_validate_and_store_rejects_non_csv(tmp_path):
    config = Config(public_url="http://localhost:8000", passcode="test", data_dir=str(tmp_path))
    with pytest.raises(StrongError, match="\\.csv"):
        validate_and_store(config, "workouts.txt", SAMPLE_CSV.encode())


def test_validate_and_store_rejects_bad_columns(tmp_path):
    config = Config(public_url="http://localhost:8000", passcode="test", data_dir=str(tmp_path))
    with pytest.raises(StrongError, match="missing columns"):
        validate_and_store(config, "strong.csv", b"Date,Exercise\n2026-12-01,Bench\n")


def test_create_app_smoke(tmp_path):
    config = Config(public_url="http://localhost:8000", passcode="test", data_dir=str(tmp_path))
    validate_and_store(config, "strong.csv", SAMPLE_CSV.encode())
    app = create_app(config)
    assert app is not None


def test_status_with_no_csv(tmp_path):
    # create_app itself must not fail when no CSV is uploaded yet
    config = Config(public_url="http://localhost:8000", passcode="test", data_dir=str(tmp_path))
    app = create_app(config)
    assert app is not None
