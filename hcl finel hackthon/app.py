from flask import Flask, request, jsonify
from flask_cors import CORS
from database import get_db, init_db
import math
import numpy as np
import pandas as pd
from datetime import datetime, date
from data_pipeline import (
    run_pipeline,
    get_attendance_analytics,
    get_descriptive_stats,
    haversine_vectorised,
)

app = Flask(__name__)
CORS(app)

# ── Haversine distance (km) ───────────────────────────────────────────────────
def haversine(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat/2)**2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon/2)**2)
    return R * 2 * math.asin(math.sqrt(a))


# ══════════════════════════════════════════════════════════════════════════════
#  CLINICS
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/api/clinics", methods=["GET"])
def get_clinics():
    """Return all clinics with doctors. Uses NumPy vectorised Haversine when lat/lon given."""
    pat_lat = request.args.get("lat", type=float)
    pat_lon = request.args.get("lon", type=float)

    db      = get_db()
    clinics = db.execute("SELECT * FROM clinics").fetchall()

    # ── NumPy vectorised distance computation ─────────────────────────────────
    clinic_list = [dict(c) for c in clinics]
    if pat_lat is not None and pat_lon is not None:
        lats = np.array([c["latitude"] for c in clinic_list], dtype=float)
        lons = np.array([c["longitude"] for c in clinic_list], dtype=float)
        dists = haversine_vectorised(pat_lat, pat_lon, lats, lons)
        for i, c in enumerate(clinic_list):
            c["distance_km"] = round(float(dists[i]), 2)
        clinic_list.sort(key=lambda x: x["distance_km"])
    else:
        for c in clinic_list:
            c["distance_km"] = None

    result = []
    for c in clinic_list:
        doctors = db.execute(
            """SELECT d.doctor_id, d.doctor_name, d.speciality, d.phone,
                      r.day_of_week, r.start_time, r.end_time
               FROM doctors d
               JOIN doctor_roster r ON d.doctor_id = r.doctor_id
               WHERE r.clinic_id = ?
               ORDER BY d.speciality, r.day_of_week""",
            (c["clinic_id"],),
        ).fetchall()
        c["doctors"] = [
            {
                "doctor_id":   d["doctor_id"],
                "doctor_name": d["doctor_name"],
                "speciality":  d["speciality"],
                "phone":       d["phone"],
                "day":         d["day_of_week"],
                "start_time":  d["start_time"],
                "end_time":    d["end_time"],
            }
            for d in doctors
        ]
        result.append(c)

    db.close()
    return jsonify(result)



# ══════════════════════════════════════════════════════════════════════════════
#  DOCTORS  (Add / Update / Roster management)
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/api/doctors", methods=["GET"])
def get_doctors():
    """Return doctors, optionally filtered by clinic_id."""
    clinic_id = request.args.get("clinic_id", type=int)
    db = get_db()
    if clinic_id:
        rows = db.execute(
            """SELECT d.*, GROUP_CONCAT(r.day_of_week) as days
               FROM doctors d
               LEFT JOIN doctor_roster r ON d.doctor_id = r.doctor_id AND r.clinic_id = ?
               WHERE d.clinic_id = ?
               GROUP BY d.doctor_id""",
            (clinic_id, clinic_id)
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM doctors").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/doctors", methods=["POST"])
def add_doctor():
    """Add a new doctor — validates phone (10 digits), email format, no duplicate phone."""
    import re
    data      = request.json
    name      = (data.get("doctor_name") or "").strip()
    speciality= (data.get("speciality")  or "").strip()
    clinic_id = data.get("clinic_id")
    email     = (data.get("email") or "").strip().lower()
    phone     = (data.get("phone") or "").strip()
    schedules = data.get("schedules", [])

    # ── Required fields ────────────────────────────────────────────────
    if not name or not speciality or not clinic_id:
        return jsonify({"error": "doctor_name, speciality, and clinic_id are required"}), 400

    # ── Phone: exactly 10 digits ───────────────────────────────────────
    if phone and not re.fullmatch(r"\d{10}", phone):
        return jsonify({"error": "Phone must be exactly 10 digits (e.g. 9000000001)"}), 400

    # ── Email: basic format check ──────────────────────────────────────
    EMAIL_RE = re.compile(r"^[\w.\-+]+@[\w.\-]+\.\w{2,}$")
    if email and not EMAIL_RE.match(email):
        return jsonify({"error": f"Invalid email format: {email}"}), 400

    db = get_db()

    # ── Duplicate phone check ──────────────────────────────────────────
    if phone:
        dup = db.execute("SELECT doctor_name FROM doctors WHERE phone=?", (phone,)).fetchone()
        if dup:
            db.close()
            return jsonify({"error": f"Phone {phone} already registered to {dup['doctor_name']}"}), 409

    try:
        cur = db.execute(
            "INSERT INTO doctors (doctor_name,speciality,email,phone,clinic_id) VALUES (?,?,?,?,?)",
            (name, speciality, email, phone, clinic_id)
        )
    except __import__('sqlite3').IntegrityError:
        db.close()
        return jsonify({"error": f"Phone {phone} is already registered to another doctor."}), 409

    doctor_id = cur.lastrowid
    for s in schedules:
        day, start, end = s.get("day_of_week"), s.get("start_time"), s.get("end_time")
        if day and start and end:
            db.execute(
                "INSERT INTO doctor_roster (doctor_id,clinic_id,day_of_week,start_time,end_time) VALUES (?,?,?,?,?)",
                (doctor_id, clinic_id, day, start, end)
            )
    db.commit()
    db.close()
    return jsonify({"doctor_id": doctor_id, "doctor_name": name, "message": "Doctor added successfully!"}), 201



