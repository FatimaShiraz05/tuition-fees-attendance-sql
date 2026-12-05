# Tuition fees and attendance check (SQL)

**For:** small tuition centres that keep student lists, attendance and fee receipts in spreadsheets.

**All data here is fictional.** Students are named "Student Alpha", "Student Bravo" and so on.

## Problem
At the end of each month the admin must find who has not paid, who paid too much, and which students keep missing class (so parents can be called). Doing this by hand across three sheets is slow and mistakes are common.

## What it does
1. Reads three CSV files from one folder: `students.csv`, `attendance.csv`, `payments.csv`.
2. Checks every row. Bad rows go to `problems.csv` with the reason (unknown student, duplicate receipt, duplicate attendance, bad date, bad month, status not P/A, zero, negative or non-number amount, more than 2 decimals). Dates must be written in full as YYYY-MM-DD.
3. Loads good rows into an in-memory SQLite database (`schema.sql`). Money is stored in sen as whole numbers, so totals are exact.
4. Runs the SQL in `report.sql` for one month and writes to the output folder:
   - `fees.csv` – due, paid, balance and PAID / PARTIAL / UNPAID / OVERPAID per student, biggest balance first
   - `attendance.csv` – classes, present, rate %, OK / LOW (below 75 %) / NO CLASSES
   - `follow_up.csv` – only students who need action, with a plain reason ("owes RM 80.00; low attendance 1/4")
   - `problems.csv`

The SQL is in its own file so it can be read, checked and changed without touching the Python.

Input columns:
- `students.csv`: `student_id, name, level, monthly_fee_rm`
- `attendance.csv`: `student_id, class_date (YYYY-MM-DD), status (P or A)`
- `payments.csv`: `payment_id, student_id, paid_on (YYYY-MM-DD), for_month (YYYY-MM), amount_rm`

## How to run
Needs Python 3. It uses only the standard library, so there is nothing to install.
```
python run_report.py sample_data --month 2026-11 --out output
```
Real output (2026-12-06):
```
Month 2026-11: 8 students
  Fees due     RM 1410.00
  Collected    RM 1420.00
  Outstanding  RM 240.00
  Follow up    4 students
  Problem rows 1 (see problems.csv)
```
Collected is more than due because one fictional student paid twice (two receipts); the tool marks that student OVERPAID. The 1 problem row is a receipt number used twice, on purpose.

If a file is missing, empty or misses a column, or `--month` is not `YYYY-MM`, it stops with exit code 2 and a clear message and writes nothing.

## Tests
```
python -m unittest discover -s tests -v
```
Result on 2026-12-06: **18 tests, all passed.** Expected values were worked out by hand from `tests/fixture/` (written at the top of the test file). Covered: all four fee statuses, totals, 75 % boundary, a payment for another month, a student with no classes, 11 bad rows across the 3 files (duplicates, unknown students, 2026-11-31, month 2026-13, negative amount, status X), empty file, missing column, missing file, bad `--month`, header-only files, amounts with 3 decimals, "Infinity" or "NaN" as an amount, a date written short ("2026-11-3", which would otherwise count the same class twice), and a CSV saved by older Excel in the Windows (ANSI) encoding.

## Limits
- Every student on the list is charged the full monthly fee; no discounts, sibling rates, new joiners mid-month or leavers.
- A payment counts only for the month written in `for_month`; it is not moved to the next month automatically.
- Attendance has only P and A (no "excused" or "late").
- The 75 % threshold is fixed in `report.sql`.
- It makes CSV files, not a formatted Excel or a message to parents.
