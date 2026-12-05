"""Tuition centre monthly fees and attendance check.

Loads students.csv, attendance.csv and payments.csv from a folder into an
in-memory SQLite database (schema.sql), runs the queries in report.sql for one
month, and writes CSV files to an output folder.

Usage:
  python run_report.py DATA_FOLDER --month YYYY-MM --out OUTPUT_FOLDER
"""
import argparse
import csv
import io
import os
import re
import sqlite3
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {
    "students": ["student_id", "name", "level", "monthly_fee_rm"],
    "attendance": ["student_id", "class_date", "status"],
    "payments": ["payment_id", "student_id", "paid_on", "for_month", "amount_rm"],
}
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class InputError(Exception):
    pass


def read_csv(folder, name):
    path = os.path.join(folder, name + ".csv")
    if not os.path.exists(path):
        raise InputError(f"{name}.csv not found in {folder}")
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            text = f.read()
    except UnicodeDecodeError:
        # Older Excel versions save CSV in the Windows (ANSI) code page.
        with open(path, newline="", encoding="cp1252", errors="replace") as f:
            text = f.read()
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration:
        raise InputError(f"{name}.csv is empty")
    header = [h.strip().lower() for h in header]
    missing = [c for c in FILES[name] if c not in header]
    if missing:
        raise InputError(f"{name}.csv is missing column(s): {', '.join(missing)}")
    rows = []
    for line_no, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue  # skip blank lines
        row = {h: (values[i].strip() if i < len(values) else "") for i, h in enumerate(header)}
        rows.append((line_no, row))
    return rows


def to_sen(text):
    try:
        d = Decimal(text)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None  # Infinity or NaN
    if d != d.quantize(Decimal("0.01")):
        return None  # more than 2 decimals
    return int(d * 100)