@app.route("/api/doctors/<int:doctor_id>", methods=["PATCH"])
def update_doctor(doctor_id):
    """Update doctor name, speciality, email, or phone."""
    data = request.json
    db   = get_db()

    doc = db.execute("SELECT * FROM doctors WHERE doctor_id=?", (doctor_id,)).fetchone()
    if not doc:
        db.close()
        return jsonify({"error": "Doctor not found"}), 404

    fields, values = [], []
    for col in ["doctor_name", "speciality", "email", "phone"]:
        if col in data and data[col] is not None:
            fields.append(f"{col}=?")
            values.append(str(data[col]).strip())

    if not fields:
        db.close()
        return jsonify({"error": "No updatable fields provided"}), 400

    values.append(doctor_id)
    db.execute(f"UPDATE doctors SET {', '.join(fields)} WHERE doctor_id=?", values)
    db.commit()
    updated = db.execute("SELECT * FROM doctors WHERE doctor_id=?", (doctor_id,)).fetchone()
    db.close()
    return jsonify(dict(updated))


@app.route("/api/roster", methods=["POST"])
def add_roster():
    """Add a new schedule (day/time) for a doctor at a clinic."""
    data      = request.json
    doctor_id = data.get("doctor_id")
    clinic_id = data.get("clinic_id")
    day       = (data.get("day_of_week") or "").strip()
    start     = (data.get("start_time")  or "").strip()
    end       = (data.get("end_time")    or "").strip()

    if not all([doctor_id, clinic_id, day, start, end]):
        return jsonify({"error": "doctor_id, clinic_id, day_of_week, start_time, end_time are required"}), 400

    db = get_db()
    # Prevent duplicate roster entry
    existing = db.execute(
        "SELECT 1 FROM doctor_roster WHERE doctor_id=? AND clinic_id=? AND day_of_week=?",
        (doctor_id, clinic_id, day)
    ).fetchone()
    if existing:
        db.close()
        return jsonify({"error": f"Roster already exists for this doctor on {day}"}), 409

    cur = db.execute(
        "INSERT INTO doctor_roster (doctor_id,clinic_id,day_of_week,start_time,end_time) VALUES (?,?,?,?,?)",
        (doctor_id, clinic_id, day, start, end)
    )
    db.commit()
    db.close()
    return jsonify({"roster_id": cur.lastrowid, "message": f"Schedule added for {day}"}), 201


@app.route("/api/roster/<int:roster_id>", methods=["DELETE"])
def delete_roster(roster_id):
    """Remove a specific roster/schedule entry."""
    db = get_db()
    row = db.execute("SELECT * FROM doctor_roster WHERE roster_id=?", (roster_id,)).fetchone()
    if not row:
        db.close()
        return jsonify({"error": "Roster entry not found"}), 404
    db.execute("DELETE FROM doctor_roster WHERE roster_id=?", (roster_id,))
    db.commit()
    db.close()
    return jsonify({"message": "Schedule removed successfully"})


# ══════════════════════════════════════════════════════════════════════════════
#  PATIENTS
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/api/patients", methods=["GET"])
def get_patients():
    db = get_db()
    rows = db.execute("SELECT * FROM patients").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/patients", methods=["POST"])
