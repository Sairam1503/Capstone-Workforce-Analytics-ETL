#!/usr/bin/env python3
"""Run the Workforce Analytics EmployeeETL pipeline end-to-end."""

from pathlib import Path

from etl import EmployeeETL

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB_URL = f"sqlite:///{DATA / 'workforce.db'}"


def main() -> None:
    etl = EmployeeETL(
        employees_file=DATA / "employees.csv",
        departments_file=DATA / "departments.csv",
        attendance_file=DATA / "attendance.csv",
        reports_dir=ROOT / "reports",
    )
    metrics = etl.run(db_url=DB_URL)
    print("\n=== ETL Metrics ===")
    for key, value in metrics.items():
        print(f"  {key}: {value}")
    print(f"\nDatabase: {DATA / 'workforce.db'}")
    print(f"Reports:  {ROOT / 'reports'}")


if __name__ == "__main__":
    main()
