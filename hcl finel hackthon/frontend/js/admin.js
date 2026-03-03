/* ── admin.js – Clinic Admin Panel logic ─────────── */
const API = 'http://localhost:5000/api';
const $ = id => document.getElementById(id);

let currentApptId = null;
let allAppts = [];
let selectedClinic = null;

/* ── LIVE CLOCK ─────────────────────────────────── */
function updateClock() {
    const now = new Date();
    $('currentDateTime').textContent =
        now.toLocaleDateString('en-IN', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })
        + '  ' + now.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
}
updateClock();
setInterval(updateClock, 30000);

/* ── TOAST ──────────────────────────────────────── */
function showToast(msg, type = 'success') {
    const t = $('toast');
    t.textContent = (type === 'success' ? '✅ ' : '❌ ') + msg;
    t.className = `toast t-${type}`;
    t.classList.remove('hidden');
    setTimeout(() => t.classList.add('hidden'), 3500);
}
function showMsg(elId, msg, type) {
    const el = $(elId);
    el.textContent = msg;
    el.className = `message msg-${type}`;
    el.classList.remove('hidden');
    setTimeout(() => el.classList.add('hidden'), 5000);
}

/* ── ADMIN TABS ─────────────────────────────────── */
document.querySelectorAll('.admin-tab').forEach(tab => {
    tab.addEventListener('click', () => {
        document.querySelectorAll('.admin-tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('#adminDashboard .tab-section').forEach(s => s.classList.add('hidden'));
        tab.classList.add('active');
        $(`atab-${tab.dataset.atab}`).classList.remove('hidden');
    });
});

/* ── LOAD CLINICS INTO SELECTOR ─────────────────── */
async function loadClinicSelector() {
    try {
        const r = await fetch(`${API}/clinics`);
        const cls = await r.json();
        const sel = $('adminClinic');
        sel.innerHTML = '<option value="">— Select Clinic —</option>';
        cls.forEach(c => {
            const o = document.createElement('option');
            o.value = c.clinic_id;
            o.textContent = c.clinic_name;
            o.dataset.name = c.clinic_name;
            o.dataset.addr = c.address;
            sel.appendChild(o);
        });
    } catch { }
}

/* ── SET DEFAULT DATE ───────────────────────────── */
$('adminDate').value = new Date().toISOString().split('T')[0];

/* ── LOAD DASHBOARD ─────────────────────────────── */
$('btnLoadAdmin').addEventListener('click', loadDashboard);

async function loadDashboard() {
    const clinicId = $('adminClinic').value;
    const date = $('adminDate').value;
    if (!clinicId) return showToast('Please select a clinic first', 'error');

    selectedClinic = clinicId;
    const opt = $('adminClinic').options[$('adminClinic').selectedIndex];
    $('adminEmpty').classList.add('hidden');
    $('adminDashboard').classList.remove('hidden');
    $('dashTitle').textContent = opt.textContent;
    $('dashSubtitle').textContent = `Date: ${date || 'All time'} · Clinic ID: ${clinicId}`;

    await Promise.all([loadStats(clinicId, date), loadAppointments(clinicId, date), loadDoctorRoster(clinicId)]);
}

/* ── STATS ──────────────────────────────────────── */
async function loadStats(clinicId, date) {
    try {
        let url = `${API}/admin/stats?clinic_id=${clinicId}`;
        if (date) url += `&date=${date}`;
        const r = await fetch(url);
        const data = await r.json();

        $('statTotal').textContent = data.total;
        $('statCompleted').textContent = data.completed;
        $('statAttendance').textContent = `${data.attendance_pct}%`;
        $('statNoshow').textContent = data.noshow;
        $('statBooked').textContent = data.booked;
        $('statRevTotal').textContent = `₹${(data.revenue_total || 0).toLocaleString('en-IN')}`;
        $('statRevCollected').textContent = `₹${(data.revenue_collected || 0).toLocaleString('en-IN')} collected`;

        // Revenue bar
        const pct = data.revenue_total > 0 ? Math.round((data.revenue_collected / data.revenue_total) * 100) : 0;
        $('revBar').style.width = pct + '%';

        // Today's upcoming queue
        const ul = $('upcomingList');
        if (!data.upcoming || data.upcoming.length === 0) {
            ul.innerHTML = '<div class="table-empty">No upcoming appointments today</div>';
        } else {
            ul.innerHTML = data.upcoming.map(u => `
        <div class="upcoming-item">
          <span class="upcoming-time">${u.appt_time}</span>
          <div style="flex:1">
            <div style="font-weight:600">${u.patient_name}</div>
            <div style="font-size:0.75rem;color:var(--text-muted)">Appt #${u.appointment_id}</div>
          </div>
          <span class="doc-pill">👨‍⚕️ ${u.doctor_name}</span>
          <span class="doc-pill" style="background:rgba(108,79,247,0.12);color:#a78bfa;">${u.speciality}</span>
        </div>`).join('');
        }
    } catch { showToast('Could not load stats', 'error'); }
}

/* ── APPOINTMENTS TABLE ─────────────────────────── */
async function loadAppointments(clinicId, date) {
    let url = `${API}/appointments?clinic_id=${clinicId}`;
    if (date) url += `&date=${date}`;
    try {
        const r = await fetch(url);
        allAppts = await r.json();

        // Populate doctor filter
        const docSel = $('filterDoctor');
        const docSet = {};
        allAppts.forEach(a => { docSet[a.doctor_id] = a.doctor_name; });
        docSel.innerHTML = '<option value="">All Doctors</option>';
        Object.entries(docSet).forEach(([id, name]) => {
            const o = document.createElement('option');
            o.value = id; o.textContent = name;
            docSel.appendChild(o);
        });

        renderTable(allAppts);
    } catch { document.getElementById('apptTableBody').innerHTML = '<tr><td colspan="8" class="table-empty">Could not load appointments</td></tr>'; }
}

function renderTable(appts) {
    const tbody = $('apptTableBody');
    if (!appts.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="table-empty">No appointments found.</td></tr>'; return;
    }
    tbody.innerHTML = appts.map(a => `
    <tr>
      <td style="font-weight:700;color:var(--text-muted);">#${a.appointment_id}</td>
      <td>
        <div style="font-weight:600">${a.patient_name}</div>
        <div style="font-size:0.75rem;color:var(--text-muted)">${a.patient_phone || ''}</div>
      </td>
      <td>
        <div style="font-weight:600">${a.doctor_name}</div>
        <div style="font-size:0.75rem;color:var(--accent)">${a.speciality}</div>
      </td>
      <td style="font-weight:600">🕐 ${a.appt_time}</td>
      <td><span class="status-badge s-${a.status}">${a.status}</span></td>
      <td style="font-weight:700">₹${a.op_fee || 0}</td>
      <td><span class="op-badge op-${a.op_status}">${a.op_status}</span></td>
      <td>
        <button class="btn-ghost btn-sm" style="border-color:var(--success);color:var(--success);"
          onclick="openUpdate(${a.appointment_id},'${a.status}',${a.op_fee || 0},'${a.op_status}','${a.patient_name}','${a.doctor_name}','${a.appt_date}','${a.appt_time}')">
          ✏️ Update
        </button>
      </td>
    </tr>`).join('');
}

$('btnApplyFilter').addEventListener('click', () => {
    const status = $('filterStatus').value;
    const docId = $('filterDoctor').value;
    let filtered = allAppts;
    if (status) filtered = filtered.filter(a => a.status === status);
    if (docId) filtered = filtered.filter(a => a.doctor_id == docId);
    renderTable(filtered);
});

/* ── DOCTOR MANAGEMENT ────────────────────────────── */

async function loadDoctorRoster(clinicId) {
    try {
        const r = await fetch(`${API}/doctors?clinic_id=${clinicId}`);
        const docs = await r.json();
        const tbody = $('doctorRosterBody');
        if (!docs.length) {
            tbody.innerHTML = '<tr><td colspan="7" class="table-empty">No doctors found for this clinic.</td></tr>';
            return;
        }
        tbody.innerHTML = docs.map(d => `
          <tr>
            <td style="font-weight:700;color:var(--text-muted);">#${d.doctor_id}</td>
            <td><div style="font-weight:700">👨‍⚕️ ${d.doctor_name}</div></td>
            <td><span class="status-badge s-BOOKED" style="background:rgba(79,142,247,0.15);color:var(--accent);">${d.speciality}</span></td>
            <td style="color:var(--text-muted);font-size:0.82rem;">${d.phone || '—'}</td>
            <td style="color:var(--text-muted);font-size:0.82rem;">${d.email || '—'}</td>
            <td>${(d.days || '').split(',').filter(Boolean).map(day =>
            `<span style="background:rgba(255,255,255,0.08);border-radius:6px;padding:2px 8px;font-size:0.72rem;margin:2px;display:inline-block;">${day.trim()}</span>`
        ).join('') || '<span style="color:var(--text-muted)">No schedule</span>'}</td>
            <td>
              <button class="btn-ghost btn-sm" style="border-color:var(--accent);color:var(--accent);"
                onclick="openEditDoctor(${d.doctor_id},'${d.doctor_name.replace(/'/g, "\\'")}',' ${d.speciality}','${d.email || ''}','${d.phone || ''}')">✏️ Edit</button>
            </td>
          </tr>`).join('');
    } catch { }
}

/* ── ADD SCHEDULE ROW ──────────────────────────────── */
function addScheduleRow() {
    const container = $('scheduleRows');
    const div = document.createElement('div');
    div.className = 'form-row schedule-row';
    div.style.alignItems = 'center';
    div.innerHTML = `
      <div class="form-group" style="flex:1">
        <select class="sch-day">
          <option value="">— Day —</option>
          <option>Monday</option><option>Tuesday</option><option>Wednesday</option>
          <option>Thursday</option><option>Friday</option><option>Saturday</option>
        </select>
      </div>
      <div class="form-group" style="flex:1"><input type="time" class="sch-start"/></div>
      <div class="form-group" style="flex:1"><input type="time" class="sch-end"/></div>
      <button class="btn-ghost btn-sm" style="flex:0;border-color:var(--danger);color:var(--danger);"
        onclick="this.closest('.schedule-row').remove()">✕</button>`;
    container.appendChild(div);
}
window.addScheduleRow = addScheduleRow;

/* ── ADD DOCTOR ──────────────────────────────────── */
$('btnAddDoctor').addEventListener('click', async () => {
    const name = $('newDocName').value.trim();
    const spec = $('newDocSpec').value;
    const email = $('newDocEmail').value.trim().toLowerCase();
    const phone = $('newDocPhone').value.trim();
    const clinicId = $('adminClinic').value;

    // ── Required fields ─────────────────────────────────────────────
    if (!name || !spec) return showMsg('addDocMsg', '⚠️ Doctor name and speciality are required.', 'error');
    if (!email) return showMsg('addDocMsg', '⚠️ Email is required.', 'error');
    if (!phone) return showMsg('addDocMsg', '⚠️ Phone number is required.', 'error');
    if (!clinicId) return showMsg('addDocMsg', '⚠️ Please load a clinic dashboard first.', 'error');

    // ── Phone: exactly 10 digits ─────────────────────────────────────
    if (!/^\d{10}$/.test(phone))
        return showMsg('addDocMsg', '⚠️ Phone must be exactly 10 digits (e.g. 9000000001).', 'error');

    // ── Email: valid format ──────────────────────────────────────────
    if (!/^[\w.\-+]+@[\w.\-]+\.\w{2,}$/.test(email))
        return showMsg('addDocMsg', '⚠️ Enter a valid email (e.g. doctor@clinic.com).', 'error');

    // Collect schedule rows
    const schedules = [];
    document.querySelectorAll('.schedule-row').forEach(row => {
        const day = row.querySelector('.sch-day')?.value;
        const start = row.querySelector('.sch-start')?.value;
        const end = row.querySelector('.sch-end')?.value;
        if (day && start && end) schedules.push({ day_of_week: day, start_time: start, end_time: end });
    });

    try {
        const r = await fetch(`${API}/doctors`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ doctor_name: name, speciality: spec, email, phone, clinic_id: +clinicId, schedules }),
        });
        const d = await r.json();
        if (!r.ok) return showMsg('addDocMsg', `❌ ${d.error}`, 'error');
        showMsg('addDocMsg', `✅ ${d.message} (ID: ${d.doctor_id})`, 'success');
        showToast(`Dr. ${name} added!`);
        // Clear form
        $('newDocName').value = $('newDocEmail').value = $('newDocPhone').value = '';
        $('newDocSpec').value = '';
        // Remove extra rows, keep first
        document.querySelectorAll('.schedule-row:not(:first-child)').forEach(r => r.remove());
        document.querySelectorAll('.sch-day,.sch-start,.sch-end').forEach(el => el.value = '');
        // Reload roster table
        await loadDoctorRoster(clinicId);
    } catch { showMsg('addDocMsg', '❌ Server error', 'error'); }
});