def create_patient():
    import re
    data  = request.json
    name  = (data.get("patient_name") or "").strip()
    email = (data.get("email")        or "").strip().lower()
    phone = (data.get("phone")        or "").strip()

    if not name:
        return jsonify({"error": "patient_name is required"}), 400

    # ── Phone: exactly 10 digits ───────────────────────────────────────
    if phone and not re.fullmatch(r"\d{10}", phone):
        return jsonify({"error": "Phone must be exactly 10 digits (e.g. 9876543210)"}), 400

    # ── Email: valid format ────────────────────────────────────────────
    EMAIL_RE = re.compile(r"^[\w.\-+]+@[\w.\-]+\.\w{2,}$")
    if email and not EMAIL_RE.match(email):
        return jsonify({"error": f"Invalid email format: {email}"}), 400

    db = get_db()

    # ── Duplicate phone check ──────────────────────────────────────────
    if phone:
        dup = db.execute("SELECT patient_name FROM patients WHERE phone=?", (phone,)).fetchone()
        if dup:
            db.close()
            return jsonify({"error": f"Phone {phone} already registered to {dup['patient_name']}"}), 409

    try:
        cur = db.execute(
            "INSERT INTO patients (patient_name,email,phone) VALUES (?,?,?)",
            (name, email, phone)
        )
    except __import__('sqlite3').IntegrityError:
        db.close()
        return jsonify({"error": f"Phone {phone} is already registered to another patient."}), 409

    db.commit()
    pid = cur.lastrowid
    db.close()
    return jsonify({"patient_id": pid, "patient_name": name}), 201



# ══════════════════════════════════════════════════════════════════════════════
#  SLOTS
# ══════════════════════════════════════════════════════════════════════════════

def _generate_slots(start_time: str, end_time: str):
    """Generate 15-minute slots between start and end time strings (HH:MM)."""
    slots = []
    sh, sm = map(int, start_time.split(":"))
    eh, em = map(int, end_time.split(":"))
    total_start = sh * 60 + sm
    total_end   = eh * 60 + em
    t = total_start
    while t < total_end:
        hh, mm = divmod(t, 60)
        slots.append(f"{hh:02d}:{mm:02d}")
        t += 15
    return slots


