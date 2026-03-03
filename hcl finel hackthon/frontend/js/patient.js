/* ── patient.js – Patient Portal logic ───────────── */
const API = 'http://localhost:5000/api';
const $ = id => document.getElementById(id);

let allClinics = [];
let allPatients = [];
let cancelApptId = null;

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

/* ── NAV TABS ───────────────────────────────────── */
document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', () => {
        document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-section').forEach(s => s.classList.add('hidden'));
        tab.classList.add('active');
        $(`tab-${tab.dataset.tab}`).classList.remove('hidden');
        if (tab.dataset.tab === 'book') populateBookDropdowns();
        if (tab.dataset.tab === 'my') refreshMyAppts();
    });
});

/* ── FIX: globalPatient navbar selector syncs to bookPatient ── */
$('globalPatient').addEventListener('change', function () {
    $('bookPatient').value = this.value;
    $('myPatientFilter').value = this.value;
    updateSummary();
});

/* ── LOCATION ───────────────────────────────────── */
$('btnGPS').addEventListener('click', () => {
    if (!navigator.geolocation) return showToast('Geolocation not supported', 'error');
    navigator.geolocation.getCurrentPosition(pos => {
        $('userLat').value = pos.coords.latitude.toFixed(4);
        $('userLon').value = pos.coords.longitude.toFixed(4);
        loadClinics();
    }, () => showToast('Could not get location', 'error'));
});
$('btnFindClinics').addEventListener('click', loadClinics);

/* ── LOAD CLINICS ───────────────────────────────── */
async function loadClinics() {
    const lat = $('userLat').value;
    const lon = $('userLon').value;
    const grid = $('clinicsGrid');
    grid.innerHTML = '<div class="empty-state skeleton" style="height:100px"></div>';
    let url = `${API}/clinics`;
    if (lat && lon) url += `?lat=${lat}&lon=${lon}`;
    try {
        const res = await fetch(url);
        allClinics = await res.json();
        $('clinicCount').textContent = allClinics.length;
        renderClinics();
    } catch {
        grid.innerHTML = '<div class="empty-state">⚠️ Cannot connect to server. Is Python running?</div>';
    }
}

function renderClinics() {
    const search = ($('searchDoc').value || '').toLowerCase();
    const spec = $('filterSpec').value;
    const dayFilter = $('filterDay').value;

    const filtered = allClinics.map(c => {
        let docs = c.doctors;
        if (search) docs = docs.filter(d => d.doctor_name.toLowerCase().includes(search) || d.speciality.toLowerCase().includes(search));
        if (spec) docs = docs.filter(d => d.speciality === spec);
        if (dayFilter) docs = docs.filter(d => d.day === dayFilter);
        return { ...c, _docs: docs };
    }).filter(c => c._docs.length > 0 || (!search && !spec && !dayFilter));

    const grid = $('clinicsGrid');
    if (!filtered.length) { grid.innerHTML = '<div class="empty-state">No results found.</div>'; return; }

    grid.innerHTML = filtered.map(c => {
        const docMap = {};
        (c._docs || c.doctors).forEach(d => {
            if (!docMap[d.doctor_id]) docMap[d.doctor_id] = { ...d, schedules: [] };
            docMap[d.doctor_id].schedules.push(`${d.day} ${d.start_time}–${d.end_time}`);
        });
        const distHtml = c.distance_km != null ? `<span class="clinic-distance">📍 ${c.distance_km} km</span>` : '';
        const docRows = Object.values(docMap).map(d => `
      <div class="doctor-row">
        <div class="doc-info">
          <div class="doc-name">👨‍⚕️ ${d.doctor_name}</div>
          <div class="doc-spec">${d.speciality}</div>
          <div class="doc-schedule">📅 ${d.schedules.join(' | ')}</div>
        </div>
        <button class="btn-book-inline"
          onclick="quickBook(${c.clinic_id},${d.doctor_id},'${c.clinic_name}','${d.doctor_name}','${d.speciality}')">
          Book Slot
        </button>
      </div>`).join('');

        return `<div class="clinic-card">
      <div class="clinic-header">
        <h3>${c.clinic_name} ${distHtml}</h3>
        <div class="clinic-meta"><span>📍 ${c.address}</span><span>📞 ${c.phone}</span></div>
      </div>
      <div class="doctor-list">
        <h4>Doctors (${Object.keys(docMap).length})</h4>${docRows}
      </div>
    </div>`;
    }).join('');
}

