-- Workforce Analytics Star Schema DDL (SQLite-compatible)
-- Indexes on employee_id, department_id, attendance_date
-- Upsert-ready primary keys on dimensions and aggregates

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS dim_department (
    department_id   INTEGER PRIMARY KEY,
    department_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_employee (
    employee_id      INTEGER PRIMARY KEY,
    employee_name    TEXT NOT NULL,
    department_id    INTEGER NOT NULL,
    hire_date        TEXT NOT NULL,
    termination_date TEXT,
    gender           TEXT NOT NULL DEFAULT 'U',
    is_terminated    INTEGER NOT NULL DEFAULT 0,
    tenure_years     REAL,
    FOREIGN KEY (department_id) REFERENCES dim_department(department_id)
);

CREATE TABLE IF NOT EXISTS fact_attendance (
    attendance_id    INTEGER PRIMARY KEY,
    employee_id      INTEGER NOT NULL,
    attendance_date  TEXT NOT NULL,
    hours_worked     REAL NOT NULL CHECK (hours_worked >= 0),
    is_absent        INTEGER NOT NULL DEFAULT 0,
    attendance_month TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES dim_employee(employee_id)
);

CREATE TABLE IF NOT EXISTS agg_employee_metrics (
    employee_id            INTEGER PRIMARY KEY,
    department_id          INTEGER NOT NULL,
    tenure_years           REAL,
    total_working_days     INTEGER NOT NULL DEFAULT 0,
    total_absent_days      INTEGER NOT NULL DEFAULT 0,
    total_hours            REAL NOT NULL DEFAULT 0,
    avg_hours              REAL,
    absenteeism_rate       REAL,
    high_absenteeism_flag  INTEGER NOT NULL DEFAULT 0,
    attrition_risk_flag    INTEGER NOT NULL DEFAULT 0,
    is_terminated          INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (employee_id) REFERENCES dim_employee(employee_id),
    FOREIGN KEY (department_id) REFERENCES dim_department(department_id)
);

CREATE TABLE IF NOT EXISTS agg_attendance_period (
    department_id     INTEGER,
    department_name   TEXT,
    period            TEXT,
    total_records     INTEGER,
    total_hours       REAL,
    absent_days       INTEGER,
    unique_employees  INTEGER,
    period_type       TEXT,
    FOREIGN KEY (department_id) REFERENCES dim_department(department_id)
);

CREATE TABLE IF NOT EXISTS etl_audit_log (
    audit_id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    run_started_at               TEXT,
    run_finished_at              TEXT,
    rows_extracted_employees     INTEGER,
    rows_extracted_departments   INTEGER,
    rows_extracted_attendance    INTEGER,
    rows_transformed_employees   INTEGER,
    rows_transformed_departments INTEGER,
    rows_transformed_attendance  INTEGER,
    rows_loaded_employees        INTEGER,
    rows_loaded_departments      INTEGER,
    rows_loaded_attendance       INTEGER,
    invalid_records              INTEGER,
    notes                        TEXT
);

CREATE INDEX IF NOT EXISTS idx_fact_attendance_employee
    ON fact_attendance(employee_id);
CREATE INDEX IF NOT EXISTS idx_fact_attendance_date
    ON fact_attendance(attendance_date);
CREATE INDEX IF NOT EXISTS idx_fact_attendance_month
    ON fact_attendance(attendance_month);
CREATE INDEX IF NOT EXISTS idx_dim_employee_department
    ON dim_employee(department_id);
CREATE INDEX IF NOT EXISTS idx_agg_metrics_department
    ON agg_employee_metrics(department_id);
CREATE INDEX IF NOT EXISTS idx_agg_metrics_attrition
    ON agg_employee_metrics(attrition_risk_flag);
