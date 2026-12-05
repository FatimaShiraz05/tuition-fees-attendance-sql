"""Tests for run_report.py + report.sql.

Expected answers worked out by hand from tests/fixture (month 2026-11):
  Fees:  S01 paid 150/150 PAID; S02 100/180 PARTIAL (owes 80); S03 0/200 UNPAID (its payment is for 2026-10);
         S04 150/120 OVERPAID (-30); S05 0/150 UNPAID.
         Totals: due 800.00, collected 400.00, outstanding 80+200+150 = 430.00.
  Attendance (Nov only): S01 3/4 = 75.0 OK (boundary); S02 2/4 = 50.0 LOW; S03 3/3 = 100.0 OK (Oct row ignored);
         S04 0 classes NO CLASSES; S05 1/4 = 25.0 LOW.
  Follow up: S02, S03, S04, S05 (S01 is fine).
  Problems: students 2 (duplicate s05, bad fee), payments 5 (duplicate P5, unknown S99, 2026-11-31,
         negative, month 2026-13), attendance 4 (duplicate S05 11-04, bad date, status X, unknown S77) = 11.
"""
import csv
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import run_report as rr  # noqa: E402

FIX = os.path.join(HERE, "fixture")


def cli(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "run_report.py"), *args],
                          capture_output=True, text=True)


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class TestFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db, cls.problems = rr.load(FIX)
        cls.res = rr.run(db, "2026-11")
        db.close()

    def test_fees(self):
        got = {r["student_id"]: (r["due_sen"], r["paid_sen"], r["balance_sen"], r["fee_status"]) for r in self.res["fees"]}
        self.assertEqual(got, {
            "S01": (15000, 15000, 0, "PAID"),
            "S02": (18000, 10000, 8000, "PARTIAL"),
            "S03": (20000, 0, 20000, "UNPAID"),
            "S04": (12000, 15000, -3000, "OVERPAID"),
            "S05": (15000, 0, 15000, "UNPAID"),
        })
        # sorted by biggest balance first
        self.assertEqual([r["student_id"] for r in self.res["fees"]], ["S03", "S05", "S02", "S01", "S04"])

    def test_totals(self):
        t = self.res["totals"][0]
        self.assertEqual((t["students"], t["due_sen"], t["collected_sen"], t["outstanding_sen"]),
                         (5, 80000, 40000, 43000))

    def test_attendance(self):
        got = {r["student_id"]: (r["classes"], r["present"], r["rate_pct"], r["attendance_status"])
               for r in self.res["attendance"]}
        self.assertEqual(got, {
            "S01": (4, 3, 75.0, "OK"),
            "S02": (4, 2, 50.0, "LOW"),
            "S03": (3, 3, 100.0, "OK"),
            "S04": (0, 0, None, "NO CLASSES"),
            "S05": (4, 1, 25.0, "LOW"),
        })

    def test_follow_up(self):
        got = {r["student_id"]: rr.reasons(r) for r in self.res["follow_up"]}
        self.assertEqual(got, {
            "S02": "owes RM 80.00; low attendance 2/4",
            "S03": "owes RM 200.00",
            "S04": "overpaid RM 30.00 (refund or carry forward); no classes recorded this month",
            "S05": "owes RM 150.00; low attendance 1/4",
        })

    def test_problems(self):
        by_file = {}
        for p in self.problems:
            by_file.setdefault(p["file"], []).append(p["line"])
        self.assertEqual(sorted(by_file["students.csv"]), [7, 8])
        self.assertEqual(sorted(by_file["payments.csv"]), [7, 8, 9, 10, 11])
        self.assertEqual(sorted(by_file["attendance.csv"]), [18, 19, 20, 21])
        self.assertEqual(len(self.problems), 11)
        reasons = " ".join(p["reason"] for p in self.problems)
        for word in ["duplicate student_id", "monthly_fee_rm", "duplicate payment_id", "unknown student_id 'S99'",
                     "bad paid_on date '2026-11-31'", "more than 0", "bad for_month '2026-13'",
                     "duplicate student_id + class_date", "bad class_date", "P or A", "unknown student_id 'S77'"]:
            self.assertIn(word, reasons)

    def test_other_month(self):
        db, _ = rr.load(FIX)
        res = rr.run(db, "2026-10")
        db.close()
        fees = {r["student_id"]: r["fee_status"] for r in res["fees"]}
        self.assertEqual(fees["S03"], "PAID")
        att = {r["student_id"]: (r["classes"], r["present"]) for r in res["attendance"]}
        self.assertEqual(att["S03"], (1, 1))
        self.assertEqual(att["S01"], (0, 0))


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "out")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def copy_fixture(self):
        d = os.path.join(self.tmp, "data")
        shutil.copytree(FIX, d)
        return d

    def test_full_run_and_files(self):
        r = cli(FIX, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Outstanding  RM 430.00", r.stdout)
        self.assertIn("Collected    RM 400.00", r.stdout)
        fees = {x["student_id"]: (x["balance_rm"], x["status"]) for x in read(os.path.join(self.out, "fees.csv"))}
        self.assertEqual(fees["S02"], ("80.00", "PARTIAL"))
        self.assertEqual(fees["S04"], ("-30.00", "OVERPAID"))
        self.assertEqual(len(read(os.path.join(self.out, "follow_up.csv"))), 4)
        self.assertEqual(len(read(os.path.join(self.out, "problems.csv"))), 11)
        att = {x["student_id"]: x["rate_pct"] for x in read(os.path.join(self.out, "attendance.csv"))}
        self.assertEqual(att["S04"], "")

    def test_empty_file(self):
        d = self.copy_fixture()
        open(os.path.join(d, "payments.csv"), "w").close()
        r = cli(d, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 2)
        self.assertIn("payments.csv is empty", r.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_missing_column(self):
        d = self.copy_fixture()
        with open(os.path.join(d, "attendance.csv"), "w") as f:
            f.write("student_id,class_date\nS01,2026-11-03\n")
        r = cli(d, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 2)
        self.assertIn("missing column(s): status", r.stderr)

    def test_missing_file(self):
        d = self.copy_fixture()
        os.remove(os.path.join(d, "students.csv"))
        r = cli(d, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 2)
        self.assertIn("students.csv not found", r.stderr)

    def test_bad_month_argument(self):
        for m in ["2026-13", "11-2026", "2026-1"]:
            r = cli(FIX, "--month", m, "--out", self.out)
            self.assertEqual(r.returncode, 2, m)

    def test_header_only_files(self):
        d = os.path.join(self.tmp, "blank")
        os.makedirs(d)
        for name, cols in rr.FILES.items():
            with open(os.path.join(d, name + ".csv"), "w") as f:
                f.write(",".join(cols) + "\n")
        r = cli(d, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Outstanding  RM 0.00", r.stdout)
        self.assertIn("0 students", r.stdout)

    def test_three_decimal_amount_rejected(self):
        self.assertIsNone(rr.to_sen("10.005"))
        self.assertEqual(rr.to_sen("10.5"), 1050)
        self.assertEqual(rr.to_sen("0.10"), 10)

    def test_infinity_and_nan_amounts_rejected(self):
        for text in ["Infinity", "-Infinity", "inf", "NaN", "sNaN"]:
            self.assertIsNone(rr.to_sen(text), text)

    def test_date_must_have_two_digit_month_and_day(self):
        self.assertTrue(rr.is_date("2026-11-03"))
        for text in ["2026-11-3", "2026-1-03", "26-11-03", "2026-11-31", "3/11/2026"]:
            self.assertFalse(rr.is_date(text), text)

    def test_short_date_is_a_problem_not_a_second_class(self):
        # S01 has a class on 2026-11-03 in the fixture; "2026-11-3" is the same day written short.
        d = self.copy_fixture()
        with open(os.path.join(d, "attendance.csv"), "a", newline="") as f:
            f.write("S01,2026-11-3,P\n")
        db, problems = rr.load(d)
        res = rr.run(db, "2026-11")
        db.close()
        s01 = [r for r in res["attendance"] if r["student_id"] == "S01"][0]
        self.assertEqual((s01["classes"], s01["present"]), (4, 3))  # unchanged from the fixture
        self.assertTrue(any("2026-11-3'" in p["reason"] for p in problems))

    def test_infinity_amount_is_a_problem_row_not_a_crash(self):
        d = self.copy_fixture()
        with open(os.path.join(d, "payments.csv"), "a", newline="") as f:
            f.write("P900,S02,2026-11-09,2026-11,Infinity\n")
        r = cli(d, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Outstanding  RM 430.00", r.stdout)  # same as the fixture
        self.assertIn("Problem rows 12", r.stdout)          # 11 + this one

    def test_ansi_csv_from_old_excel(self):
        d = self.copy_fixture()
        with open(os.path.join(d, "students.csv"), "ab") as f:
            f.write("S06,Zoë,Form 2,100.00\r\n".encode("cp1252"))
        r = cli(d, "--month", "2026-11", "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("6 students", r.stdout)
        names = [row["name"] for row in read(os.path.join(self.out, "fees.csv"))]
        self.assertIn("Zoë", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
