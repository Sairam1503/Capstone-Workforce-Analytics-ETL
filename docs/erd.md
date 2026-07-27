# ERD — Workforce Analytics Star Schema

## Diagram

```mermaid
erDiagram
    dim_department ||--o{ dim_employee : has
    dim_department ||--o{ agg_employee_metrics : rolls_up
    dim_employee ||--o{ fact_attendance : logged_in
    dim_employee ||--|| agg_employee_metrics : metrics_for

    dim_department {
        integer department_id PK
        varchar department_name
    }

    dim_employee {
        integer employee_id PK
        varchar employee_name
        integer department_id FK
        varchar hire_date
        varchar termination_date
        varchar gender
        integer is_terminated
        decimal tenure_years
    }

    fact_attendance {
        integer attendance_id PK
        integer employee_id FK
        varchar attendance_date
        decimal hours_worked
        integer is_absent
        varchar attendance_month
    }

    agg_employee_metrics {
        integer employee_id PK
        integer department_id FK
        decimal tenure_years
        integer total_working_days
        integer total_absent_days
        decimal total_hours
        decimal avg_hours
        decimal absenteeism_rate
        integer high_absenteeism_flag
        integer attrition_risk_flag
        integer is_terminated
    }

    etl_audit_log {
        integer audit_id PK
        varchar run_started_at
        varchar run_finished_at
        integer rows_extracted_employees
        integer rows_transformed_employees
        integer rows_loaded_attendance
        integer invalid_records
        varchar notes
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
- `agg_employee_metrics.employee_id` is both the primary key and a foreign key to `dim_employee`.