/* ── EDIT DOCTOR MODAL ─────────────────────────────── */
let editDoctorId = null;
function openEditDoctor(id, name, spec, email, phone) {
    editDoctorId = id;
    // Reuse the update modal with different content
    $('modalInfo').innerHTML = `<strong>Edit Doctor #${id}</strong>
      <div class="form-group" style="margin-top:10px"><label>Name</label><input id="editDocName" value="${name}" style="width:100%"/></div>
      <div class="form-group"><label>Speciality</label>
        <select id="editDocSpec" style="width:100%">
          <option>Cardiology</option><option>General Physician</option><option>Pediatrics</option>
          <option>Orthopedics</option><option>Gynecology</option><option>Neurology</option><option>Dermatology</option>
        </select></div>
      <div class="form-row">
        <div class="form-group"><label>Email</label><input id="editDocEmail" value="${email}" type="email"/></div>
        <div class="form-group"><label>Phone</label><input id="editDocPhone" value="${phone}" type="tel"/></div>
      </div>`;
    if ($('editDocSpec')) $('editDocSpec').value = spec.trim();
    // Switch save button action
    $('btnSaveUpdate').textContent = '💾 Save Doctor';
    $('btnSaveUpdate').dataset.mode = 'doctor';
    $('modalStatus').closest('.form-group').style.display = 'none';
    document.querySelector('.form-row:has(#modalFee)').style.display = 'none';
    $('modalMsg').classList.add('hidden');
    $('updateModal').classList.remove('hidden');
}
window.openEditDoctor = openEditDoctor;

