"""
data_pipeline.py
================
Pandas + NumPy based Data Engineering pipeline for MedConnect.

Responsibilities
----------------
1. Load raw CSV files into Pandas DataFrames
2. Validate & clean data (nulls, formats, duplicates)
3. Persist clean data into SQLite via to_sql()
4. Expose NumPy-powered vectorised Haversine distance
5. Provide Pandas-based analytics (attendance %, revenue, summary stats)
"""

import os
import re
import sqlite3
import numpy as np
import pandas as pd
from datetime import datetime

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR  = os.path.dirname(__file__)
DATA_DIR  = os.path.join(BASE_DIR, "data")
DB_PATH   = os.path.join(BASE_DIR, "clinic_app.db")

VALID_DAYS = {"Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"}
TIME_RE    = re.compile(r"^\d{2}:\d{2}$")
EMAIL_RE   = re.compile(r"^[\w.\-+]+@[\w.\-]+\.\w{2,}$")


# ══════════════════════════════════════════════════════════════════════════════
#  1.  VALIDATION HELPERS  (Pandas-based)
# ══════════════════════════════════════════════════════════════════════════════

class ValidationReport:
    """Collects rejected rows with reasons for audit/logging."""
    def __init__(self, table: str):
        self.table   = table
        self.records = []

    def add(self, row_index, reason: str, row_data: dict):
        self.records.append({"table": self.table, "row": row_index, "reason": reason, "data": str(row_data)})

    def summary(self) -> pd.DataFrame:
        return pd.DataFrame(self.records)

    def print_report(self):
        if not self.records:
            print(f"  [{self.table}] All rows valid ✓")
            return
        df = self.summary()
        print(f"\n  [{self.table}] Rejected {len(df)} rows:")
        for _, r in df.iterrows():
            print(f"    Row {r['row']} -> {r['reason']}")


def _normalise_time(t: str) -> str | None:
    """Convert 'HH:MM', '9:00', '9am', '09:00 AM' → 'HH:MM' (24h). Returns None if unparseable."""
    if pd.isna(t):
        return None
    t = str(t).strip()
    if TIME_RE.match(t):
        return t
    for fmt in ("%I:%M %p", "%I:%M%p", "%I%p", "%H:%M"):
        try:
            return datetime.strptime(t.upper(), fmt).strftime("%H:%M")
        except ValueError:
            pass
    return None


def _normalise_date(d) -> str | None:
    """Accepts YYYY-MM-DD, DD/MM/YYYY, MM-DD-YYYY → YYYY-MM-DD."""
    if pd.isna(d):
        return None
    try:
        return pd.to_datetime(str(d), dayfirst=False).strftime("%Y-%m-%d")
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  2.  PER-TABLE VALIDATION  (returns clean DataFrame + report)
# ══════════════════════════════════════════════════════════════════════════════