@app.route("/api/slots", methods=["GET"])
def get_slots():
    """
    Returns 15-minute slots for a doctor on a given date,
    excluding already booked slots.
    """
    doctor_id = request.args.get("doctor_id", type=int)
    clinic_id = request.args.get("clinic_id", type=int)
    appt_date = request.args.get("date")

    if not (doctor_id and clinic_id and appt_date):
        return jsonify({"error": "doctor_id, clinic_id, date are required"}), 400

    try:
        dt = datetime.strptime(appt_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    day_name = dt.strftime("%A")  # e.g. Monday

    db = get_db()

    # Find roster for this doctor+clinic+day
    roster = db.execute(
        """SELECT start_time, end_time FROM doctor_roster
           WHERE doctor_id=? AND clinic_id=? AND day_of_week=?""",
        (doctor_id, clinic_id, day_name),
    ).fetchone()

    if not roster:
        db.close()
        return jsonify({"slots": [], "message": f"Doctor not available on {day_name}"}), 200

    all_slots = _generate_slots(roster["start_time"], roster["end_time"])

    # Get already booked slots
    booked = db.execute(
        """SELECT appt_time FROM appointments
           WHERE doctor_id=? AND clinic_id=? AND appt_date=?
             AND status NOT IN ('CANCELLED','NOSHOW')""",
        (doctor_id, clinic_id, appt_date),
    ).fetchall()
    booked_times = {r["appt_time"] for r in booked}

    db.close()

    available = [s for s in all_slots if s not in booked_times]
    return jsonify({
        "day": day_name,
        "start_time": roster["start_time"],
        "end_time":   roster["end_time"],
        "slots":      available,
        "booked":     list(booked_times),
    })


# ══════════════════════════════════════════════════════════════════════════════
#  APPOINTMENTS
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/api/appointments", methods=["POST"])
def book_appointment():
    data = request.json
    required = ["patient_id", "doctor_id", "clinic_id", "appt_date", "appt_time"]
    for f in required:
        if not data.get(f):
            return jsonify({"error": f"{f} is required"}), 400

    patient_id = data["patient_id"]
    doctor_id  = data["doctor_id"]
    clinic_id  = data["clinic_id"]
    appt_date  = data["appt_date"]
    appt_time  = data["appt_time"]
    op_fee     = data.get("op_fee", 0.0)
    op_status  = data.get("op_status", "PENDING")

    # Validate date
    try:
        dt = datetime.strptime(appt_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date. Use YYYY-MM-DD"}), 400

    today = date.today()
    if dt.date() < today:
        return jsonify({"error": "Cannot book appointments in the past"}), 400

    # Validate 15-min slot
    try:
        h, m = map(int, appt_time.split(":"))
    except ValueError:
        return jsonify({"error": "Invalid time. Use HH:MM"}), 400
    if m % 15 != 0:
        return jsonify({"error": "Time must be on a 15-minute boundary (e.g. 09:00, 09:15)"}), 400

    db = get_db()

    # Check duplicate slot
    existing = db.execute(
        """SELECT 1 FROM appointments
           WHERE doctor_id=? AND clinic_id=? AND appt_date=? AND appt_time=?
             AND status NOT IN ('CANCELLED','NOSHOW')""",
        (doctor_id, clinic_id, appt_date, appt_time),
    ).fetchone()
    if existing:
        db.close()
        return jsonify({"error": "This slot is already booked"}), 409

    cur = db.execute(
        """INSERT INTO appointments
           (patient_id,doctor_id,clinic_id,appt_date,appt_time,op_fee,op_status,status)
           VALUES (?,?,?,?,?,?,?,?)""",
        (patient_id, doctor_id, clinic_id, appt_date, appt_time, op_fee, op_status, "BOOKED"),
    )
    db.commit()
    appt_id = cur.lastrowid
    db.close()

    return jsonify({"appointment_id": appt_id, "status": "BOOKED", "message": "Appointment booked successfully!"}), 201


@app.route("/api/appointments", methods=["GET"])
def get_appointments():
    """Get all appointments with patient, doctor, clinic details."""
    patient_id = request.args.get("patient_id")
    clinic_id  = request.args.get("clinic_id")
    appt_date  = request.args.get("date")
    db = get_db()

    query = """
        SELECT a.*,
               p.patient_name, p.phone as patient_phone,
               d.doctor_name, d.speciality,
               c.clinic_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.patient_id
        JOIN doctors  d ON a.doctor_id  = d.doctor_id
        JOIN clinics  c ON a.clinic_id  = c.clinic_id
        WHERE 1=1
    """
    params = []
    if patient_id:
        query += " AND a.patient_id = ?"
        params.append(patient_id)
    if clinic_id:
        query += " AND a.clinic_id = ?"
        params.append(clinic_id)
    if appt_date:
        query += " AND a.appt_date = ?"
        params.append(appt_date)
    query += " ORDER BY a.appt_date DESC, a.appt_time DESC"

    rows = db.execute(query, params).fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/admin/stats", methods=["GET"])
def admin_stats():
    """Clinic admin dashboard stats: attendance %, status counts, revenue."""
    clinic_id = request.args.get("clinic_id", type=int)
    appt_date = request.args.get("date")
    if not clinic_id:
        return jsonify({"error": "clinic_id is required"}), 400

    db = get_db()

    # Build date filter
    date_filter = ""
    params_base = [clinic_id]
    if appt_date:
        date_filter = " AND appt_date = ?"
        params_base.append(appt_date)

    row = db.execute(f"""
        SELECT
          COUNT(*) as total,
          SUM(CASE WHEN status='COMPLETED'  THEN 1 ELSE 0 END) as completed,
          SUM(CASE WHEN status='CANCELLED'  THEN 1 ELSE 0 END) as cancelled,
          SUM(CASE WHEN status='NOSHOW'     THEN 1 ELSE 0 END) as noshow,
          SUM(CASE WHEN status='BOOKED'     THEN 1 ELSE 0 END) as booked,
          SUM(CASE WHEN op_status='PAID'    THEN op_fee ELSE 0 END) as revenue_collected,
          SUM(op_fee) as revenue_total
        FROM appointments
        WHERE clinic_id=? {date_filter}
    """, params_base).fetchone()

    total     = row["total"] or 0
    completed = row["completed"] or 0
    attendance_pct = round((completed / total * 100), 1) if total > 0 else 0

    # Today's upcoming appointments
    today = date.today().isoformat()
    upcoming = db.execute("""
        SELECT a.appointment_id, a.appt_time, a.status,
               p.patient_name, d.doctor_name, d.speciality
        FROM appointments a
        JOIN patients p ON a.patient_id=p.patient_id
        JOIN doctors  d ON a.doctor_id=d.doctor_id
        WHERE a.clinic_id=? AND a.appt_date=? AND a.status='BOOKED'
        ORDER BY a.appt_time
    """, (clinic_id, appt_date or today)).fetchall()

    db.close()
    return jsonify({
        "total": total,
        "completed": completed,
        "cancelled": row["cancelled"] or 0,
        "noshow": row["noshow"] or 0,
        "booked": row["booked"] or 0,
        "attendance_pct": attendance_pct,
        "revenue_collected": row["revenue_collected"] or 0,
        "revenue_total": row["revenue_total"] or 0,
        "upcoming": [dict(u) for u in upcoming],
    })


@app.route("/api/appointments/<int:appt_id>", methods=["PATCH"])
def update_appointment(appt_id):
    """Update status, op_fee, op_status of an appointment."""
    data = request.json
    db = get_db()

    appt = db.execute("SELECT * FROM appointments WHERE appointment_id=?", (appt_id,)).fetchone()
    if not appt:
        db.close()
        return jsonify({"error": "Appointment not found"}), 404

    fields = []
    values = []

    if "status" in data:
        new_status = data["status"].upper()
        valid_transitions = {"BOOKED": ["COMPLETED", "CANCELLED", "NOSHOW"]}
        current = appt["status"]
        if current == "BOOKED" and new_status not in valid_transitions.get(current, []):
            db.close()
            return jsonify({"error": f"Cannot transition from {current} to {new_status}"}), 400
        fields.append("status=?"); values.append(new_status)

    if "op_fee" in data:
        fields.append("op_fee=?"); values.append(data["op_fee"])

    if "op_status" in data:
        fields.append("op_status=?"); values.append(data["op_status"])

    if not fields:
        db.close()
        return jsonify({"error": "Nothing to update"}), 400

    values.append(appt_id)
    db.execute(f"UPDATE appointments SET {', '.join(fields)} WHERE appointment_id=?", values)
    db.commit()

    updated = db.execute(
        """SELECT a.*, p.patient_name, d.doctor_name, c.clinic_name
           FROM appointments a
           JOIN patients p ON a.patient_id=p.patient_id
           JOIN doctors d ON a.doctor_id=d.doctor_id
           JOIN clinics c ON a.clinic_id=c.clinic_id
           WHERE a.appointment_id=?""", (appt_id,)
    ).fetchone()
    db.close()
    return jsonify(dict(updated))



# ══════════════════════════════════════════════════════════════════════════════
#  PANDAS DATA PIPELINE ENDPOINTS
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/api/pipeline", methods=["POST"])
def run_data_pipeline():
    """
    Triggers the Pandas ETL pipeline:
    - Reads CSV files from /data/
    - Validates with Pandas (nulls, format, duplicates)
    - Inserts clean data into SQLite
    Returns per-table stats and rejection log.
    """
    try:
        stats = run_pipeline(verbose=False)
        return jsonify({"status": "success", "pipeline_stats": stats}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/analytics/stats", methods=["GET"])
def analytics_stats():
    """
    Pandas-powered analytics:
    - Attendance % per clinic/date
    - Revenue collected vs total
    - Doctor-wise groupby summary
    - Daily booking trend (last 7 days)
    - Speciality-wise appointment counts
    """
    clinic_id = request.args.get("clinic_id", type=int)
    appt_date = request.args.get("date")
    try:
        result = get_attendance_analytics(clinic_id=clinic_id, date=appt_date)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/analytics/describe", methods=["GET"])
def analytics_describe():
    """
    NumPy descriptive statistics on appointments:
    - OP fee distribution (mean, std, min, max, percentiles)
    - Booking hour distribution
    """
    try:
        result = get_descriptive_stats()
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ══════════════════════════════════════════════════════════════════════════════
#  SERVE FRONTEND
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/")
def index():
    from flask import send_from_directory
    return send_from_directory("frontend", "index.html")

@app.route("/<path:path>")
def static_files(path):
    from flask import send_from_directory
    return send_from_directory("frontend", path)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    print("[MedConnect] Initialising database...")
    init_db()
    print("[MedConnect] Database ready. Starting server at http://localhost:5000")
    app.run(debug=True, port=5000)