/* Restore modal to appointment mode when closed */
$('btnCloseModal').addEventListener('click', () => {
    $('updateModal').classList.add('hidden');
    $('btnSaveUpdate').textContent = '💾 Save Changes';
    $('btnSaveUpdate').dataset.mode = '';
    $('modalStatus').closest('.form-group').style.display = '';
    const feeRow = document.querySelector('.form-row:has(#modalFee)');
    if (feeRow) feeRow.style.display = '';
});
$('updateModal').addEventListener('click', e => { if (e.target === $('updateModal')) $('btnCloseModal').click(); });


/* ── UPDATE MODAL (appointment mode) ───────────────────── */
function openUpdate(id, status, fee, opStatus, patient, doctor, date, time) {
    currentApptId = id;
    $('modalStatus').value = status;
    $('modalFee').value = fee;
    $('modalOpStatus').value = opStatus;
    $('modalInfo').innerHTML = `<strong>Appt #${id}</strong><br>👤 ${patient} · 👨‍⚕️ ${doctor}<br>📅 ${date} at 🕐 ${time}`;
    $('btnSaveUpdate').textContent = '💾 Save Changes';
    $('btnSaveUpdate').dataset.mode = 'appointment';
    // Ensure appointment fields are visible
    $('modalStatus').closest('.form-group').style.display = '';
    const feeRow = document.querySelector('.form-row:has(#modalFee)');
    if (feeRow) feeRow.style.display = '';
    $('modalMsg').classList.add('hidden');
    $('updateModal').classList.remove('hidden');
}
window.openUpdate = openUpdate;

