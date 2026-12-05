-- Tuition centre: students, attendance and fee payments.
-- Money is stored in sen (1 RM = 100 sen) as whole numbers, so sums are exact.

CREATE TABLE students (
    student_id      TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    level           TEXT,
    monthly_fee_sen INTEGER NOT NULL CHECK (monthly_fee_sen >= 0)
);

CREATE TABLE attendance (
    student_id TEXT NOT NULL REFERENCES students (student_id),
    class_date TEXT NOT NULL,                     -- YYYY-MM-DD
    status     TEXT NOT NULL CHECK (status IN ('P', 'A')),
    PRIMARY KEY (student_id, class_date)
);

CREATE TABLE payments (
    payment_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES students (student_id),
    paid_on    TEXT NOT NULL,                     -- YYYY-MM-DD
    for_month  TEXT NOT NULL,                     -- YYYY-MM
    amount_sen INTEGER NOT NULL CHECK (amount_sen > 0)
);