['searchDoc', 'filterSpec', 'filterDay'].forEach(id => $(id).addEventListener('input', renderClinics));
['searchDoc', 'filterSpec', 'filterDay'].forEach(id => $(id).addEventListener('change', renderClinics));

/* ── QUICK BOOK ─────────────────────────────────── */
function quickBook(clinicId, doctorId, clinicName, doctorName, spec) {
    document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-section').forEach(s => s.classList.add('hidden'));
    document.querySelector('[data-tab="book"]').classList.add('active');
    $('tab-book').classList.remove('hidden');

    // If globalPatient has a selection, copy it to bookPatient first
    const globalPid = $('globalPatient').value;

    populateBookDropdowns().then(() => {
        $('bookClinic').value = clinicId;
        if (globalPid) $('bookPatient').value = globalPid;

        onClinicChange().then(() => {
            $('bookDoctor').value = doctorId;

            // Auto-set date to the doctor's NEXT working day (not just today)
            const nextDate = getNextAvailableDate(doctorId, clinicId);
            if (nextDate) {
                $('bookDate').value = nextDate;
                const workDays = getDoctorWorkingDays(doctorId, clinicId).join(', ');
                $('slotsContainer').innerHTML =
                    `<span class="slot-hint">Works on: <strong>${workDays}</strong> — Loading slots for ${nextDate}…</span>`;
            }
            updateSummary();
            loadSlots();
        });
    });
}
window.quickBook = quickBook;

/* ── BOOK FORM ──────────────────────────────────── */
async function loadPatients() {
    try {
        const res = await fetch(`${API}/patients`);
        allPatients = await res.json();
        ['bookPatient', 'globalPatient', 'myPatientFilter'].forEach(id => {
            const sel = $(id);
            if (!sel) return;
            const cur = sel.value;
            sel.innerHTML = (id === 'bookPatient')
                ? '<option value="">— select patient —</option>'
                : id === 'globalPatient' ? '<option value="">Select Patient…</option>'
                    : '<option value="">Select patient to view bookings</option>';
            allPatients.forEach(p => {
                const o = document.createElement('option');
                o.value = p.patient_id;
                o.textContent = `${p.patient_name} (${p.phone})`;
                sel.appendChild(o);
            });
            if (cur) sel.value = cur;
        });
    } catch { }
}

async function populateBookDropdowns() {
    await loadPatients();
    if (!allClinics.length) {
        try { const r = await fetch(`${API}/clinics`); allClinics = await r.json(); } catch { }
    }
    const s = $('bookClinic');
    s.innerHTML = '<option value="">— select clinic —</option>';
    allClinics.forEach(c => {
        const o = document.createElement('option');
        o.value = c.clinic_id; o.textContent = c.clinic_name;
        s.appendChild(o);
    });
    $('bookDate').min = new Date().toISOString().split('T')[0];
    $('bookDate').value = new Date().toISOString().split('T')[0];
}

$('bookClinic').addEventListener('change', onClinicChange);
async function onClinicChange() {
    const cid = +$('bookClinic').value;
    const ds = $('bookDoctor');
    ds.innerHTML = '<option value="">— select doctor —</option>';
    ds.disabled = true;
    $('slotsContainer').innerHTML = '<span class="slot-hint">Select doctor &amp; date</span>';
    $('selectedSlot').value = '';
    if (!cid) return;
    const clinic = allClinics.find(c => c.clinic_id === cid);
    if (!clinic) return;
    const docMap = {};
    clinic.doctors.forEach(d => { docMap[d.doctor_id] = d; });
    Object.values(docMap).forEach(d => {
        const o = document.createElement('option');
        o.value = d.doctor_id;
        o.textContent = `${d.doctor_name} — ${d.speciality}`;
        o.dataset.spec = d.speciality;
        ds.appendChild(o);
    });
    ds.disabled = false;
    updateSummary();
}

