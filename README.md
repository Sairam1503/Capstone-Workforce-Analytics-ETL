# Workforce Analytics Capstone — Team 4/5

End-to-end **HR ETL pipeline** that cleans messy workforce data, loads a star schema, and supports SQL analytics for attendance, tenure, absenteeism, and attrition risk.

## Architecture

```
CSV sources                Python ETL                         SQLite warehouse
─────────────              ──────────                         ────────────────
employees.csv   ──┐
departments.csv ──┼──► EmployeeETL                        dim_department
attendance.csv  ──┘     extract → validate                 dim_employee
                        transform → enrich                 fact_attendance
                        load                               agg_employee_metrics
                              │                            agg_attendance_period
                              ▼                            etl_audit_log
                        reports/
                          data_quality_report.*
                          etl_metrics.json
                          etl.log
```

See [docs/erd.md](docs/erd.md) for the star-schema ERD.

## Quick start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Generate sample (intentionally dirty) HR CSVs
python generate_data.py

# 3. Run the full ETL
python main.py

# 4. Run unit tests
pytest -q

# 5. Explore analytics (example)
sqlite3 data/workforce.db < sql/analytics.sql
sqlite3 data/workforce.db < sql/data_quality_checks.sql
```

## Project layout

| Path | Purpose |
|------|---------|
| `generate_data.py` | Faker script that creates dirty CSVs |
| `etl/employee_etl.py` | `EmployeeETL` class (`extract/validate/transform/enrich/load/run`) |
| `etl/transforms.py` | `calculate_tenure`, `compute_absenteeism_rate`, `normalize_department_names`, … |
| `etl/validators.py` | Schema checks, duplicates, orphans, invalid dates/hours |
| `sql/ddl.sql` | Star-schema DDL + indexes |
| `sql/analytics.sql` | 10 required BI queries |
| `sql/data_quality_checks.sql` | Post-load SQL validation |
| `tests/` | Unit tests for tenure & absenteeism |
| `reports/` | Quality report, ETL metrics, logs |
| `docs/erd.md` | ERD / star schema diagram |

## Business assumptions

| Rule | Choice |
|------|--------|
| Absent day | `hours_worked` is null or `≤ 0` |
| Absenteeism rate | `absent_days / attendance_records` per employee |
| High absenteeism | rate `> 0.20` |
| Attrition risk | (tenure `< 2y` **and** absenteeism `≥ 0.15`) **or** already terminated |
| Duplicate employees | keep earliest `hire_date` per `employee_id` |
| Orphan departments | remap to synthetic `department_id = 0` (`Unknown`) |
| Orphan attendance | drop rows whose `employee_id` is not in cleaned employees |
| Corrupt rows | logged and dropped (null IDs, bad dates, hours `< 0` or `> 24`) |
| Missing gender | filled as `U` |
| Missing hours (load) | stored as `0` with `is_absent = 1` |

## `EmployeeETL` API

```python
from etl import EmployeeETL

etl = EmployeeETL(
    employees_file="data/employees.csv",
    departments_file="data/departments.csv",
    attendance_file="data/attendance.csv",
)
etl.run(db_url="sqlite:///data/workforce.db")
```

## SQL analytics covered

1. Department-wise attendance summary  
2. Average absenteeism rate per department  
3. Attrition risk indicators  
4. Monthly absenteeism trends  
5. Tenure distribution per department  
6. Employees with consecutive absent days (`> 2`)  
7. Attendance compliance rate per department  
8. Employee turnover rate  
9. High-risk attrition employees  
10. Department productivity (`hours / employees`)  

## Performance notes

- Attendance metrics use vectorized Pandas/NumPy (no row-wise Python loops).
- Dimension-like IDs use efficient dtypes where helpful.
- SQL indexes on `employee_id`, `department_id`, `attendance_date`, and `attendance_month`.
- `attendance_month` supports month-based filtering (SQLite stand-in for partitioning).

## Deliverables checklist

- [x] Python ETL code  
- [x] SQL DDL & DML (upsert load via ETL)  
- [x] Analytical SQL queries  
- [x] Data quality report (`reports/`)  
- [x] ERD / star schema (`docs/erd.md`)  
- [x] README (this file)  
