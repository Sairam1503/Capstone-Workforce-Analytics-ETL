"""Unit tests for tenure and absenteeism calculations."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from etl.transforms import (
    calculate_tenure,
    compute_absenteeism_rate,
    flag_attrition_risk,
    flag_high_absenteeism,
    handle_out_of_order_attendance,
    is_absent,
    normalize_department_names,
)


def test_calculate_tenure_active_employee():
    hire = pd.Series(["2020-01-01"])
    term = pd.Series([None])
    as_of = datetime(2024, 1, 1)
    tenure = calculate_tenure(hire, term, as_of=as_of)
    assert tenure.iloc[0] == pytest.approx(4.0, abs=0.02)


def test_calculate_tenure_terminated_employee():
    hire = pd.Series(["2019-06-01"])
    term = pd.Series(["2021-06-01"])
    tenure = calculate_tenure(hire, term)
    assert tenure.iloc[0] == pytest.approx(2.0, abs=0.02)


def test_calculate_tenure_negative_clipped_to_zero():
    hire = pd.Series(["2022-01-01"])
    term = pd.Series(["2021-01-01"])
    tenure = calculate_tenure(hire, term)
    assert tenure.iloc[0] == 0.0


def test_compute_absenteeism_rate():
    absent = pd.Series([2, 0, 5])
    working = pd.Series([10, 8, 0])
    rates = compute_absenteeism_rate(absent, working)
    assert rates.iloc[0] == pytest.approx(0.2)
    assert rates.iloc[1] == pytest.approx(0.0)
    assert np.isnan(rates.iloc[2])


def test_is_absent_treats_null_and_zero():
    hours = pd.Series([8, 0, None, 4])
    flags = is_absent(hours)
    assert flags.tolist() == [False, True, True, False]


def test_flag_high_absenteeism():
    df = pd.DataFrame({"absenteeism_rate": [0.1, 0.25, np.nan]})
    out = flag_high_absenteeism(df, threshold=0.2)
    assert out["high_absenteeism_flag"].tolist() == [0, 1, 0]


def test_flag_attrition_risk():
    df = pd.DataFrame(
        {
            "tenure_years": [1.0, 5.0, 0.5],
            "absenteeism_rate": [0.2, 0.3, 0.0],
            "is_terminated": [0, 0, 1],
        }
    )
    out = flag_attrition_risk(df, tenure_years=2.0, absenteeism_threshold=0.15)
    # short tenure + high absent; long tenure high absent (not risk); terminated
    assert out["attrition_risk_flag"].tolist() == [1, 0, 1]


def test_normalize_department_names_dedupes():
    depts = pd.DataFrame(
        {
            "department_id": [1, 1, 2],
            "department_name": ["  sales ", "Sales", "engineering"],
        }
    )
    out = normalize_department_names(depts)
    assert len(out) == 2
    assert out.loc[out["department_id"] == 1, "department_name"].iloc[0] == "Sales"
    assert out.loc[out["department_id"] == 2, "department_name"].iloc[0] == "Engineering"


def test_handle_out_of_order_attendance():
    att = pd.DataFrame(
        {
            "attendance_id": [2, 1, 1],
            "employee_id": [10, 10, 10],
            "attendance_date": ["2024-02-01", "2024-01-01", "2024-01-02"],
            "hours_worked": [8, 8, 0],
        }
    )
    out = handle_out_of_order_attendance(att)
    assert len(out) == 2
    assert out["attendance_id"].tolist() == [1, 2]
    assert str(out.iloc[0]["attendance_date"].date()) == "2024-01-01"