/* ── Find the doctor's working days from allClinics roster ─────────── */
function getDoctorWorkingDays(doctorId, clinicId) {
    const clinic = allClinics.find(c => c.clinic_id == clinicId);
    if (!clinic) return [];
    const days = clinic.doctors
        .filter(d => d.doctor_id == doctorId)
        .map(d => d.day);
    return [...new Set(days)]; // unique days
}

/* ── Find next date (within 14 days) the doctor is available ────── */
function getNextAvailableDate(doctorId, clinicId) {
    const workingDays = getDoctorWorkingDays(doctorId, clinicId);
    if (!workingDays.length) return null;
    const dayNames = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
    const today = new Date();
    for (let i = 0; i <= 14; i++) {
        const d = new Date(today);
        d.setDate(today.getDate() + i);
        if (workingDays.includes(dayNames[d.getDay()])) {
            return d.toISOString().split('T')[0]; // YYYY-MM-DD
        }
    }
    return null;
}

/* ── When doctor changes: auto-set date to next available day ─── */
$('bookDoctor').addEventListener('change', () => {
    const doctorId = $('bookDoctor').value;
    const clinicId = $('bookClinic').value;
    if (doctorId && clinicId) {
        // Auto-advance date to next working day for this doctor
        const nextDate = getNextAvailableDate(doctorId, clinicId);
        if (nextDate) {
            $('bookDate').value = nextDate;
            // Show working-days hint
            const workDays = getDoctorWorkingDays(doctorId, clinicId).join(', ');
            $('slotsContainer').innerHTML =
                `<span class="slot-hint">Works on: <strong>${workDays}</strong> — Loading slots for ${nextDate}…</span>`;
        }
    }
    loadSlots();
    updateSummary();
});
$('bookDate').addEventListener('change', () => { loadSlots(); updateSummary(); });
$('bookOpFee').addEventListener('input', updateSummary);
$('bookOpStatus').addEventListener('change', updateSummary);
$('bookPatient').addEventListener('change', updateSummary);

async function loadSlots() {
    const did = $('bookDoctor').value, cid = $('bookClinic').value, dt = $('bookDate').value;
    if (!did || !cid || !dt) return;
    $('slotsContainer').innerHTML = '<span class="slot-hint">Loading slots…</span>';
    $('selectedSlot').value = '';
    try {
        const r = await fetch(`${API}/slots?doctor_id=${did}&clinic_id=${cid}&date=${dt}`);
        const data = await r.json();
        if (!data.slots || data.slots.length === 0) {
            // Show working days so user knows when to book
            const workDays = getDoctorWorkingDays(did, cid);
            const hint = workDays.length
                ? `No slots on this day. This doctor works on: <strong>${workDays.join(', ')}</strong>. Please pick one of those days.`
                : (data.message || 'No slots available on this day.');
            $('slotsContainer').innerHTML = `<span class="slot-hint">${hint}</span>`;
            return;
        }
        const booked = new Set(data.booked || []);
        $('slotsContainer').innerHTML = data.slots.map(s =>
            `<div class="slot-chip${booked.has(s) ? ' booked' : ''}" data-time="${s}"
            onclick="${booked.has(s) ? '' : `pickSlot(this,'${s}')`}">${s}</div>`
        ).join('') + [...booked].map(s => `<div class="slot-chip booked" title="Booked">${s}</div>`).join('');
    } catch { $('slotsContainer').innerHTML = '<span class="slot-hint">Could not load slots</span>'; }
}
function pickSlot(el, time) {
    document.querySelectorAll('.slot-chip').forEach(c => c.classList.remove('selected'));
    el.classList.add('selected'); $('selectedSlot').value = time; updateSummary();
}
window.pickSlot = pickSlot;

