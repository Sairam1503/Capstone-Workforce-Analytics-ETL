# ERD — Workforce Analytics Star Schema

## Diagram

```mermaid
erDiagram
    dim_department ||--o{ dim_employee : "has"
    dim_department ||--o{ agg_employee_metrics : "rolls_up"
    dim_employee ||--o{ fact_attendance : "logged_in"
    dim_employee ||--|| agg_employee_metrics : "metrics_for"

    dim_department {
        int department_id PK
        string department_name
    }

    dim_employee {
        int employee_id PK
        string employee_name
        int department_id FK
        date hire_date
        date termination_date
        string gender
        int is_terminated
        float tenure_years
    }

    fact_attendance {
        int attendance_id PK
        int employee_id FK
        date attendance_date
        float hours_worked
        int is_absent
        string attendance_month
    }

    agg_employee_metrics {
        int employee_id PK_FK
        int department_id FK
        float tenure_years
        int total_working_days
        int total_absent_days
        float total_hours
        float avg_hours
        float absenteeism_rate
        int high_absenteeism_flag
        int attrition_risk_flag
        int is_terminated
    }

    etl_audit_log {
        int audit_id PK
        string run_started_at
        string run_finished_at
        int rows_extracted_employees
        int rows_transformed_employees
        int rows_loaded_attendance
        int invalid_records
        string notes
    }
```

## Grain

| Table | Grain |
|-------|-------|
| `dim_department` | One row per department |
| `dim_employee` | One row per employee |
| `fact_attendance` | One row per attendance event |
| `agg_employee_metrics` | One row per employee (pre-aggregated KPIs) |
| `agg_attendance_period` | One row per department × period (month or quarter) |
| `etl_audit_log` | One row per ETL run |

## Design notes

- Classic **star schema**: dimensions (`dim_*`) surround the attendance fact.
- `agg_employee_metrics` is a serving table for dashboards (tenure, absenteeism, risk flags).
- `attendance_month` on the fact table supports month filtering (SQLite-friendly alternative to native partitioning).
