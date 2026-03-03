import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "clinic_app.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    # ── Clinics ──────────────────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS clinics (
            clinic_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            clinic_name TEXT NOT NULL,
            address     TEXT,
            latitude    REAL,
            longitude   REAL,
            phone       TEXT
        )
    """)

    # ── Doctors ───────────────────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            doctor_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_name TEXT NOT NULL,
            speciality  TEXT NOT NULL,
            email       TEXT,
            phone       TEXT UNIQUE,
            clinic_id   INTEGER REFERENCES clinics(clinic_id)
        )
    """)

    # ── Doctor Roster (availability) ──────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS doctor_roster (
            roster_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id   INTEGER REFERENCES doctors(doctor_id),
            clinic_id   INTEGER REFERENCES clinics(clinic_id),
            day_of_week TEXT NOT NULL,
            start_time  TEXT NOT NULL,
            end_time    TEXT NOT NULL
        )
    """)

    # ── Patients ──────────────────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            patient_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT NOT NULL,
            email        TEXT,
            phone        TEXT UNIQUE
        )
    """)

    # ── Appointments ─────────────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id     INTEGER REFERENCES patients(patient_id),
            doctor_id      INTEGER REFERENCES doctors(doctor_id),
            clinic_id      INTEGER REFERENCES clinics(clinic_id),
            appt_date      TEXT NOT NULL,
            appt_time      TEXT NOT NULL,
            op_fee         REAL DEFAULT 0.0,
            op_status      TEXT DEFAULT 'PENDING',
            status         TEXT DEFAULT 'BOOKED',
            created_at     TEXT DEFAULT (datetime('now','localtime'))
        )
    """)

    conn.commit()

    # ── Seed if empty ─────────────────────────────────────────────────────────
    if cur.execute("SELECT COUNT(*) FROM clinics").fetchone()[0] == 0:
        _seed(cur)
        conn.commit()

    conn.close()


def _seed(cur):
    # Clinics
    clinics = [
        ("Apollo Clinic - Banjara Hills", "Road No.2, Banjara Hills, Hyderabad", 17.4156, 78.4347, "040-23456789"),
        ("Fortis Hospital - Begumpet",    "Begumpet, Hyderabad",                 17.4400, 78.4700, "040-33456789"),
        ("Care Hospital - Nampally",      "Nampally, Hyderabad",                 17.3850, 78.4750, "040-43456789"),
        ("KIMS Hospital - Secunderabad",  "Minister Road, Secunderabad",         17.4399, 78.5000, "040-53456789"),
        ("Yashoda Hospital - Somajiguda", "Somajiguda, Hyderabad",               17.4220, 78.4580, "040-63456789"),
        ("lokesh Hospital - Somajiguda", "Somajiguda, Hyderabad",               17.4220, 78.4580, "040-63456789"),
    ]
    cur.executemany(
        "INSERT INTO clinics (clinic_name,address,latitude,longitude,phone) VALUES (?,?,?,?,?)",
        clinics,
    )

    # Doctors (clinic_id 1-5)
    doctors = [
        # Apollo
        ("Dr. Ananya Sharma",   "Cardiology",        "ananya@apollo.com",   "9000000001", 1),
        ("Dr. Ravi Kumar",      "General Physician",  "ravi@apollo.com",     "9000000002", 1),
        ("Dr. Priya Mehta",     "Pediatrics",         "priya@apollo.com",    "9000000003", 1),
        # Fortis
        ("Dr. Suresh Babu",     "Orthopedics",        "suresh@fortis.com",   "9000000004", 2),
        ("Dr. Lakshmi Rao",     "Gynecology",         "lakshmi@fortis.com",  "9000000005", 2),
        ("Dr. Kiran Reddy",     "Cardiology",         "kiran@fortis.com",    "9000000006", 2),
        # Care
        ("Dr. Meena Joshi",     "Neurology",          "meena@care.com",      "9000000007", 3),
        ("Dr. Arun Patel",      "General Physician",  "arun@care.com",       "9000000008", 3),
        # KIMS
        ("Dr. Swathi Nair",     "Dermatology",        "swathi@kims.com",     "9000000009", 4),
        ("Dr. Rajesh Singh",    "Orthopedics",        "rajesh@kims.com",     "9000000010", 4),
        # Yashoda
        ("Dr. Divya Iyer",      "Pediatrics",         "divya@yashoda.com",   "9000000011", 5),
        ("Dr. Venkat Prasad",   "General Physician",  "venkat@yashoda.com",  "9000000012", 5),
        # Homeopathy & Ayurvedic
        ("Dr. Harish Sharma",   "Homeopathy",         "harish@apollo.com",   "9000000013", 1),
        ("Dr. Sridevi Nair",    "Ayurvedic",          "sridevi@yashoda.com", "9000000014", 5),
    ]
    cur.executemany(
        "INSERT INTO doctors (doctor_name,speciality,email,phone,clinic_id) VALUES (?,?,?,?,?)",
        doctors,
    )

    # Roster  doctor_id, clinic_id, day, start, end
    roster = [
        (1, 1, "Monday",    "09:00", "13:00"),
        (1, 1, "Wednesday", "09:00", "13:00"),
        (1, 1, "Friday",    "09:00", "13:00"),
        (2, 1, "Tuesday",   "10:00", "14:00"),
        (2, 1, "Thursday",  "10:00", "14:00"),
        (3, 1, "Monday",    "14:00", "18:00"),
        (3, 1, "Saturday",  "09:00", "12:00"),
        (4, 2, "Monday",    "09:00", "13:00"),
        (4, 2, "Wednesday", "09:00", "13:00"),
        (5, 2, "Tuesday",   "11:00", "15:00"),
        (5, 2, "Thursday",  "11:00", "15:00"),
        (6, 2, "Friday",    "09:00", "14:00"),
        (7, 3, "Monday",    "09:00", "12:00"),
        (7, 3, "Thursday",  "09:00", "12:00"),
        (8, 3, "Tuesday",   "10:00", "16:00"),
        (8, 3, "Friday",    "10:00", "16:00"),
        (9, 4, "Wednesday", "09:00", "13:00"),
        (9, 4, "Saturday",  "09:00", "12:00"),
        (10, 4, "Monday",   "14:00", "18:00"),
        (10, 4, "Friday",   "09:00", "13:00"),
        (11, 5, "Tuesday",  "09:00", "13:00"),
        (11, 5, "Thursday", "09:00", "13:00"),
        (12, 5, "Monday",   "10:00", "14:00"),
        (12, 5, "Wednesday","10:00", "14:00"),
        (12, 5, "Friday",   "10:00", "14:00"),
        # Dr. Harish Sharma – Homeopathy (doctor_id=13) at Apollo
        (13, 1, "Monday",    "10:00", "13:00"),
        (13, 1, "Wednesday", "10:00", "13:00"),
        (13, 1, "Saturday",  "09:00", "12:00"),
        # Dr. Sridevi Nair – Ayurvedic (doctor_id=14) at Yashoda
        (14, 5, "Tuesday",   "09:00", "13:00"),
        (14, 5, "Thursday",  "09:00", "13:00"),
        (14, 5, "Saturday",  "09:00", "12:00"),
    ]
    cur.executemany(
        "INSERT INTO doctor_roster (doctor_id,clinic_id,day_of_week,start_time,end_time) VALUES (?,?,?,?,?)",
        roster,
    )

    # Sample patients
    patients = [
        ("Lokesh Nemala",  "lokesh@email.com", "9876543210"),
        ("Preethi Reddy",  "preethi@email.com","9876543211"),
        ("Aakash Gupta",   "aakash@email.com", "9876543212"),
    ]
    cur.executemany(
        "INSERT INTO patients (patient_name,email,phone) VALUES (?,?,?)",
        patients,
    )