function updateSummary() {
    const pSel = $('bookPatient'), cSel = $('bookClinic'), dSel = $('bookDoctor');
    const slot = $('selectedSlot').value, dt = $('bookDate').value;
    const fee = $('bookOpFee').value, op = $('bookOpStatus').value;
    $('sumPatient').textContent = pSel.value ? pSel.options[pSel.selectedIndex].text : '—';
    $('sumClinic').textContent = cSel.value ? cSel.options[cSel.selectedIndex].text : '—';
    const dOpt = dSel.options[dSel.selectedIndex];
    $('sumDoctor').textContent = dSel.value ? dOpt.text.split(' — ')[0] : '—';
    $('sumSpec').textContent = dSel.value ? (dOpt.dataset.spec || dOpt.text.split(' — ')[1] || '—') : '—';
    $('sumDate').textContent = dt || '—';
    $('sumTime').textContent = slot || '—';
    $('sumFee').textContent = fee ? `₹${fee}` : '—';
    $('sumOp').textContent = op;
    const ready = pSel.value && cSel.value && dSel.value && dt && slot;
    $('summaryContent').classList.toggle('hidden', !ready);
    $('sumEmpty').classList.toggle('hidden', !!ready);
}

/* ── NEW PATIENT ────────────────────────────────── */
$('btnNewPatient').addEventListener('click', () => $('newPatientForm').classList.remove('hidden'));
$('btnCancelPatient').addEventListener('click', () => $('newPatientForm').classList.add('hidden'));
$('btnSavePatient').addEventListener('click', async () => {
    const name = $('newName').value.trim();
    if (!name) return showToast('Name required', 'error');
    try {
        const r = await fetch(`${API}/patients`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ patient_name: name, email: $('newEmail').value.trim(), phone: $('newPhone').value.trim() }),
        });
        const p = await r.json();
        showToast(`Patient "${p.patient_name}" registered (ID: ${p.patient_id})`);
        $('newPatientForm').classList.add('hidden');
        $('newName').value = $('newEmail').value = $('newPhone').value = '';
        await loadPatients();
        $('bookPatient').value = p.patient_id;
        updateSummary();
    } catch { showToast('Could not register patient', 'error'); }
});