$('btnSaveUpdate').addEventListener('click', async () => {
    const mode = $('btnSaveUpdate').dataset.mode;

    // ── Doctor update mode ──────────────────────────────────────────
    if (mode === 'doctor') {
        const body = {
            doctor_name: $('editDocName')?.value.trim(),
            speciality: $('editDocSpec')?.value,
            email: $('editDocEmail')?.value.trim(),
            phone: $('editDocPhone')?.value.trim(),
        };
        try {
            const r = await fetch(`${API}/doctors/${editDoctorId}`, {
                method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
            });
            const d = await r.json();
            if (!r.ok) return showMsg('modalMsg', `❌ ${d.error}`, 'error');
            showToast('Doctor updated successfully!');
            $('btnCloseModal').click();
            await loadDoctorRoster($('adminClinic').value);
        } catch { showMsg('modalMsg', '❌ Server error', 'error'); }
        return;
    }

    // ── Appointment update mode (default) ──────────────────────────
    const body = {
        status: $('modalStatus').value,
        op_fee: +$('modalFee').value,
        op_status: $('modalOpStatus').value,
    };
    try {
        const r = await fetch(`${API}/appointments/${currentApptId}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        const d = await r.json();
        if (!r.ok) return showMsg('modalMsg', `❌ ${d.error}`, 'error');
        showToast('Appointment updated successfully!');
        $('btnCloseModal').click();
        const clinicId = $('adminClinic').value;
        const date = $('adminDate').value;
        await Promise.all([loadStats(clinicId, date), loadAppointments(clinicId, date)]);
    } catch { showMsg('modalMsg', '❌ Server error', 'error'); }
});

/* ── REFRESH DOCTORS BUTTON ───────────────────────────── */
document.addEventListener('click', e => {
    if (e.target && e.target.id === 'btnRefreshDoctors') {
        loadDoctorRoster($('adminClinic').value);
    }
});

/* ── INIT ───────────────────────────────────────────── */
loadClinicSelector();
