"""EmployeeETL orchestrator: extract → validate → transform → enrich → load."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import Connection, create_engine, text

from .logging_config import setup_logging
from . import transforms as T
from . import validators as V

logger = setup_logging()


class EmployeeETL:
    def __init__(
        self,
        employees_file: str | Path,
        departments_file: str | Path,
        attendance_file: str | Path,
        reports_dir: str | Path = "reports",
        high_absenteeism_threshold: float = T.HIGH_ABSENTEEISM_THRESHOLD,
    ) -> None:
        self.employees_file = Path(employees_file)
        self.departments_file = Path(departments_file)
        self.attendance_file = Path(attendance_file)
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.high_absenteeism_threshold = high_absenteeism_threshold

        self.raw_employees: pd.DataFrame | None = None
        self.raw_departments: pd.DataFrame | None = None
        self.raw_attendance: pd.DataFrame | None = None

        self.employees: pd.DataFrame | None = None
        self.departments: pd.DataFrame | None = None
        self.attendance: pd.DataFrame | None = None
        self.employee_metrics: pd.DataFrame | None = None
        self.period_aggregates: pd.DataFrame | None = None
        self.dept_avg_hours: pd.DataFrame | None = None

        self.quality_issues: list[V.QualityIssue] = []
        self.metrics: dict[str, Any] = {
            "extracted": {},
            "transformed": {},
            "loaded": {},
            "invalid_records": 0,
            "started_at": None,
            "finished_at": None,
        }

    def extract(self) -> "EmployeeETL":
        logger.info("Extracting CSV files")
        self.raw_employees = pd.read_csv(self.employees_file)
        self.raw_departments = pd.read_csv(self.departments_file)
        self.raw_attendance = pd.read_csv(self.attendance_file)

        self.metrics["extracted"] = {
            "employees": len(self.raw_employees),
            "departments": len(self.raw_departments),
            "attendance": len(self.raw_attendance),
        }
        logger.info("Extracted rows: %s", self.metrics["extracted"])
        return self

    def validate(self) -> "EmployeeETL":
        if any(
            df is None
            for df in (self.raw_employees, self.raw_departments, self.raw_attendance)
        ):
            raise RuntimeError("Call extract() before validate()")

        logger.info("Validating schemas and detecting anomalies")
        issues: list[V.QualityIssue] = []
        issues.extend(V.validate_schema(self.raw_employees, "employees"))
        issues.extend(V.validate_schema(self.raw_departments, "departments"))
        issues.extend(V.validate_schema(self.raw_attendance, "attendance"))

        issues.extend(
            V.detect_invalid_dates(
                self.raw_employees, ["hire_date", "termination_date"], "employee_id"
            )
        )
        issues.extend(V.detect_duplicates(self.raw_employees, "employee_id", "employees"))
        issues.extend(
            V.detect_duplicates(self.raw_departments, "department_id", "departments")
        )
        issues.extend(
            V.detect_duplicates(self.raw_attendance, "attendance_id", "attendance")
        )
        issues.extend(
            V.detect_orphan_employees(self.raw_employees, self.raw_departments)
        )
        issues.extend(
            V.detect_orphan_attendance(self.raw_attendance, self.raw_employees)
        )
        issues.extend(V.detect_invalid_attendance(self.raw_attendance))

        self.quality_issues = issues
        self.metrics["invalid_records"] = int(sum(i.count for i in issues))
        self._write_quality_report()
        for issue in issues:
            logger.warning(
                "Anomaly [%s] %s (count=%s) samples=%s",
                issue.category,
                issue.detail,
                issue.count,
                issue.sample_ids,
            )
        return self

    def transform(self) -> "EmployeeETL":
        if any(
            df is None
            for df in (self.raw_employees, self.raw_departments, self.raw_attendance)
        ):
            raise RuntimeError("Call extract() before transform()")

        logger.info("Transforming and cleaning datasets")
        # Departments
        departments = T.normalize_department_names(self.raw_departments)

        # Employees — coerce types, drop null IDs, dedupe, drop orphan depts
        employees = self.raw_employees.copy()
        employees["employee_id"] = pd.to_numeric(employees["employee_id"], errors="coerce")
        employees["department_id"] = pd.to_numeric(
            employees["department_id"], errors="coerce"
        )
        employees["hire_date"] = pd.to_datetime(employees["hire_date"], errors="coerce")
        employees["termination_date"] = pd.to_datetime(
            employees["termination_date"], errors="coerce"
        )
        corrupt_emp = employees["employee_id"].isna() | employees["hire_date"].isna()
        if corrupt_emp.any():
            logger.warning("Dropping %s corrupt employee rows", int(corrupt_emp.sum()))
            employees = employees.loc[~corrupt_emp]
        employees = T.deduplicate_by_id(
            employees, "employee_id", sort_cols=["hire_date", "employee_name"]
        )
        # Map orphan department_ids to a synthetic Unknown department
        known_depts = set(departments["department_id"])
        orphan_mask = ~employees["department_id"].isin(known_depts)
        if orphan_mask.any():
            if 0 not in known_depts:
                departments = pd.concat(
                    [
                        departments,
                        pd.DataFrame(
                            [{"department_id": 0, "department_name": "Unknown"}]
                        ),
                    ],
                    ignore_index=True,
                )
            employees.loc[orphan_mask, "department_id"] = 0
            logger.info(
                "Remapped %s orphan employees to department_id=0 (Unknown)",
                int(orphan_mask.sum()),
            )
        employees["department_id"] = employees["department_id"].astype(int)
        employees["employee_id"] = employees["employee_id"].astype(int)
        employees["gender"] = employees["gender"].fillna("U")
        employees["is_terminated"] = employees["termination_date"].notna().astype(int)
        employees["tenure_years"] = T.calculate_tenure(
            employees["hire_date"], employees["termination_date"]
        )

        # Attendance — drop corrupt rows, fix order/dupes, keep only known employees
        attendance = self.raw_attendance.copy()
        attendance["attendance_id"] = pd.to_numeric(
            attendance["attendance_id"], errors="coerce"
        )
        attendance["employee_id"] = pd.to_numeric(
            attendance["employee_id"], errors="coerce"
        )
        attendance["attendance_date"] = pd.to_datetime(
            attendance["attendance_date"], errors="coerce"
        )
        attendance["hours_worked"] = pd.to_numeric(
            attendance["hours_worked"], errors="coerce"
        )
        corrupt_att = (
            attendance["attendance_id"].isna()
            | attendance["employee_id"].isna()
            | attendance["attendance_date"].isna()
            | (attendance["hours_worked"] < 0)
            | (attendance["hours_worked"] > 24)
        )
        if corrupt_att.any():
            logger.warning(
                "Dropping %s corrupt/invalid attendance rows", int(corrupt_att.sum())
            )
            attendance = attendance.loc[~corrupt_att]
        attendance = T.handle_out_of_order_attendance(attendance)
        valid_emps = set(employees["employee_id"])
        orphan_att = ~attendance["employee_id"].isin(valid_emps)
        if orphan_att.any():
            logger.warning(
                "Dropping %s orphan attendance rows", int(orphan_att.sum())
            )
            attendance = attendance.loc[~orphan_att]
        attendance["attendance_id"] = attendance["attendance_id"].astype(int)
        attendance["employee_id"] = attendance["employee_id"].astype(int)
        # Missing hours treated as absent (0) for fact table consistency
        attendance["hours_worked"] = attendance["hours_worked"].fillna(0.0)
        attendance["is_absent"] = T.is_absent(attendance["hours_worked"]).astype(int)

        # Memory-friendly categoricals for dimension-like IDs
        employees["department_id"] = employees["department_id"].astype("category")
        attendance["employee_id"] = attendance["employee_id"].astype("int64")

        self.departments = departments
        self.employees = employees
        self.attendance = attendance.reset_index(drop=True)
        self.metrics["transformed"] = {
            "employees": len(self.employees),
            "departments": len(self.departments),
            "attendance": len(self.attendance),
        }
        logger.info("Transformed rows: %s", self.metrics["transformed"])
        return self

    def enrich(self) -> "EmployeeETL":
        if any(df is None for df in (self.employees, self.departments, self.attendance)):
            raise RuntimeError("Call transform() before enrich()")

        logger.info("Enriching with workforce metrics")
        att_metrics = T.aggregate_attendance_metrics(self.attendance)
        metrics = self.employees.merge(att_metrics, on="employee_id", how="left")
        metrics["total_working_days"] = metrics["total_working_days"].fillna(0).astype(int)
        metrics["total_absent_days"] = metrics["total_absent_days"].fillna(0).astype(int)
        metrics["total_hours"] = metrics["total_hours"].fillna(0.0)
        metrics["avg_hours"] = metrics["avg_hours"].fillna(0.0)
        metrics["absenteeism_rate"] = T.compute_absenteeism_rate(
            metrics["total_absent_days"], metrics["total_working_days"]
        )
        metrics = T.flag_high_absenteeism(metrics, self.high_absenteeism_threshold)
        metrics = T.flag_attrition_risk(metrics)

        # Restore department_id as int for SQL load
        metrics["department_id"] = metrics["department_id"].astype(int)
        self.employees["department_id"] = self.employees["department_id"].astype(int)

        self.employee_metrics = metrics
        self.period_aggregates = T.aggregate_attendance_by_period(
            self.attendance, self.departments, self.employees
        )
        self.dept_avg_hours = T.avg_attendance_hours_per_department(
            self.attendance, self.employees, self.departments
        )
        logger.info(
            "Enriched %s employee metrics; %s period aggregates",
            len(self.employee_metrics),
            len(self.period_aggregates),
        )
        return self

    def load(self, db_connection: str | Connection) -> "EmployeeETL":
        if any(
            df is None
            for df in (
                self.employees,
                self.departments,
                self.attendance,
                self.employee_metrics,
            )
        ):
            raise RuntimeError("Call enrich() before load()")

        logger.info("Loading star-schema tables")
        own_engine = None
        if isinstance(db_connection, str):
            own_engine = create_engine(db_connection)
            conn_ctx = own_engine.begin()
            conn = conn_ctx.__enter__()
        else:
            conn_ctx = None
            conn = db_connection

        try:
            self._create_schema(conn)
            self._upsert_dimensions(conn)
            self._load_facts(conn)
            self._upsert_aggregates(conn)
            self._write_audit_log(conn)
        except Exception:
            if conn_ctx is not None:
                conn_ctx.__exit__(True, None, None)
            raise
        else:
            if conn_ctx is not None:
                conn_ctx.__exit__(None, None, None)
        finally:
            if own_engine is not None:
                own_engine.dispose()

        self.metrics["loaded"] = {
            "dim_employee": len(self.employees),
            "dim_department": len(self.departments),
            "fact_attendance": len(self.attendance),
            "agg_employee_metrics": len(self.employee_metrics),
        }
        logger.info("Loaded rows: %s", self.metrics["loaded"])
        return self

    def run(self, db_url: str = "sqlite:///data/workforce.db") -> dict[str, Any]:
        self.metrics["started_at"] = datetime.utcnow().isoformat()
        (
            self.extract()
            .validate()
            .transform()
            .enrich()
            .load(db_url)
        )
        self.metrics["finished_at"] = datetime.utcnow().isoformat()
        metrics_path = self.reports_dir / "etl_metrics.json"
        metrics_path.write_text(json.dumps(self.metrics, indent=2, default=str))
        logger.info("ETL complete. Metrics written to %s", metrics_path)
        return self.metrics

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _write_quality_report(self) -> None:
        report_df = V.issues_to_dataframe(self.quality_issues)
        csv_path = self.reports_dir / "data_quality_report.csv"
        md_path = self.reports_dir / "data_quality_report.md"
        report_df.to_csv(csv_path, index=False)

        lines = [
            "# Data Quality Report",
            "",
            f"Generated: {datetime.utcnow().isoformat()}Z",
            "",
            "| Category | Detail | Count | Sample IDs |",
            "|---|---|---|---|",
        ]
        for _, row in report_df.iterrows():
            lines.append(
                f"| {row['category']} | {row['detail']} | {row['count']} | "
                f"{row['sample_ids']} |"
            )
        if report_df.empty:
            lines.append("| — | No issues detected | 0 | — |")
        md_path.write_text("\n".join(lines) + "\n")
        logger.info("Data quality report written to %s", csv_path)

    def _create_schema(self, conn: Connection) -> None:
        ddl_path = Path(__file__).resolve().parent.parent / "sql" / "ddl.sql"
        ddl = ddl_path.read_text()
        for stmt in ddl.split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(text(stmt))

    def _upsert_dimensions(self, conn: Connection) -> None:
        """Upsert dimensions via staging + INSERT OR REPLACE (SQLite-safe)."""
        dept = self.departments.copy()
        emp = self.employees[
            [
                "employee_id",
                "employee_name",
                "department_id",
                "hire_date",
                "termination_date",
                "gender",
                "is_terminated",
                "tenure_years",
            ]
        ].copy()
        emp["hire_date"] = emp["hire_date"].dt.strftime("%Y-%m-%d")
        emp["termination_date"] = emp["termination_date"].apply(
            lambda x: x.strftime("%Y-%m-%d") if pd.notna(x) else None
        )

        dept.to_sql("dim_department_stg", conn, if_exists="replace", index=False)
        emp.to_sql("dim_employee_stg", conn, if_exists="replace", index=False)

        # Child tables first so FK-safe refresh works on re-runs
        conn.execute(text("DELETE FROM fact_attendance"))
        conn.execute(text("DELETE FROM agg_employee_metrics"))
        conn.execute(text("DELETE FROM dim_employee"))
        conn.execute(text("DELETE FROM dim_department"))

        conn.execute(
            text(
                """
                INSERT INTO dim_department (department_id, department_name)
                SELECT department_id, department_name FROM dim_department_stg
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO dim_employee (
                    employee_id, employee_name, department_id, hire_date,
                    termination_date, gender, is_terminated, tenure_years
                )
                SELECT
                    employee_id, employee_name, department_id, hire_date,
                    termination_date, gender, is_terminated, tenure_years
                FROM dim_employee_stg
                """
            )
        )

    def _load_facts(self, conn: Connection) -> None:
        fact = self.attendance[
            [
                "attendance_id",
                "employee_id",
                "attendance_date",
                "hours_worked",
                "is_absent",
            ]
        ].copy()
        fact["attendance_date"] = fact["attendance_date"].dt.strftime("%Y-%m-%d")
        fact["attendance_month"] = pd.to_datetime(fact["attendance_date"]).dt.strftime(
            "%Y-%m"
        )
        fact.to_sql("fact_attendance_stg", conn, if_exists="replace", index=False)
        conn.execute(
            text(
                """
                INSERT OR REPLACE INTO fact_attendance (
                    attendance_id, employee_id, attendance_date,
                    hours_worked, is_absent, attendance_month
                )
                SELECT
                    attendance_id, employee_id, attendance_date,
                    hours_worked, is_absent, attendance_month
                FROM fact_attendance_stg
                """
            )
        )

    def _upsert_aggregates(self, conn: Connection) -> None:
        metrics = self.employee_metrics[
            [
                "employee_id",
                "department_id",
                "tenure_years",
                "total_working_days",
                "total_absent_days",
                "total_hours",
                "avg_hours",
                "absenteeism_rate",
                "high_absenteeism_flag",
                "attrition_risk_flag",
                "is_terminated",
            ]
        ].copy()
        metrics.to_sql("agg_employee_metrics_stg", conn, if_exists="replace", index=False)
        conn.execute(
            text(
                """
                INSERT OR REPLACE INTO agg_employee_metrics (
                    employee_id, department_id, tenure_years, total_working_days,
                    total_absent_days, total_hours, avg_hours, absenteeism_rate,
                    high_absenteeism_flag, attrition_risk_flag, is_terminated
                )
                SELECT
                    employee_id, department_id, tenure_years, total_working_days,
                    total_absent_days, total_hours, avg_hours, absenteeism_rate,
                    high_absenteeism_flag, attrition_risk_flag, is_terminated
                FROM agg_employee_metrics_stg
                """
            )
        )

        if self.period_aggregates is not None and not self.period_aggregates.empty:
            periods = self.period_aggregates.copy()
            periods.to_sql(
                "agg_attendance_period", conn, if_exists="replace", index=False
            )

    def _write_audit_log(self, conn: Connection) -> None:
        conn.execute(
            text(
                """
                INSERT INTO etl_audit_log (
                    run_started_at, run_finished_at,
                    rows_extracted_employees, rows_extracted_departments,
                    rows_extracted_attendance, rows_transformed_employees,
                    rows_transformed_departments, rows_transformed_attendance,
                    rows_loaded_employees, rows_loaded_departments,
                    rows_loaded_attendance, invalid_records, notes
                ) VALUES (
                    :started, :finished,
                    :ex_emp, :ex_dept, :ex_att,
                    :tr_emp, :tr_dept, :tr_att,
                    :ld_emp, :ld_dept, :ld_att,
                    :invalid, :notes
                )
                """
            ),
            {
                "started": self.metrics.get("started_at") or datetime.utcnow().isoformat(),
                "finished": datetime.utcnow().isoformat(),
                "ex_emp": self.metrics["extracted"].get("employees", 0),
                "ex_dept": self.metrics["extracted"].get("departments", 0),
                "ex_att": self.metrics["extracted"].get("attendance", 0),
                "tr_emp": self.metrics["transformed"].get("employees", 0),
                "tr_dept": self.metrics["transformed"].get("departments", 0),
                "tr_att": self.metrics["transformed"].get("attendance", 0),
                "ld_emp": len(self.employees),
                "ld_dept": len(self.departments),
                "ld_att": len(self.attendance),
                "invalid": self.metrics.get("invalid_records", 0),
                "notes": f"{len(self.quality_issues)} issue categories logged",
            },
        )
