/* ======================================================
   MedConnect – main.js  (all UI + API logic)
   ====================================================== */

const API = 'http://localhost:5000/api';

// ── Global state ──────────────────────────────────────────
let allClinics   = [];   // full data from /api/clinics
let allPatients  = [];
let currentApptId = null; // for update modal

// ── DOM helpers ───────────────────────────────────────────
const $ = id => document.getElementById(id);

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

// ══════════════════════════════════════════════════════════
//  NAV TABS
// ══════════════════════════════════════════════════════════
document.querySelectorAll('.nav-tab').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-section').forEach(s => s.classList.add('hidden'));
    tab.classList.add('active');
    $(`tab-${tab.dataset.tab}`).classList.remove('hidden');
    if (tab.dataset.tab === 'book') populateBookForm();
    if (tab.dataset.tab === 'tracker') loadAppointments();
  });
});

// ══════════════════════════════════════════════════════════
//  LOCATION
// ══════════════════════════════════════════════════════════
$('btnGPS').addEventListener('click', () => {
  if (!navigator.geolocation) return showToast('Geolocation not supported', 'error');
  navigator.geolocation.getCurrentPosition(pos => {
    $('userLat').value = pos.coords.latitude.toFixed(4);
    $('userLon').value = pos.coords.longitude.toFixed(4);
    loadClinics();
  }, () => showToast('Could not get location', 'error'));
});

$('btnLoadClinics').addEventListener('click', loadClinics);

// ══════════════════════════════════════════════════════════
//  LOAD & RENDER CLINICS
// ══════════════════════════════════════════════════════════
async function loadClinics() {
  const lat = $('userLat').value;
  const lon = $('userLon').value;
  const grid = $('clinicsGrid');
  grid.innerHTML = '<div class="empty-state skeleton" style="height:120px"></div>';

  let url = `${API}/clinics`;
  if (lat && lon) url += `?lat=${lat}&lon=${lon}`;

  try {
    const res  = await fetch(url);
    allClinics = await res.json();
    $('clinicCount').textContent = allClinics.length;
    renderClinics(allClinics);
  } catch (e) {
    grid.innerHTML = '<div class="empty-state">⚠️ Could not connect to server. Is Python running?</div>';
  }
}

function renderClinics(clinics) {
  const search = ($('searchInput').value || '').toLowerCase();
  const specFilter = $('specialityFilter').value;

  const filtered = clinics.map(c => {
    let docs = c.doctors;
    if (search)     docs = docs.filter(d => d.doctor_name.toLowerCase().includes(search) || d.speciality.toLowerCase().includes(search));
    if (specFilter) docs = docs.filter(d => d.speciality === specFilter);
    return { ...c, _filteredDocs: docs };
  }).filter(c => c._filteredDocs.length > 0 || (!search && !specFilter));

  const grid = $('clinicsGrid');
  if (!filtered.length) {
    grid.innerHTML = '<div class="empty-state">No results found for your search.</div>';
    return;
  }

  // Group doctor+roster rows by doctor inside a clinic
  grid.innerHTML = filtered.map(c => {
    // Unique doctors (may have multiple roster rows)
    const docMap = {};
    (c._filteredDocs || c.doctors).forEach(d => {
      if (!docMap[d.doctor_id]) docMap[d.doctor_id] = { ...d, schedules: [] };
      docMap[d.doctor_id].schedules.push(`${d.day} ${d.start_time}–${d.end_time}`);
    });
    const docRows = Object.values(docMap).map(d => `
      <div class="doctor-row" data-clinic-id="${c.clinic_id}" data-doctor-id="${d.doctor_id}"
           data-doctor-name="${d.doctor_name}" data-speciality="${d.speciality}"
           data-clinic-name="${c.clinic_name}">
        <div class="doc-info">
          <div class="doc-name">👨‍⚕️ ${d.doctor_name}</div>
          <div class="doc-spec">${d.speciality}</div>
          <div class="doc-schedule">📅 ${d.schedules.join(' | ')}</div>
        </div>
        <button class="btn-book-inline"
          onclick="handleQuickBook(${c.clinic_id}, ${d.doctor_id}, '${d.doctor_name}', '${d.speciality}', '${c.clinic_name}')">
          Book Slot
        </button>
      </div>
    `).join('');

    const distHtml = c.distance_km != null
      ? `<span class="dist-badge">📍 ${c.distance_km} km</span>` : '';

    return `
      <div class="clinic-card">
        <div class="clinic-header">
          <h3>${c.clinic_name}</h3>
          <div class="clinic-meta">
            <span>📍 ${c.address}</span>
            <span>📞 ${c.phone}</span>
            ${distHtml}
          </div>
        </div>
        <div class="doctor-list">
          <h4>Doctors Available (${Object.keys(docMap).length})</h4>
          ${docRows || '<p class="slot-hint">No doctors available</p>'}
        </div>
      </div>
    `;
  }).join('');
}