def is_date(text):
    # Strict YYYY-MM-DD: "2026-11-3" would otherwise pass and count a class twice.
    if not DATE_RE.match(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def load(folder):
    """Validate rows, return (db connection, problems list)."""
    data = {n: read_csv(folder, n) for n in FILES}
    db = sqlite3.connect(":memory:")
    with open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as f:
        db.executescript(f.read())
    problems = []

    def bad(file, line, row, reason):
        problems.append({"file": file + ".csv", "line": line, "data": " | ".join(row.values()), "reason": reason})

    ids = set()
    for line, r in data["students"]:
        sid, fee = r["student_id"].upper(), to_sen(r["monthly_fee_rm"])
        if not sid or not r["name"]:
            bad("students", line, r, "student_id or name is empty")
        elif sid in ids:
            bad("students", line, r, "duplicate student_id (first row kept)")
        elif fee is None or fee < 0:
            bad("students", line, r, f"monthly_fee_rm is not a valid amount ('{r['monthly_fee_rm']}')")
        else:
            ids.add(sid)
            db.execute("INSERT INTO students VALUES (?,?,?,?)", (sid, r["name"], r["level"], fee))

    seen_att = set()
    for line, r in data["attendance"]:
        sid, day, st = r["student_id"].upper(), r["class_date"], r["status"].upper()
        if sid not in ids:
            bad("attendance", line, r, f"unknown student_id '{r['student_id']}'")
        elif not is_date(day):
            bad("attendance", line, r, f"bad class_date '{day}' (use YYYY-MM-DD)")
        elif st not in ("P", "A"):
            bad("attendance", line, r, f"status must be P or A, got '{r['status']}'")
        elif (sid, day) in seen_att:
            bad("attendance", line, r, "duplicate student_id + class_date (first row kept)")
        else:
            seen_att.add((sid, day))
            db.execute("INSERT INTO attendance VALUES (?,?,?)", (sid, day, st))

    pay_ids = set()
    for line, r in data["payments"]:
        pid, sid, amt = r["payment_id"].upper(), r["student_id"].upper(), to_sen(r["amount_rm"])
        if not pid:
            bad("payments", line, r, "payment_id is empty")
        elif pid in pay_ids:
            bad("payments", line, r, "duplicate payment_id (first row kept)")
        elif sid not in ids:
            bad("payments", line, r, f"unknown student_id '{r['student_id']}'")
        elif not is_date(r["paid_on"]):
            bad("payments", line, r, f"bad paid_on date '{r['paid_on']}' (use YYYY-MM-DD)")
        elif not MONTH_RE.match(r["for_month"]):
            bad("payments", line, r, f"bad for_month '{r['for_month']}' (use YYYY-MM)")
        elif amt is None or amt <= 0:
            bad("payments", line, r, f"amount_rm must be more than 0 ('{r['amount_rm']}')")
        else:
            pay_ids.add(pid)
            db.execute("INSERT INTO payments VALUES (?,?,?,?,?)", (pid, sid, r["paid_on"], r["for_month"], amt))
    db.commit()
    return db, problems


def queries():
    with open(os.path.join(HERE, "report.sql"), encoding="utf-8") as f:
        text = f.read()
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def run(db, month):
    q = queries()
    out = {}
    for name in ("fees", "attendance", "follow_up", "totals"):
        cur = db.execute(q[name], {"month": month})
        cols = [c[0] for c in cur.description]
        out[name] = [dict(zip(cols, row)) for row in cur.fetchall()]
    return out


def rm(sen):
    return f"{Decimal(sen) / 100:.2f}"


def reasons(r):
    out = []
    if r["owes_fee"]:
        out.append(f"owes RM {rm(r['balance_sen'])}")
    if r["overpaid"]:
        out.append(f"overpaid RM {rm(-r['balance_sen'])} (refund or carry forward)")
    if r["low_attendance"]:
        out.append(f"low attendance {r['present']}/{r['classes']}")
    if r["no_classes"]:
        out.append("no classes recorded this month")
    return "; ".join(out)


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def save(res, problems, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    write_csv(os.path.join(out_dir, "fees.csv"),
              ["student_id", "name", "level", "due_rm", "paid_rm", "balance_rm", "status"],
              [[r["student_id"], r["name"], r["level"], rm(r["due_sen"]), rm(r["paid_sen"]),
                rm(r["balance_sen"]), r["fee_status"]] for r in res["fees"]])
    write_csv(os.path.join(out_dir, "attendance.csv"),
              ["student_id", "name", "classes", "present", "rate_pct", "status"],
              [[r["student_id"], r["name"], r["classes"], r["present"],
                "" if r["rate_pct"] is None else r["rate_pct"], r["attendance_status"]] for r in res["attendance"]])
    write_csv(os.path.join(out_dir, "follow_up.csv"), ["student_id", "name", "reason"],
              [[r["student_id"], r["name"], reasons(r)] for r in res["follow_up"]])
    write_csv(os.path.join(out_dir, "problems.csv"), ["file", "line", "data", "reason"],
              [[p["file"], p["line"], p["data"], p["reason"]] for p in problems])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tuition fees and attendance monthly check")
    ap.add_argument("data_folder")
    ap.add_argument("--month", required=True, help="YYYY-MM")
    ap.add_argument("--out", default="output")
    a = ap.parse_args(argv)
    if not MONTH_RE.match(a.month):
        print("ERROR: --month must be YYYY-MM", file=sys.stderr)
        return 2
    try:
        db, problems = load(a.data_folder)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    try:
        res = run(db, a.month)
    finally:
        db.close()
    save(res, problems, a.out)
    t = res["totals"][0]
    print(f"Month {a.month}: {t['students']} students")
    print(f"  Fees due     RM {rm(t['due_sen'])}")
    print(f"  Collected    RM {rm(t['collected_sen'])}")
    print(f"  Outstanding  RM {rm(t['outstanding_sen'])}")
    print(f"  Follow up    {len(res['follow_up'])} students")
    print(f"  Problem rows {len(problems)} (see problems.csv)")
    print(f"Saved to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
