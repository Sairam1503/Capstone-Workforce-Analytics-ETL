"""Reusable transformation and metric functions (functional style)."""

from __future__ import annotations

import re
from datetime import datetime

import numpy as np
import pandas as pd

# Business-rule defaults (documented in README)
HIGH_ABSENTEEISM_THRESHOLD = 0.20
ATTRITION_TENURE_YEARS = 2.0
ATTRITION_ABSENTEEISM_THRESHOLD = 0.15


def handle_missing_values(df: pd.DataFrame, fill_map: dict) -> pd.DataFrame:
    """Fill missing values using a column -> value map."""
    out = df.copy()
    for col, value in fill_map.items():
        if col in out.columns:
            out[col] = out[col].fillna(value)
    return out


def deduplicate_by_id(
    df: pd.DataFrame, id_col: str, sort_cols: list[str] | None = None
) -> pd.DataFrame:
    """Keep one row per id. Prefer earliest sort_cols when provided."""
    out = df.copy()
    out = out[out[id_col].notna()]
    if sort_cols:
        out = out.sort_values(by=sort_cols, ascending=True)
    return out.drop_duplicates(subset=[id_col], keep="first").reset_index(drop=True)


def normalize_department_names(departments: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize department names and collapse duplicate department_ids.
    Keeps the first non-null name per department_id after title-casing.
    """
    out = departments.copy()
    out["department_id"] = pd.to_numeric(out["department_id"], errors="coerce")
    out = out[out["department_id"].notna()]
    out["department_name"] = (
        out["department_name"]
        .astype(str)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
        .str.title()
    )
    out["department_name"] = out["department_name"].replace({"Nan": np.nan, "": np.nan})
    out = out.sort_values(["department_id", "department_name"])
    out = out.drop_duplicates(subset=["department_id"], keep="first")
    out["department_id"] = out["department_id"].astype(int)
    out["department_name"] = out["department_name"].fillna(
        out["department_id"].map(lambda i: f"Department {i}")
    )
    return out.reset_index(drop=True)


def calculate_tenure(
    hire_date: pd.Series,
    termination_date: pd.Series | None = None,
    as_of: datetime | None = None,
) -> pd.Series:
    """
    Tenure in years.
    tenure = (termination_date or as_of) - hire_date
    """
    as_of = as_of or datetime.today()
    hire = pd.to_datetime(hire_date, errors="coerce")
    if termination_date is None:
        end = pd.Series(pd.Timestamp(as_of), index=hire.index)
    else:
        term = pd.to_datetime(termination_date, errors="coerce")
        end = term.fillna(pd.Timestamp(as_of))
    days = (end - hire).dt.days
    tenure_years = days / 365.25
    # Invalid / negative tenure becomes NaN then filled to 0 after clip for reporting
    tenure_years = tenure_years.where(hire.notna(), np.nan)
    return tenure_years.clip(lower=0)


def compute_absenteeism_rate(
    total_absent_days: pd.Series, total_working_days: pd.Series
) -> pd.Series:
    """
    absenteeism_rate = total_absent_days / total_working_days
    Working days of 0 yield NaN (no attendance history).
    """
    absent = pd.to_numeric(total_absent_days, errors="coerce").fillna(0)
    working = pd.to_numeric(total_working_days, errors="coerce").fillna(0)
    rate = np.where(working > 0, absent / working, np.nan)
    return pd.Series(rate, index=total_absent_days.index, dtype="float64")


def is_absent(hours_worked: pd.Series) -> pd.Series:
    """A day is absent when hours are missing or zero."""
    hours = pd.to_numeric(hours_worked, errors="coerce")
    return hours.isna() | (hours <= 0)


def aggregate_attendance_metrics(attendance: pd.DataFrame) -> pd.DataFrame:
    """Per-employee attendance aggregates using vectorized ops."""
    att = attendance.copy()
    att["attendance_date"] = pd.to_datetime(att["attendance_date"], errors="coerce")
    att["hours_worked"] = pd.to_numeric(att["hours_worked"], errors="coerce")
    att = att[att["attendance_date"].notna() & att["employee_id"].notna()]
    att["is_absent"] = is_absent(att["hours_worked"])

    grouped = att.groupby("employee_id", as_index=False).agg(
        total_working_days=("attendance_date", "count"),
        total_absent_days=("is_absent", "sum"),
        total_hours=("hours_worked", "sum"),
        avg_hours=("hours_worked", "mean"),
    )
    grouped["total_absent_days"] = grouped["total_absent_days"].astype(int)
    grouped["absenteeism_rate"] = compute_absenteeism_rate(
        grouped["total_absent_days"], grouped["total_working_days"]
    )
    return grouped


def aggregate_attendance_by_period(
    attendance: pd.DataFrame, departments: pd.DataFrame, employees: pd.DataFrame
) -> pd.DataFrame:
    """Monthly / quarterly attendance aggregates by department."""
    att = attendance.copy()
    att["attendance_date"] = pd.to_datetime(att["attendance_date"], errors="coerce")
    att["hours_worked"] = pd.to_numeric(att["hours_worked"], errors="coerce")
    att = att[att["attendance_date"].notna()]
    att = att.sort_values(["employee_id", "attendance_date"])

    emp = employees[["employee_id", "department_id"]].drop_duplicates("employee_id")
    att = att.merge(emp, on="employee_id", how="left")
    att = att.merge(departments, on="department_id", how="left")
    att["is_absent"] = is_absent(att["hours_worked"])
    att["year_month"] = att["attendance_date"].dt.to_period("M").astype(str)
    att["year_quarter"] = att["attendance_date"].dt.to_period("Q").astype(str)

    monthly = (
        att.groupby(["department_id", "department_name", "year_month"], dropna=False)
        .agg(
            total_records=("attendance_id", "count"),
            total_hours=("hours_worked", "sum"),
            absent_days=("is_absent", "sum"),
            unique_employees=("employee_id", "nunique"),
        )
        .reset_index()
    )
    monthly["period_type"] = "month"
    monthly = monthly.rename(columns={"year_month": "period"})

    quarterly = (
        att.groupby(["department_id", "department_name", "year_quarter"], dropna=False)
        .agg(
            total_records=("attendance_id", "count"),
            total_hours=("hours_worked", "sum"),
            absent_days=("is_absent", "sum"),
            unique_employees=("employee_id", "nunique"),
        )
        .reset_index()
    )
    quarterly["period_type"] = "quarter"
    quarterly = quarterly.rename(columns={"year_quarter": "period"})

    return pd.concat([monthly, quarterly], ignore_index=True)


def avg_attendance_hours_per_department(
    attendance: pd.DataFrame, employees: pd.DataFrame, departments: pd.DataFrame
) -> pd.DataFrame:
    att = attendance.copy()
    att["hours_worked"] = pd.to_numeric(att["hours_worked"], errors="coerce")
    emp = employees[["employee_id", "department_id"]].drop_duplicates("employee_id")
    merged = att.merge(emp, on="employee_id", how="inner")
    merged = merged.merge(departments, on="department_id", how="left")
    return (
        merged.groupby(["department_id", "department_name"], dropna=False)["hours_worked"]
        .mean()
        .reset_index(name="avg_attendance_hours")
    )


def flag_high_absenteeism(
    metrics: pd.DataFrame, threshold: float = HIGH_ABSENTEEISM_THRESHOLD
) -> pd.DataFrame:
    out = metrics.copy()
    out["high_absenteeism_flag"] = (
        out["absenteeism_rate"].fillna(0) > threshold
    ).astype(int)
    return out


def flag_attrition_risk(
    metrics: pd.DataFrame,
    tenure_years: float = ATTRITION_TENURE_YEARS,
    absenteeism_threshold: float = ATTRITION_ABSENTEEISM_THRESHOLD,
) -> pd.DataFrame:
    """
    Attrition risk when absenteeism is elevated AND tenure is short,
    or the employee is already terminated.
    """
    out = metrics.copy()
    short_tenure = out["tenure_years"].fillna(0) < tenure_years
    high_absent = out["absenteeism_rate"].fillna(0) >= absenteeism_threshold
    terminated = out.get("is_terminated", pd.Series(0, index=out.index)).astype(bool)
    out["attrition_risk_flag"] = (
        (short_tenure & high_absent) | terminated
    ).astype(int)
    return out


def handle_out_of_order_attendance(attendance: pd.DataFrame) -> pd.DataFrame:
    """Sort logs and drop exact duplicate attendance_id rows keeping earliest date."""
    out = attendance.copy()
    out["attendance_date"] = pd.to_datetime(out["attendance_date"], errors="coerce")
    out = out.sort_values(["employee_id", "attendance_date", "attendance_id"])
    out = out.drop_duplicates(subset=["attendance_id"], keep="first")
    return out.reset_index(drop=True)


def slugify_dept_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")