def validate_clinics(df: pd.DataFrame):
    report = ValidationReport("clinics")
    df = df.copy()

    # Drop rows where clinic_name is null/empty
    mask_name = df["clinic_name"].isna() | (df["clinic_name"].str.strip() == "")
    for i in df[mask_name].index:
        report.add(i, "Missing clinic_name", df.loc[i].to_dict())
    df = df[~mask_name].copy()

    # Drop duplicate rows by (clinic_name, address)
    dup_mask = df.duplicated(subset=["clinic_name", "address"], keep="first")
    for i in df[dup_mask].index:
        report.add(i, "Duplicate (clinic_name, address)", df.loc[i].to_dict())
    df = df[~dup_mask].copy()

    # Validate latitude & longitude are numeric
    for col in ["latitude", "longitude"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    invalid_coords = df["latitude"].isna() | df["longitude"].isna()
    for i in df[invalid_coords].index:
        report.add(i, "Invalid latitude/longitude", df.loc[i].to_dict())
    df = df[~invalid_coords].copy()

    return df.reset_index(drop=True), report


def validate_doctors(df: pd.DataFrame):
    report = ValidationReport("doctors")
    df = df.copy()

    # Null doctor_name
    mask_name = df["doctor_name"].isna() | (df["doctor_name"].str.strip() == "")
    for i in df[mask_name].index:
        report.add(i, "Missing doctor_name", df.loc[i].to_dict())
    df = df[~mask_name].copy()

    # Validate email format (normalise to lowercase)
    df["email"] = df["email"].str.strip().str.lower()
    invalid_email = ~df["email"].apply(lambda e: bool(EMAIL_RE.match(str(e))) if pd.notna(e) and str(e).strip() else True)
    for i in df[invalid_email].index:
        report.add(i, f"Invalid email: {df.loc[i,'email']}", df.loc[i].to_dict())
    df = df[~invalid_email].copy()

    # Drop duplicates by phone (same phone = same doctor re-submitted)
    dup_phone = df.duplicated(subset=["phone"], keep="first")
    for i in df[dup_phone].index:
        report.add(i, f"Duplicate phone {df.loc[i,'phone']}", df.loc[i].to_dict())
    df = df[~dup_phone].copy()

    # clinic_id must be numeric
    df["clinic_id"] = pd.to_numeric(df["clinic_id"], errors="coerce")
    missing_clinic = df["clinic_id"].isna()
    for i in df[missing_clinic].index:
        report.add(i, "Missing/invalid clinic_id", df.loc[i].to_dict())
    df = df[~missing_clinic].copy()

    return df.reset_index(drop=True), report


def validate_roster(df: pd.DataFrame):
    report = ValidationReport("doctor_roster")
    df = df.copy()

    # Null doctor_id or clinic_id
    for col in ["doctor_id", "clinic_id"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    missing = df["doctor_id"].isna() | df["clinic_id"].isna()
    for i in df[missing].index:
        report.add(i, "Missing doctor_id or clinic_id", df.loc[i].to_dict())
    df = df[~missing].copy()

    # Validate day_of_week
    invalid_day = ~df["day_of_week"].isin(VALID_DAYS)
    for i in df[invalid_day].index:
        report.add(i, f"Invalid day: {df.loc[i,'day_of_week']}", df.loc[i].to_dict())
    df = df[~invalid_day].copy()

    # Normalise time columns
    df["start_time"] = df["start_time"].apply(_normalise_time)
    df["end_time"]   = df["end_time"].apply(_normalise_time)
    bad_time = df["start_time"].isna() | df["end_time"].isna()
    for i in df[bad_time].index:
        report.add(i, "Invalid start_time or end_time format", df.loc[i].to_dict())
    df = df[~bad_time].copy()

    # Validate start < end
    def is_start_before_end(row):
        try:
            return row["start_time"] < row["end_time"]
        except Exception:
            return False
    invalid_range = ~df.apply(is_start_before_end, axis=1)
    for i in df[invalid_range].index:
        report.add(i, "start_time >= end_time", df.loc[i].to_dict())
    df = df[~invalid_range].copy()

    return df.reset_index(drop=True), report


def validate_patients(df: pd.DataFrame):
    report = ValidationReport("patients")
    df = df.copy()

    # Null patient_name
    mask_name = df["patient_name"].isna() | (df["patient_name"].str.strip() == "")
    for i in df[mask_name].index:
        report.add(i, "Missing patient_name", df.loc[i].to_dict())
    df = df[~mask_name].copy()

    # Normalise email
    df["email"] = df["email"].str.strip().str.lower()
    invalid_email = ~df["email"].apply(lambda e: bool(EMAIL_RE.match(str(e))) if pd.notna(e) and str(e).strip() else True)
    for i in df[invalid_email].index:
        report.add(i, f"Invalid email: {df.loc[i,'email']}", df.loc[i].to_dict())
    df = df[~invalid_email].copy()

    # Remove duplicates (same name + phone)
    dup = df.duplicated(subset=["patient_name", "phone"], keep="first")
    for i in df[dup].index:
        report.add(i, "Duplicate patient (name, phone)", df.loc[i].to_dict())
    df = df[~dup].copy()

    return df.reset_index(drop=True), report


# ══════════════════════════════════════════════════════════════════════════════
#  3.  LOAD CSVs → VALIDATE → INSERT INTO SQLITE
# ══════════════════════════════════════════════════════════════════════════════

def run_pipeline(verbose: bool = True) -> dict:
    """
    Full ETL pipeline:
      Extract  → pd.read_csv
      Transform → validate & clean
      Load     → SQLite via pandas to_sql (if_exists='replace')
    Returns a dict with stats for each table.
    """
    conn = sqlite3.connect(DB_PATH)
    stats = {}

    table_configs = [
        ("clinics",       "clinics.csv",  validate_clinics,  ["clinic_id"]),
        ("doctors",       "doctors.csv",  validate_doctors,  ["doctor_id"]),
        ("doctor_roster", "roster.csv",   validate_roster,   ["roster_id"]),
        ("patients",      "patients.csv", validate_patients, ["patient_id"]),
    ]

    for table, csv_file, validator, index_cols in table_configs:
        path = os.path.join(DATA_DIR, csv_file)
        if not os.path.exists(path):
            if verbose: print(f"  [SKIP] {csv_file} not found")
            continue

        if verbose: print(f"\n[PIPELINE] Processing {csv_file}...")
        raw_df = pd.read_csv(path)
        if verbose: print(f"  Raw rows loaded    : {len(raw_df)}")

        clean_df, report = validator(raw_df)
        if verbose:
            print(f"  Clean rows         : {len(clean_df)}")
            print(f"  Rejected rows      : {len(raw_df) - len(clean_df)}")
            report.print_report()

        # Only keep columns that exist in the table schema
        cursor = conn.execute(f"PRAGMA table_info({table})")
        db_cols = [row[1] for row in cursor.fetchall()]
        cols_to_load = [c for c in clean_df.columns if c in db_cols]
        clean_df = clean_df[cols_to_load]

        # Write into SQLite (append new records only — skip existing by primary key)
        try:
            existing = pd.read_sql(f"SELECT {index_cols[0]} FROM {table}", conn)
            existing_ids = set(existing[index_cols[0]].tolist())
            if index_cols[0] in clean_df.columns:
                clean_df = clean_df[~clean_df[index_cols[0]].isin(existing_ids)]
        except Exception:
            pass

        if not clean_df.empty:
            clean_df.to_sql(table, conn, if_exists="append", index=False)
            if verbose: print(f"  Inserted {len(clean_df)} new rows into [{table}]")
        else:
            if verbose: print(f"  No new rows to insert (already seeded).")

        stats[table] = {
            "raw_rows":     len(raw_df),
            "clean_rows":   len(clean_df),
            "rejected_rows": len(raw_df) - len(clean_df),
            "rejection_log": report.summary().to_dict(orient="records"),
        }

    conn.commit()
    conn.close()
    if verbose: print("\n[PIPELINE] Complete.")
    return stats


# ══════════════════════════════════════════════════════════════════════════════
#  4.  NUMPY VECTORISED HAVERSINE
# ══════════════════════════════════════════════════════════════════════════════

def haversine_vectorised(pat_lat: float, pat_lon: float,
                         clinic_lats: np.ndarray, clinic_lons: np.ndarray) -> np.ndarray:
    """
    NumPy vectorised Haversine: computes distances from ONE patient to MANY clinics
    in a single array operation (no Python loop).

    Parameters
    ----------
    pat_lat, pat_lon : float — patient coordinates
    clinic_lats, clinic_lons : np.ndarray — arrays of all clinic coordinates

    Returns
    -------
    np.ndarray of distances in kilometres (same length as clinic_lats)
    """
    R = 6371.0  # Earth radius km

    # Convert degrees → radians using NumPy (vectorised)
    lat1 = np.radians(pat_lat)
    lon1 = np.radians(pat_lon)
    lat2 = np.radians(clinic_lats)
    lon2 = np.radians(clinic_lons)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (np.sin(dlat / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2)

    return R * 2 * np.arcsin(np.sqrt(a))


def get_clinics_with_distance(pat_lat: float, pat_lon: float) -> pd.DataFrame:
    """
    Read clinics from DB into a Pandas DataFrame,
    compute distance with NumPy vectorised Haversine,
    and return sorted by nearest-first.
    """
    conn = sqlite3.connect(DB_PATH)
    df   = pd.read_sql("SELECT * FROM clinics", conn)
    conn.close()

    if df.empty or pat_lat is None or pat_lon is None:
        return df

    # NumPy arrays for vectorised computation
    lats = df["latitude"].to_numpy(dtype=float)
    lons = df["longitude"].to_numpy(dtype=float)

    df["distance_km"] = np.round(haversine_vectorised(pat_lat, pat_lon, lats, lons), 2)
    df = df.sort_values("distance_km").reset_index(drop=True)
    return df


# ══════════════════════════════════════════════════════════════════════════════
#  5.  PANDAS ANALYTICS ENGINE
# ══════════════════════════════════════════════════════════════════════════════

def get_attendance_analytics(clinic_id: int = None, date: str = None) -> dict:
    """
    Uses Pandas groupby + NumPy aggregations to compute:
    - Attendance percentage
    - Status breakdown
    - Revenue collected vs total
    - Daily appointment count trend (last 7 days)
    """
    conn = sqlite3.connect(DB_PATH)
    df   = pd.read_sql("""
        SELECT a.*, c.clinic_name, d.doctor_name, d.speciality, p.patient_name
        FROM appointments a
        JOIN clinics  c ON a.clinic_id  = c.clinic_id
        JOIN doctors  d ON a.doctor_id  = d.doctor_id
        JOIN patients p ON a.patient_id = p.patient_id
    """, conn)
    conn.close()

    if df.empty:
        return {"error": "No appointment data found"}

    # Apply filters
    if clinic_id:
        df = df[df["clinic_id"] == clinic_id]
    if date:
        df = df[df["appt_date"] == date]

    if df.empty:
        return {"total": 0, "attendance_pct": 0.0}

    # ── Status distribution (Pandas value_counts) ──────────────────────────
    status_counts = df["status"].value_counts().to_dict()

    total     = len(df)
    completed = status_counts.get("COMPLETED", 0)
    cancelled = status_counts.get("CANCELLED", 0)
    noshow    = status_counts.get("NOSHOW",    0)
    booked    = status_counts.get("BOOKED",    0)

    # ── Attendance % (NumPy safe division) ─────────────────────────────────
    attendance_pct = float(np.round(np.divide(completed, total) * 100, 2)) if total > 0 else 0.0

    # ── Revenue (NumPy sum on filtered Series) ─────────────────────────────
    df["op_fee"] = pd.to_numeric(df["op_fee"], errors="coerce").fillna(0)
    revenue_total     = float(np.sum(df["op_fee"].to_numpy()))
    revenue_collected = float(np.sum(df.loc[df["op_status"] == "PAID", "op_fee"].to_numpy()))

    # ── Doctor-wise appointment count (groupby) ────────────────────────────
    doc_summary = (
        df.groupby("doctor_name")
          .agg(total_appts=("appointment_id", "count"),
               completed=("status", lambda x: (x == "COMPLETED").sum()),
               revenue=("op_fee", "sum"))
          .reset_index()
          .sort_values("total_appts", ascending=False)
          .to_dict(orient="records")
    )

    # ── Daily trend: last 7 days (pivot) ──────────────────────────────────
    df["appt_date"] = pd.to_datetime(df["appt_date"])
    daily = (
        df.groupby("appt_date")
          .agg(count=("appointment_id", "count"))
          .reset_index()
          .sort_values("appt_date")
    )
    daily["appt_date"] = daily["appt_date"].dt.strftime("%Y-%m-%d")
    daily_trend = daily.tail(7).to_dict(orient="records")

    # ── Speciality coverage (pivot table) ─────────────────────────────────
    speciality_summary = (
        df.groupby("speciality")["appointment_id"]
          .count()
          .reset_index()
          .rename(columns={"appointment_id": "appointment_count"})
          .to_dict(orient="records")
    )

    return {
        "total":             total,
        "completed":         completed,
        "cancelled":         cancelled,
        "noshow":            noshow,
        "booked":            booked,
        "attendance_pct":    attendance_pct,
        "revenue_total":     round(revenue_total,     2),
        "revenue_collected": round(revenue_collected, 2),
        "doctor_summary":    doc_summary,
        "daily_trend":       daily_trend,
        "speciality_summary": speciality_summary,
    }


def get_descriptive_stats() -> dict:
    """
    Uses pandas .describe() + numpy for descriptive statistics
    on appointment data (op_fee distribution, booking hour distribution).
    """
    conn = sqlite3.connect(DB_PATH)
    df   = pd.read_sql("SELECT * FROM appointments", conn)
    conn.close()

    if df.empty:
        return {"error": "No data yet"}

    df["op_fee"]   = pd.to_numeric(df["op_fee"], errors="coerce").fillna(0)
    df["appt_hour"]= pd.to_datetime(df["appt_time"], format="%H:%M").dt.hour

    fee_stats  = df["op_fee"].describe().round(2).to_dict()
    hour_stats = df["appt_hour"].describe().round(2).to_dict()

    # NumPy percentiles
    fees = df["op_fee"].to_numpy()
    fee_percentiles = {
        "p25": float(np.percentile(fees, 25)),
        "p50": float(np.percentile(fees, 50)),
        "p75": float(np.percentile(fees, 75)),
        "p90": float(np.percentile(fees, 90)),
    }

    return {
        "op_fee_stats":     fee_stats,
        "hour_stats":       hour_stats,
        "fee_percentiles":  fee_percentiles,
        "total_records":    len(df),
    }


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN – run pipeline standalone
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print("=" * 60)
    print(" MedConnect Data Pipeline  (Pandas + NumPy)")
    print("=" * 60)
    stats = run_pipeline(verbose=True)

    print("\n[ANALYTICS] Attendance Summary:")
    analytics = get_attendance_analytics()
    for k, v in analytics.items():
        if not isinstance(v, list):
            print(f"  {k}: {v}")

    print("\n[STATS] Descriptive Statistics:")
    desc = get_descriptive_stats()
    for k, v in desc.items():
        print(f"  {k}: {v}")