// Live search / filter
$('searchInput').addEventListener('input', () => renderClinics(allClinics));
$('specialityFilter').addEventListener('change', () => renderClinics(allClinics));

// ══════════════════════════════════════════════════════════
//  QUICK BOOK (click Book Slot from clinic card)
// ══════════════════════════════════════════════════════════
function handleQuickBook(clinicId, doctorId, doctorName, speciality, clinicName) {
  // Switch to book tab
  document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-section').forEach(s => s.classList.add('hidden'));
  document.querySelector('[data-tab="book"]').classList.add('active');
  $('tab-book').classList.remove('hidden');

  populateBookForm().then(() => {
    $('bookClinic').value = clinicId;
    handleClinicChange().then(() => {
      $('bookDoctor').value = doctorId;
      updateSummary();
    });
  });
}

// ══════════════════════════════════════════════════════════
//  BOOK FORM
// ══════════════════════════════════════════════════════════
async function populateBookForm() {
  // Patients
  try {
    const res = await fetch(`${API}/patients`);
    allPatients = await res.json();
    const sel = $('bookPatient');
    sel.innerHTML = '<option value="">— select patient —</option>';
    allPatients.forEach(p => {
      const o = document.createElement('option');
      o.value = p.patient_id;
      o.textContent = `${p.patient_name} (${p.phone})`;
      sel.appendChild(o);
    });
    // Also fill tracker
    const trackerSel = $('trackerPatient');
    trackerSel.innerHTML = '<option value="">All Patients</option>';
    allPatients.forEach(p => {
      const o = document.createElement('option');
      o.value = p.patient_id;
      o.textContent = p.patient_name;
      trackerSel.appendChild(o);
    });
  } catch (e) { /* server not started yet */ }

  // Clinics
  if (!allClinics.length) {
    try {
      const res = await fetch(`${API}/clinics`);
      allClinics = await res.json();
    } catch (e) {}
  }
  const clinicSel = $('bookClinic');
  clinicSel.innerHTML = '<option value="">— select clinic —</option>';
  allClinics.forEach(c => {
    const o = document.createElement('option');
    o.value = c.clinic_id;
    o.textContent = c.clinic_name;
    clinicSel.appendChild(o);
  });

  $('bookDate').min = new Date().toISOString().split('T')[0];
}

$('bookClinic').addEventListener('change', handleClinicChange);

async function handleClinicChange() {
  const clinicId = +$('bookClinic').value;
  const docSel = $('bookDoctor');
  docSel.innerHTML = '<option value="">— select doctor —</option>';
  docSel.disabled = true;
  $('slotsContainer').innerHTML = '<span class="slot-hint">Select doctor &amp; date to see slots</span>';
  $('selectedSlot').value = '';

  if (!clinicId) return;
  const clinic = allClinics.find(c => c.clinic_id === clinicId);
  if (!clinic) return;

  // Unique doctors in this clinic
  const docMap = {};
  clinic.doctors.forEach(d => { docMap[d.doctor_id] = d; });
  Object.values(docMap).forEach(d => {
    const o = document.createElement('option');
    o.value = d.doctor_id;
    o.textContent = `${d.doctor_name} — ${d.speciality}`;
    o.dataset.spec = d.speciality;
    docSel.appendChild(o);
  });
  docSel.disabled = false;
  updateSummary();
}

$('bookDoctor').addEventListener('change', () => { loadSlots(); updateSummary(); });
$('bookDate').addEventListener('change', () => { loadSlots(); updateSummary(); });
$('bookOpFee').addEventListener('input', updateSummary);
$('bookOpStatus').addEventListener('change', updateSummary);
$('bookPatient').addEventListener('change', updateSummary);

