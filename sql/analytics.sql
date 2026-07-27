-- Workforce Analytics — Business Intelligence Queries
-- Run against data/workforce.db after the ETL completes.

-- 1. Department-wise attendance summary
SELECT
    d.department_id,
    d.department_name,
    COUNT(f.attendance_id) AS attendance_records,
    COUNT(DISTINCT f.employee_id) AS employees_with_attendance,
    ROUND(SUM(f.hours_worked), 2) AS total_hours,
    ROUND(AVG(f.hours_worked), 2) AS avg_hours,
    SUM(f.is_absent) AS absent_days
FROM dim_department d
LEFT JOIN dim_employee e ON e.department_id = d.department_id
LEFT JOIN fact_attendance f ON f.employee_id = e.employee_id
GROUP BY d.department_id, d.department_name
ORDER BY total_hours DESC;

-- 2. Average absenteeism rate per department
SELECT
    d.department_id,
    d.department_name,
    ROUND(AVG(m.absenteeism_rate), 4) AS avg_absenteeism_rate,
    ROUND(AVG(m.total_absent_days), 2) AS avg_absent_days,
    COUNT(*) AS employees
FROM agg_employee_metrics m
JOIN dim_department d ON d.department_id = m.department_id
WHERE m.total_working_days > 0
GROUP BY d.department_id, d.department_name
ORDER BY avg_absenteeism_rate DESC;

-- 3. Attrition risk indicators
SELECT
    d.department_name,
    SUM(m.attrition_risk_flag) AS at_risk_employees,
    SUM(m.is_terminated) AS terminated_employees,
    SUM(m.high_absenteeism_flag) AS high_absenteeism_employees,
    COUNT(*) AS total_employees,
    ROUND(1.0 * SUM(m.attrition_risk_flag) / COUNT(*), 4) AS attrition_risk_rate
FROM agg_employee_metrics m
JOIN dim_department d ON d.department_id = m.department_id
GROUP BY d.department_name
ORDER BY attrition_risk_rate DESC;

-- 4. Monthly absenteeism trends
SELECT
    f.attendance_month,
    COUNT(*) AS total_records,
    SUM(f.is_absent) AS absent_days,
    ROUND(1.0 * SUM(f.is_absent) / COUNT(*), 4) AS absenteeism_rate,
    ROUND(SUM(f.hours_worked), 2) AS total_hours
FROM fact_attendance f
GROUP BY f.attendance_month
ORDER BY f.attendance_month;

-- 5. Tenure distribution per department
SELECT
    d.department_name,
    ROUND(AVG(e.tenure_years), 2) AS avg_tenure_years,
    ROUND(MIN(e.tenure_years), 2) AS min_tenure_years,
    ROUND(MAX(e.tenure_years), 2) AS max_tenure_years,
    SUM(CASE WHEN e.tenure_years < 1 THEN 1 ELSE 0 END) AS under_1y,
    SUM(CASE WHEN e.tenure_years BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS y1_to_3,
    SUM(CASE WHEN e.tenure_years > 3 THEN 1 ELSE 0 END) AS over_3y
FROM dim_employee e
JOIN dim_department d ON d.department_id = e.department_id
GROUP BY d.department_name
ORDER BY avg_tenure_years DESC;

-- 6. Employees with consecutive absent days (> X days)
-- Default threshold X = 2
WITH ordered AS (
    SELECT
        employee_id,
        attendance_date,
        is_absent,
        CASE
            WHEN is_absent = 1
                 AND LAG(is_absent, 1, 0) OVER (
                     PARTITION BY employee_id ORDER BY attendance_date
                 ) = 1
            THEN 0
            ELSE is_absent
        END AS streak_start
    FROM fact_attendance
),
streak_ids AS (
    SELECT
        employee_id,
        attendance_date,
        is_absent,
        SUM(streak_start) OVER (
            PARTITION BY employee_id ORDER BY attendance_date
        ) AS streak_id
    FROM ordered
    WHERE is_absent = 1
),
streaks AS (
    SELECT
        employee_id,
        streak_id,
        COUNT(*) AS consecutive_absent_days,
        MIN(attendance_date) AS streak_start_date,
        MAX(attendance_date) AS streak_end_date
    FROM streak_ids
    GROUP BY employee_id, streak_id
)
SELECT
    e.employee_id,
    e.employee_name,
    d.department_name,
    s.consecutive_absent_days,
    s.streak_start_date,
    s.streak_end_date
FROM streaks s
JOIN dim_employee e ON e.employee_id = s.employee_id
JOIN dim_department d ON d.department_id = e.department_id
WHERE s.consecutive_absent_days > 2
ORDER BY s.consecutive_absent_days DESC, e.employee_id;

-- 7. Attendance compliance rate per department
-- Compliance = share of records with hours_worked > 0
SELECT
    d.department_name,
    COUNT(f.attendance_id) AS total_records,
    SUM(CASE WHEN f.hours_worked > 0 THEN 1 ELSE 0 END) AS compliant_records,
    ROUND(
        1.0 * SUM(CASE WHEN f.hours_worked > 0 THEN 1 ELSE 0 END)
        / NULLIF(COUNT(f.attendance_id), 0),
        4
    ) AS compliance_rate
FROM dim_department d
JOIN dim_employee e ON e.department_id = d.department_id
JOIN fact_attendance f ON f.employee_id = e.employee_id
GROUP BY d.department_name
ORDER BY compliance_rate ASC;

-- 8. Employee turnover rate (hire / termination)
SELECT
    d.department_name,
    COUNT(*) AS headcount,
    SUM(e.is_terminated) AS terminations,
    SUM(CASE WHEN e.is_terminated = 0 THEN 1 ELSE 0 END) AS active_employees,
    ROUND(1.0 * SUM(e.is_terminated) / COUNT(*), 4) AS turnover_rate
FROM dim_employee e
JOIN dim_department d ON d.department_id = e.department_id
GROUP BY d.department_name
ORDER BY turnover_rate DESC;

-- 9. High-risk attrition employees based on absenteeism and tenure
SELECT
    e.employee_id,
    e.employee_name,
    d.department_name,
    ROUND(m.tenure_years, 2) AS tenure_years,
    ROUND(m.absenteeism_rate, 4) AS absenteeism_rate,
    m.total_absent_days,
    m.high_absenteeism_flag,
    m.attrition_risk_flag,
    m.is_terminated
FROM agg_employee_metrics m
JOIN dim_employee e ON e.employee_id = m.employee_id
JOIN dim_department d ON d.department_id = m.department_id
WHERE m.attrition_risk_flag = 1
ORDER BY m.absenteeism_rate DESC, m.tenure_years ASC;

-- 10. Department productivity metrics (attendance hours / total employees)
SELECT
    d.department_id,
    d.department_name,
    COUNT(DISTINCT e.employee_id) AS total_employees,
    ROUND(COALESCE(SUM(f.hours_worked), 0), 2) AS total_attendance_hours,
    ROUND(
        COALESCE(SUM(f.hours_worked), 0) * 1.0
        / NULLIF(COUNT(DISTINCT e.employee_id), 0),
        2
    ) AS hours_per_employee
FROM dim_department d
LEFT JOIN dim_employee e ON e.department_id = d.department_id
LEFT JOIN fact_attendance f ON f.employee_id = e.employee_id
GROUP BY d.department_id, d.department_name
ORDER BY hours_per_employee DESC;
