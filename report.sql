-- Monthly report queries. :month is YYYY-MM. Each query starts with "-- name: <name>".
-- Attendance below 75 % is LOW.

-- name: fees
SELECT s.student_id,
       s.name,
       s.level,
       s.monthly_fee_sen                                   AS due_sen,
       COALESCE(SUM(p.amount_sen), 0)                      AS paid_sen,
       s.monthly_fee_sen - COALESCE(SUM(p.amount_sen), 0)  AS balance_sen,
       CASE
           WHEN COALESCE(SUM(p.amount_sen), 0) = 0 AND s.monthly_fee_sen > 0 THEN 'UNPAID'
           WHEN COALESCE(SUM(p.amount_sen), 0) < s.monthly_fee_sen          THEN 'PARTIAL'
           WHEN COALESCE(SUM(p.amount_sen), 0) = s.monthly_fee_sen          THEN 'PAID'
           ELSE 'OVERPAID'
       END                                                 AS fee_status
FROM students s
LEFT JOIN payments p
       ON p.student_id = s.student_id AND p.for_month = :month
GROUP BY s.student_id
ORDER BY balance_sen DESC, s.student_id;

-- name: attendance
SELECT s.student_id,
       s.name,
       COUNT(a.class_date)                       AS classes,
       COALESCE(SUM(a.status = 'P'), 0)          AS present,
       CASE WHEN COUNT(a.class_date) = 0 THEN NULL
            ELSE ROUND(100.0 * SUM(a.status = 'P') / COUNT(a.class_date), 1)
       END                                       AS rate_pct,
       CASE WHEN COUNT(a.class_date) = 0 THEN 'NO CLASSES'
            WHEN 100.0 * SUM(a.status = 'P') / COUNT(a.class_date) < 75 THEN 'LOW'
            ELSE 'OK'
       END                                       AS attendance_status
FROM students s
LEFT JOIN attendance a
       ON a.student_id = s.student_id AND substr(a.class_date, 1, 7) = :month
GROUP BY s.student_id
ORDER BY s.student_id;

-- name: follow_up
WITH fee AS (
    SELECT s.student_id,
           s.monthly_fee_sen - COALESCE(SUM(p.amount_sen), 0) AS balance_sen
    FROM students s
    LEFT JOIN payments p ON p.student_id = s.student_id AND p.for_month = :month
    GROUP BY s.student_id
),
att AS (
    SELECT s.student_id,
           COUNT(a.class_date)                AS classes,
           COALESCE(SUM(a.status = 'P'), 0)   AS present
    FROM students s
    LEFT JOIN attendance a ON a.student_id = s.student_id AND substr(a.class_date, 1, 7) = :month
    GROUP BY s.student_id
)
SELECT s.student_id,
       s.name,
       fee.balance_sen,
       att.classes,
       att.present,
       CASE WHEN fee.balance_sen > 0 THEN 1 ELSE 0 END                                       AS owes_fee,
       CASE WHEN fee.balance_sen < 0 THEN 1 ELSE 0 END                                       AS overpaid,
       CASE WHEN att.classes > 0 AND 100.0 * att.present / att.classes < 75 THEN 1 ELSE 0 END AS low_attendance,
       CASE WHEN att.classes = 0 THEN 1 ELSE 0 END                                           AS no_classes
FROM students s
JOIN fee ON fee.student_id = s.student_id
JOIN att ON att.student_id = s.student_id
WHERE fee.balance_sen <> 0
   OR att.classes = 0
   OR 100.0 * att.present / att.classes < 75
ORDER BY s.student_id;

-- name: totals
SELECT (SELECT COUNT(*) FROM students)                                       AS students,
       (SELECT COALESCE(SUM(monthly_fee_sen), 0) FROM students)              AS due_sen,
       (SELECT COALESCE(SUM(amount_sen), 0) FROM payments WHERE for_month = :month) AS collected_sen,
       (SELECT COALESCE(SUM(b), 0) FROM (
            SELECT s.monthly_fee_sen - COALESCE(SUM(p.amount_sen), 0) AS b
            FROM students s
            LEFT JOIN payments p ON p.student_id = s.student_id AND p.for_month = :month
            GROUP BY s.student_id) WHERE b > 0)                              AS outstanding_sen;