async function loadSlots() {
  const doctorId = $('bookDoctor').value;
  const clinicId = $('bookClinic').value;
  const date     = $('bookDate').value;
  if (!doctorId || !clinicId || !date) return;

  $('slotsContainer').innerHTML = '<span class="slot-hint">Loading slots…</span>';
  $('selectedSlot').value = '';

  try {
    const res  = await fetch(`${API}/slots?doctor_id=${doctorId}&clinic_id=${clinicId}&date=${date}`);
    const data = await res.json();

    if (!data.slots || data.slots.length === 0) {
      $('slotsContainer').innerHTML = `<span class="slot-hint">${data.message || 'No slots available on this day'}</span>`;
      return;
    }

    const bookedSet = new Set(data.booked || []);
    $('slotsContainer').innerHTML = data.slots.map(s => `
      <div class="slot-chip${bookedSet.has(s) ? ' booked' : ''}" data-time="${s}"
           onclick="${bookedSet.has(s) ? '' : `selectSlot(this,'${s}')`}">
        ${s}
      </div>
    `).join('') + (data.booked && data.booked.length ? data.booked.map(s => `
      <div class="slot-chip booked" title="Already booked">${s}</div>
    `).join('') : '');
  } catch (e) {
    $('slotsContainer').innerHTML = '<span class="slot-hint">Could not load slots</span>';
  }
}

function selectSlot(el, time) {
  document.querySelectorAll('.slot-chip').forEach(c => c.classList.remove('selected'));
  el.classList.add('selected');
  $('selectedSlot').value = time;
  updateSummary();
}

function updateSummary() {
  const patSel    = $('bookPatient');
  const clinicSel = $('bookClinic');
  const docSel    = $('bookDoctor');
  const slot      = $('selectedSlot').value;
  const date      = $('bookDate').value;
  const fee       = $('bookOpFee').value;
  const opStatus  = $('bookOpStatus').value;

  const patName     = patSel.options[patSel.selectedIndex]?.text || '—';
  const clinicName  = clinicSel.options[clinicSel.selectedIndex]?.text || '—';
  const docOpt      = docSel.options[docSel.selectedIndex];
  const docName     = docOpt?.text.split(' — ')[0] || '—';
  const spec        = docOpt?.dataset?.spec || docOpt?.text.split(' — ')[1] || '—';

  $('sumPatient').textContent  = patSel.value   ? patName : '—';
  $('sumClinic').textContent   = clinicSel.value ? clinicName : '—';
  $('sumDoctor').textContent   = docSel.value    ? docName : '—';
  $('sumSpec').textContent     = spec;
  $('sumDate').textContent     = date || '—';
  $('sumTime').textContent     = slot || '—';
  $('sumFee').textContent      = fee  ? `₹${fee}` : '—';
  $('sumOpStatus').textContent = opStatus;

  const isReady = patSel.value && clinicSel.value && docSel.value && date && slot;
  $('summaryContent').classList.toggle('hidden', !isReady);
  document.querySelector('.summary-empty').classList.toggle('hidden', !!isReady);
}

// ── New patient ────────────────────────────────────────────
$('btnNewPatient').addEventListener('click', () => {
  $('newPatientForm').classList.remove('hidden');
});
$('btnCancelPatient').addEventListener('click', () => {
  $('newPatientForm').classList.add('hidden');
});
$('btnSavePatient').addEventListener('click', async () => {
  const name  = $('newName').value.trim();
  const email = $('newEmail').value.trim();
  const phone = $('newPhone').value.trim();
  if (!name) return showToast('Name is required', 'error');
  try {
    const res  = await fetch(`${API}/patients`, {
      method: 'POST',
      headers: { 'Content-Type':'application/json' },
      body: JSON.stringify({ patient_name: name, email, phone }),
    });
    const p = await res.json();
    showToast(`Patient "${p.patient_name}" created (ID: ${p.patient_id})`);
    $('newPatientForm').classList.add('hidden');
    $('newName').value = $('newEmail').value = $('newPhone').value = '';
    await populateBookForm();
    $('bookPatient').value = p.patient_id;
    updateSummary();
  } catch (e) { showToast('Could not save patient', 'error'); }
});

// ── Book appointment ──────────────────────────────────────
$('btnBookAppt').addEventListener('click', async () => {
  const patient_id = $('bookPatient').value;
  const clinic_id  = $('bookClinic').value;
  const doctor_id  = $('bookDoctor').value;
  const appt_date  = $('bookDate').value;
  const appt_time  = $('selectedSlot').value;
  const op_fee     = +$('bookOpFee').value || 0;
  const op_status  = $('bookOpStatus').value;

  if (!patient_id || !clinic_id || !doctor_id || !appt_date || !appt_time) {
    return showMsg('bookMsg', '⚠️ Please complete all fields and select a time slot.', 'error');
  }

  try {
    const res  = await fetch(`${API}/appointments`, {
      method: 'POST',
      headers: { 'Content-Type':'application/json' },
      body: JSON.stringify({ patient_id, doctor_id, clinic_id, appt_date, appt_time, op_fee, op_status }),
    });
    const data = await res.json();
    if (!res.ok) return showMsg('bookMsg', `❌ ${data.error}`, 'error');
    showMsg('bookMsg', `✅ Appointment #${data.appointment_id} booked successfully!`, 'success');
    showToast(`Slot booked at ${appt_time}!`);
    // reset slots
    loadSlots();
    updateSummary();
  } catch (e) { showMsg('bookMsg', '❌ Server error. Is Python running?', 'error'); }
});