/* ── BOOK APPOINTMENT ───────────────────────────── */
$('btnBookAppt').addEventListener('click', async () => {
    const body = {
        patient_id: $('bookPatient').value, clinic_id: $('bookClinic').value,
        doctor_id: $('bookDoctor').value, appt_date: $('bookDate').value,
        appt_time: $('selectedSlot').value, op_fee: +$('bookOpFee').value || 0,
        op_status: $('bookOpStatus').value,
    };

    // Show specific error for each missing field
    if (!body.patient_id) return showMsg('bookMsg', '⚠️ Please select a Patient.', 'error');
    if (!body.clinic_id) return showMsg('bookMsg', '⚠️ Please select a Clinic.', 'error');
    if (!body.doctor_id) return showMsg('bookMsg', '⚠️ Please select a Doctor.', 'error');
    if (!body.appt_date) return showMsg('bookMsg', '⚠️ Please select an Appointment Date.', 'error');
    if (!body.appt_time) return showMsg('bookMsg', '⚠️ Please click a Time Slot to select it (blue chips above).', 'error');

    try {
        const r = await fetch(`${API}/appointments`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        const d = await r.json();
        if (!r.ok) return showMsg('bookMsg', `❌ ${d.error}`, 'error');
        showMsg('bookMsg', `✅ Appointment #${d.appointment_id} booked! Slot at ${body.appt_time}`, 'success');
        showToast(`Slot at ${body.appt_time} confirmed!`);
        loadSlots();
    } catch { showMsg('bookMsg', '❌ Server error. Is Python running?', 'error'); }
});

/* ── MY APPOINTMENTS ────────────────────────────── */
$('btnRefreshAppts').addEventListener('click', refreshMyAppts);
async function refreshMyAppts() {
    const pid = $('myPatientFilter').value;
    const list = $('apptsList');
    if (!pid) { list.innerHTML = '<div class="empty-state">Select a patient first</div>'; return; }
    list.innerHTML = '<div class="empty-state skeleton" style="height:60px"></div>';
    try {
        const r = await fetch(`${API}/appointments?patient_id=${pid}`);
        const appts = await r.json();
        // Mini stats
        const total = appts.length;
        const upcoming = appts.filter(a => a.status === 'BOOKED').length;
        const done = appts.filter(a => a.status === 'COMPLETED').length;
        $('myTotal').textContent = total;
        $('myUpcoming').textContent = upcoming;
        $('myCompleted').textContent = done;
        $('myStats').style.display = total ? 'grid' : 'none';

        if (!appts.length) { list.innerHTML = '<div class="empty-state">No appointments found.</div>'; return; }
        list.innerHTML = appts.map(a => `
      <div class="appt-card">
        <div class="appt-left">
          <div class="appt-id">Appointment #${a.appointment_id}</div>
          <div class="appt-doctor">👨‍⚕️ ${a.doctor_name}</div>
          <div class="appt-sub">${a.speciality} · ${a.clinic_name}</div>
        </div>
        <div class="appt-mid">
          <div class="appt-info"><span class="lbl">Date</span><span class="val">📅 ${a.appt_date}</span></div>
          <div class="appt-info"><span class="lbl">Time</span><span class="val">🕐 ${a.appt_time}</span></div>
          <div class="appt-info"><span class="lbl">OP Fee</span><span class="val">₹${a.op_fee || 0}</span></div>
        </div>
        <div class="appt-right">
          <span class="status-badge s-${a.status}">${a.status}</span>
          <span class="op-badge op-${a.op_status}">${a.op_status}</span>
          ${a.status === 'BOOKED' ? `<button class="btn-ghost btn-sm" style="border-color:var(--danger);color:var(--danger);"
            onclick="openCancel(${a.appointment_id},'${a.doctor_name}','${a.appt_date}','${a.appt_time}')">Cancel</button>` : ''}
        </div>
      </div>`).join('');
    } catch { list.innerHTML = '<div class="empty-state">⚠️ Could not connect to server.</div>'; }
}

/* ── CANCEL MODAL ───────────────────────────────── */
function openCancel(id, doc, date, time) {
    cancelApptId = id;
    $('modalInfo').innerHTML = `<strong>Appt #${id}</strong><br>👨‍⚕️ ${doc}<br>📅 ${date} at ${time}`;
    $('modalMsg').classList.add('hidden');
    $('updateModal').classList.remove('hidden');
}
window.openCancel = openCancel;
$('btnCloseModal').addEventListener('click', () => $('updateModal').classList.add('hidden'));
$('updateModal').addEventListener('click', e => { if (e.target === $('updateModal')) $('updateModal').classList.add('hidden'); });
$('btnConfirmCancel').addEventListener('click', async () => {
    try {
        const r = await fetch(`${API}/appointments/${cancelApptId}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: 'CANCELLED' }),
        });
        const d = await r.json();
        if (!r.ok) return showMsg('modalMsg', `❌ ${d.error}`, 'error');
        showToast('Appointment cancelled.');
        $('updateModal').classList.add('hidden');
        refreshMyAppts();
    } catch { showMsg('modalMsg', '❌ Server error', 'error'); }
});

/* ── INIT ───────────────────────────────────────── */
(async () => {
    await loadPatients();
    $('bookDate').value = new Date().toISOString().split('T')[0];
    $('bookDate').min = new Date().toISOString().split('T')[0];
})();
