from flask import Flask, request, jsonify
from flask_cors import CORS
from database import get_db, init_db
import math
from datetime import datetime, date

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
    """Return all clinics with their doctors. Optionally sort by distance."""
    pat_lat = request.args.get("lat", type=float)
    pat_lon = request.args.get("lon", type=float)

    db = get_db()
    clinics = db.execute("SELECT * FROM clinics").fetchall()
    result = []

    for c in clinics:
        doctors = db.execute(
            """SELECT d.doctor_id, d.doctor_name, d.speciality, d.phone,
                      r.day_of_week, r.start_time, r.end_time
               FROM doctors d
               JOIN doctor_roster r ON d.doctor_id = r.doctor_id
               WHERE r.clinic_id = ?
               ORDER BY d.speciality, r.day_of_week""",
            (c["clinic_id"],),
        ).fetchall()

        dist = None
        if pat_lat is not None and pat_lon is not None:
            dist = round(haversine(pat_lat, pat_lon, c["latitude"], c["longitude"]), 2)

        result.append({
            "clinic_id":   c["clinic_id"],
            "clinic_name": c["clinic_name"],
            "address":     c["address"],
            "phone":       c["phone"],
            "latitude":    c["latitude"],
            "longitude":   c["longitude"],
            "distance_km": dist,
            "doctors": [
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
            ],
        })

    if pat_lat is not None:
        result.sort(key=lambda x: x["distance_km"] or 9999)

    db.close()
    return jsonify(result)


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
    data = request.json
    name  = (data.get("patient_name") or "").strip()
    email = (data.get("email") or "").strip()
    phone = (data.get("phone") or "").strip()
    if not name:
        return jsonify({"error": "patient_name is required"}), 400
    db = get_db()
    cur = db.execute(
        "INSERT INTO patients (patient_name,email,phone) VALUES (?,?,?)",
        (name, email, phone)
    )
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
    """
    params = []
    if patient_id:
        query += " WHERE a.patient_id = ?"
        params.append(patient_id)
    query += " ORDER BY a.appt_date DESC, a.appt_time DESC"

    rows = db.execute(query, params).fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])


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
