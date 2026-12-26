"""Tests of the transforms of examples/, found as Hermes finds those of a workspace."""

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from infrastructure.adapters.repositories.transformation_repositories.python_transformation_repository import (
    PythonTransformationRepository,
)

TRANSFORMS = PythonTransformationRepository(Path(__file__).parents[3] / "examples" / "extractions")


def test_select_columns():
    """
    Checks: simpsons.select_columns keeps only the columns given, in that order.

    If it fails: the first example of the README would write other columns.
    """
    data = pd.DataFrame({"a": [1], "b": [2], "c": [3]})

    assert list(TRANSFORMS.find("simpsons", "simpsons.select_columns")(data, columns=["c", "a"])) == ["c", "a"]


def gym(**changes) -> pd.DataFrame:
    row = {"sheet": "series_marzo", "Validez": "Valido", "fecha": datetime(2026, 3, 10), "num": 1.0,
           "ejercicio": "Press banca", "peso": 80, "reps": 8, "RIR": 2, "RPE": 8, "notas": "x"}
    # As object, the type an Excel with sheets of different columns is read with
    return pd.DataFrame([{**row, **changes}]).astype({"fecha": object})


def test_gym_series_keeps_the_valid_rows_of_the_series_sheets():
    """
    Checks: gimnasio.series keeps the rows marked Valido of the series_ sheets, with its seven columns, the
    date as YYYY-MM-DD and `num` without decimals.

    If it fails: series marked as wrong would be delivered, or none would.
    """
    data = pd.concat([gym(), gym(Validez="No", num=2), gym(sheet="resumen", num=3), gym(num=4)], ignore_index=True)

    result = TRANSFORMS.find("health", "gimnasio.series")(data)

    assert result.to_csv(index=False, lineterminator="\n") == (
        "fecha,num,ejercicio,peso,reps,rir,rpe\n"
        "2026-03-10,1,Press banca,80,8,2,8\n"
        "2026-03-10,4,Press banca,80,8,2,8\n"
    )


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(gym(sheet="resumen"), id="no series sheet"),
        pytest.param(gym().drop(columns="RPE"), id="column missing"),
        pytest.param(gym(peso=None), id="column empty"),
        pytest.param(gym(fecha="10 de marzo"), id="date as text"),
    ],
)
def test_gym_series_rejects_an_excel_it_does_not_understand(data):
    """
    Checks: an Excel without series_ sheets, without one of the columns, with one empty or with a date
    that isn't one (the test id says which) fails with a ValueError.

    If it fails: an Excel with another layout would be archived as delivered, with its series lost.
    """
    with pytest.raises(ValueError):
        TRANSFORMS.find("health", "gimnasio.series")(data)


def test_garmin_activities():
    """
    Checks: garmin.activities gives one row per activity, by start time, with Garmin's units converted
    (m/s to km/h and pace, seconds to minutes, metres to km), and only those of the types asked.

    If it fails: the activities would be delivered in other units or with rows missing.
    """
    data = pd.DataFrame([
        {"activityId": 2, "startTimeLocal": "2026-03-10 19:00:00", "activityType": {"typeKey": "strength_training"},
         "duration": 3600.0, "averageHR": None},
        {"activityId": 1, "startTimeLocal": "2026-03-10 07:00:00", "activityType": {"typeKey": "running"},
         "duration": 1500.0, "distance": 5000.0, "averageSpeed": 1000 / 300, "averageHR": 150.4},
    ])
    activities = TRANSFORMS.find("health", "garmin.activities")

    result = activities(data)

    assert list(result["activity_id"]) == [1, 2]
    run, gym_session = result.to_dict(orient="records")
    assert (run["date"], run["distance_km"], run["duration_min"]) == ("2026-03-10", 5.0, 25.0)
    assert (run["avg_speed_kmh"], run["avg_pace_min_km"], run["avg_hr"]) == (12.0, "5:00", 150)
    assert pd.isna(gym_session["distance_km"]) and pd.isna(gym_session["avg_hr"])
    assert list(activities(data, activity_types=["Running"])["activity_id"]) == [1]


def test_garmin_activities_of_a_day_without_any():
    """
    Checks: without activities, garmin.activities gives no rows but every column.

    If it fails: a rest day would fail, or deliver a file without its header.
    """
    result = TRANSFORMS.find("health", "garmin.activities")(pd.DataFrame([]))

    assert len(result) == 0
    assert {"date", "activity_id", "location"} <= set(result.columns)


def test_garmin_daily_summary():
    """
    Checks: garmin.daily_summary gives one row per day, with the readiness of the morning and the last
    weigh-in, the stress empty when Garmin says -1, and the columns without data empty.

    If it fails: a value of another moment of the day, or a code of Garmin, would be delivered as a measure.
    """
    data = pd.DataFrame([
        {
            "date": "2026-03-10",
            "summary": {"totalSteps": 8000, "averageStressLevel": -1},
            "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 27000}},
            "hrv": None,
            "training_readiness": [{"score": 40, "timestamp": "2"},
                                   {"score": 70, "timestamp": "1", "inputContext": "AFTER_WAKEUP_RESET"}],
            "weigh_ins": {"dateWeightList": [{"weight": 80000.0, "timestampGMT": 1},
                                             {"weight": 79500.0, "timestampGMT": 2}]},
        },
        {"date": "2026-03-11", "summary": {}, "sleep": None, "hrv": None, "training_readiness": None,
         "weigh_ins": None},
    ])

    full, empty = TRANSFORMS.find("health", "garmin.daily_summary")(data).to_dict(orient="records")

    assert (full["steps"], full["sleep_hours"], full["training_readiness"], full["weight_kg"]) == (8000, 7.5, 70, 79.5)
    assert pd.isna(full["stress_avg"]) and pd.isna(full["hrv_status"])
    assert empty.pop("date") == "2026-03-11"
    assert all(pd.isna(value) for value in empty.values())
