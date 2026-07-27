"""Generate intentionally messy HR sample CSV files for the Capstone ETL."""

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import random
from faker import Faker

fake = Faker()
np.random.seed(42)
random.seed(42)

OUTPUT_DIR = Path(__file__).resolve().parent / "data"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def generate_departments() -> pd.DataFrame:
    departments = []
    for i in range(1, 21):
        departments.append(
            {
                "department_id": i if random.random() > 0.02 else random.randint(1, 5),
                "department_name": fake.job().split()[0],
            }
        )
    return pd.DataFrame(departments)


def generate_employees() -> pd.DataFrame:
    employees = []
    for i in range(1, 1101):
        hire_date = fake.date_between(start_date="-10y", end_date="today")
        termination_date = None
        if random.random() < 0.2:
            termination_date = hire_date + timedelta(days=random.randint(365, 365 * 5))
            if termination_date > datetime.today().date():
                termination_date = None
        employees.append(
            {
                "employee_id": i if random.random() > 0.03 else random.randint(1, 50),
                "employee_name": fake.name(),
                "department_id": random.randint(1, 25),
                "hire_date": hire_date,
                "termination_date": termination_date,
                "gender": random.choice(["M", "F", None]),
            }
        )
    return pd.DataFrame(employees)


def generate_attendance() -> pd.DataFrame:
    attendance = []
    for i in range(1, 15001):
        employee_id = random.randint(1, 1200)
        date = datetime.today() - timedelta(days=random.randint(0, 365))
        hours_worked = random.randint(0, 10)
        if random.random() < 0.05:
            hours_worked = None
        attendance.append(
            {
                "attendance_id": i if random.random() > 0.03 else random.randint(1, 200),
                "employee_id": employee_id,
                "attendance_date": date,
                "hours_worked": hours_worked,
            }
        )
    return pd.DataFrame(attendance)


def main() -> None:
    departments_df = generate_departments()
    employees_df = generate_employees()
    attendance_df = generate_attendance()

    departments_df.to_csv(OUTPUT_DIR / "departments.csv", index=False)
    employees_df.to_csv(OUTPUT_DIR / "employees.csv", index=False)
    attendance_df.to_csv(OUTPUT_DIR / "attendance.csv", index=False)

    print("HR sample CSV files generated successfully!")
    print(f"  {OUTPUT_DIR / 'departments.csv'}  ({len(departments_df)} rows)")
    print(f"  {OUTPUT_DIR / 'employees.csv'}    ({len(employees_df)} rows)")
    print(f"  {OUTPUT_DIR / 'attendance.csv'}   ({len(attendance_df)} rows)")


if __name__ == "__main__":
    main()
