-- Post-load data quality validation checks

-- No orphan employee records (department missing)
SELECT e.employee_id, e.department_id
FROM dim_employee e
LEFT JOIN dim_department d ON d.department_id = e.department_id
WHERE d.department_id IS NULL;

-- No negative attendance hours
SELECT attendance_id, hours_worked
FROM fact_attendance
WHERE hours_worked < 0;

-- Tenure values consistent (>= 0)
SELECT employee_id, tenure_years
FROM dim_employee
WHERE tenure_years < 0 OR tenure_years IS NULL;

-- Orphan attendance (employee missing)
SELECT f.attendance_id, f.employee_id
FROM fact_attendance f
LEFT JOIN dim_employee e ON e.employee_id = f.employee_id
WHERE e.employee_id IS NULL;

-- Latest ETL audit snapshot
SELECT *
FROM etl_audit_log
ORDER BY audit_id DESC
LIMIT 5;
