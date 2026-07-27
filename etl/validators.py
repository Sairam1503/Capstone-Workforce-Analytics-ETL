"""Schema validation and data-quality detection helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd


REQUIRED_SCHEMAS: dict[str, list[str]] = {
    "employees": [
        "employee_id",
        "employee_name",
        "department_id",
        "hire_date",
        "termination_date",
        "gender",
    ],
    "departments": ["department_id", "department_name"],
    "attendance": ["attendance_id", "employee_id", "attendance_date", "hours_worked"],
}


@dataclass
class QualityIssue:
    category: str
    detail: str
    count: int
    sample_ids: list[Any] = field(default_factory=list)


def validate_schema(df: pd.DataFrame, table_name: str) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    required = REQUIRED_SCHEMAS[table_name]
    missing = [col for col in required if col not in df.columns]
    if missing:
        issues.append(
            QualityIssue(
                category="missing_columns",
                detail=f"{table_name}: missing columns {missing}",
                count=len(missing),
                sample_ids=missing,
            )
        )
    return issues


def detect_invalid_dates(
    df: pd.DataFrame, date_cols: list[str], id_col: str
) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    for col in date_cols:
        if col not in df.columns:
            continue
        parsed = pd.to_datetime(df[col], errors="coerce")
        # Non-null source values that failed to parse
        mask = df[col].notna() & parsed.isna()
        # Also flag hire_date after termination_date when both exist
        invalid_ids = df.loc[mask, id_col].dropna().astype(str).head(10).tolist()
        if mask.any():
            issues.append(
                QualityIssue(
                    category="invalid_dates",
                    detail=f"Unparseable values in {col}",
                    count=int(mask.sum()),
                    sample_ids=invalid_ids,
                )
            )
    if {"hire_date", "termination_date"}.issubset(df.columns):
        hire = pd.to_datetime(df["hire_date"], errors="coerce")
        term = pd.to_datetime(df["termination_date"], errors="coerce")
        bad_order = term.notna() & hire.notna() & (term < hire)
        if bad_order.any():
            issues.append(
                QualityIssue(
                    category="invalid_dates",
                    detail="termination_date before hire_date",
                    count=int(bad_order.sum()),
                    sample_ids=df.loc[bad_order, id_col]
                    .dropna()
                    .astype(str)
                    .head(10)
                    .tolist(),
                )
            )
    return issues


def detect_duplicates(df: pd.DataFrame, id_col: str, entity: str) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    null_ids = df[id_col].isna()
    if null_ids.any():
        issues.append(
            QualityIssue(
                category="null_ids",
                detail=f"Null {id_col} in {entity}",
                count=int(null_ids.sum()),
            )
        )
    dup_mask = df[id_col].notna() & df.duplicated(subset=[id_col], keep=False)
    if dup_mask.any():
        issues.append(
            QualityIssue(
                category="duplicates",
                detail=f"Duplicate {id_col} in {entity}",
                count=int(dup_mask.sum()),
                sample_ids=df.loc[dup_mask, id_col]
                .drop_duplicates()
                .astype(str)
                .head(10)
                .tolist(),
            )
        )
    return issues


def detect_orphan_employees(
    employees: pd.DataFrame, departments: pd.DataFrame
) -> list[QualityIssue]:
    valid_depts = set(departments["department_id"].dropna().unique())
    orphan_mask = ~employees["department_id"].isin(valid_depts)
    if not orphan_mask.any():
        return []
    return [
        QualityIssue(
            category="orphan_employees",
            detail="Employees referencing missing departments",
            count=int(orphan_mask.sum()),
            sample_ids=employees.loc[orphan_mask, "employee_id"]
            .dropna()
            .astype(str)
            .head(10)
            .tolist(),
        )
    ]


def detect_orphan_attendance(
    attendance: pd.DataFrame, employees: pd.DataFrame
) -> list[QualityIssue]:
    valid_emps = set(employees["employee_id"].dropna().unique())
    orphan_mask = ~attendance["employee_id"].isin(valid_emps)
    if not orphan_mask.any():
        return []
    return [
        QualityIssue(
            category="orphan_attendance",
            detail="Attendance rows referencing missing employees",
            count=int(orphan_mask.sum()),
            sample_ids=attendance.loc[orphan_mask, "attendance_id"]
            .dropna()
            .astype(str)
            .head(10)
            .tolist(),
        )
    ]


def detect_invalid_attendance(attendance: pd.DataFrame) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    hours = pd.to_numeric(attendance["hours_worked"], errors="coerce")
    negative = hours < 0
    if negative.any():
        issues.append(
            QualityIssue(
                category="invalid_attendance",
                detail="Negative hours_worked",
                count=int(negative.sum()),
                sample_ids=attendance.loc[negative, "attendance_id"]
                .dropna()
                .astype(str)
                .head(10)
                .tolist(),
            )
        )
    missing_dates = attendance["attendance_date"].isna()
    if missing_dates.any():
        issues.append(
            QualityIssue(
                category="invalid_attendance",
                detail="Missing attendance_date",
                count=int(missing_dates.sum()),
                sample_ids=attendance.loc[missing_dates, "attendance_id"]
                .dropna()
                .astype(str)
                .head(10)
                .tolist(),
            )
        )
    # Use NumPy to flag clearly invalid numeric hours (NaN already handled separately)
    hours_arr = hours.to_numpy(dtype=float)
    absurd = np.isfinite(hours_arr) & (hours_arr > 24)
    if absurd.any():
        issues.append(
            QualityIssue(
                category="invalid_attendance",
                detail="hours_worked > 24",
                count=int(absurd.sum()),
                sample_ids=attendance.loc[absurd, "attendance_id"]
                .dropna()
                .astype(str)
                .head(10)
                .tolist(),
            )
        )
    return issues


def issues_to_dataframe(issues: list[QualityIssue]) -> pd.DataFrame:
    if not issues:
        return pd.DataFrame(
            columns=["category", "detail", "count", "sample_ids"]
        )
    return pd.DataFrame(
        [
            {
                "category": i.category,
                "detail": i.detail,
                "count": i.count,
                "sample_ids": ", ".join(map(str, i.sample_ids)),
            }
            for i in issues
        ]
    )