// ══════════════════════════════════════════════════════════
//  MY APPOINTMENTS (TRACKER)
// ══════════════════════════════════════════════════════════
$('btnLoadAppts').addEventListener('click', loadAppointments);

async function loadAppointments() {
  const pid = $('trackerPatient').value;
  let url = `${API}/appointments`;
  if (pid) url += `?patient_id=${pid}`;

  const list = $('apptsList');
  list.innerHTML = '<div class="empty-state skeleton" style="height:80px"></div>';

  try {
    const res   = await fetch(url);
    const appts = await res.json();
    if (!appts.length) {
      list.innerHTML = '<div class="empty-state">No appointments found.</div>';
      return;
    }
    list.innerHTML = appts.map(a => `
      <div class="appt-card">
        <div class="appt-left">
          <div class="appt-id">Appointment #${a.appointment_id}</div>
          <div class="appt-doctor">👨‍⚕️ ${a.doctor_name}</div>
          <div class="appt-sub">${a.speciality} · ${a.clinic_name}</div>
          <div class="appt-sub" style="margin-top:4px">👤 ${a.patient_name} · 📞 ${a.patient_phone}</div>
        </div>
        <div class="appt-mid">
          <div class="appt-info"><span class="lbl">Date</span><span class="val">📅 ${a.appt_date}</span></div>
          <div class="appt-info"><span class="lbl">Time</span><span class="val">🕐 ${a.appt_time}</span></div>
          <div class="appt-info"><span class="lbl">OP Fee</span><span class="val">₹${a.op_fee || 0}</span></div>
        </div>
        <div class="appt-right">
          <span class="status-badge s-${a.status}">${a.status}</span>
          <span class="op-badge op-${a.op_status}">${a.op_status}</span>
          <button class="btn-ghost btn-sm" onclick="openUpdateModal(${a.appointment_id},'${a.status}',${a.op_fee||0},'${a.op_status}','${a.doctor_name}','${a.appt_date}','${a.appt_time}')">
            ✏️ Update
          </button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty-state">⚠️ Could not connect to server.</div>';
  }
}

// ══════════════════════════════════════════════════════════
//  UPDATE MODAL
// ══════════════════════════════════════════════════════════
function openUpdateModal(id, status, fee, opStatus, docName, date, time) {
  currentApptId = id;
  $('modalStatus').value   = status;
  $('modalFee').value      = fee;
  $('modalOpStatus').value = opStatus;
  $('modalInfo').innerHTML = `
    <strong>Appt #${id}</strong><br>
    👨‍⚕️ ${docName}<br>
    📅 ${date} at 🕐 ${time}
  `;
  $('modalMsg').classList.add('hidden');
  $('updateModal').classList.remove('hidden');
}

$('btnCloseModal').addEventListener('click', () => $('updateModal').classList.add('hidden'));
$('updateModal').addEventListener('click', e => {
  if (e.target === $('updateModal')) $('updateModal').classList.add('hidden');
});

$('btnSaveUpdate').addEventListener('click', async () => {
  const body = {
    status:    $('modalStatus').value,
    op_fee:    +$('modalFee').value,
    op_status: $('modalOpStatus').value,
  };
  try {
    const res  = await fetch(`${API}/appointments/${currentApptId}`, {
      method: 'PATCH',
      headers: { 'Content-Type':'application/json' },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) return showMsg('modalMsg', `❌ ${data.error}`, 'error');
    showToast('Appointment updated successfully!');
    $('updateModal').classList.add('hidden');
    loadAppointments();
  } catch (e) { showMsg('modalMsg', '❌ Server error', 'error'); }
});

// ══════════════════════════════════════════════════════════
//  INIT
// ══════════════════════════════════════════════════════════
window.handleQuickBook = handleQuickBook;
window.selectSlot      = selectSlot;
window.openUpdateModal = openUpdateModal;

// Set default date to today
$('bookDate').value = new Date().toISOString().split('T')[0];
