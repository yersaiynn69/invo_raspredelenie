let state = {
  driversFile: null,
  ordersFile: null,
  uploaded: false,
  geoAnomalies: [],
  resultData: null,
  activeTab: 'summary',
};

function toast(msg, isError = false) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.background = isError ? '#dc2626' : '#1e293b';
  el.classList.remove('hidden');
  setTimeout(() => el.classList.add('hidden'), 3500);
}

async function loadConfig() {
  const res = await fetch('/api/config');
  const cfg = await res.json();
  const form = document.getElementById('config-form');
  for (const [key, val] of Object.entries(cfg)) {
    const input = form.elements[key];
    if (!input) continue;
    if (key === 'radii_km' && Array.isArray(val)) {
      input.value = val.join(', ');
    } else {
      input.value = val;
    }
  }
}

async function saveConfig() {
  const form = document.getElementById('config-form');
  const data = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.name === 'radii_km') {
      data.radii_km = el.value.split(',').map(s => parseFloat(s.trim())).filter(n => !isNaN(n));
    } else if (el.type === 'number') {
      data[el.name] = parseFloat(el.value);
    }
  }
  const res = await fetch('/api/config', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (res.ok) {
    toast('Параметры сохранены');
    if (state.uploaded) await refreshAnomalies();
  } else {
    toast('Ошибка сохранения параметров', true);
  }
}

function setupDropzone(zoneId, inputId, nameId, fileKey) {
  const zone = document.getElementById(zoneId);
  const input = document.getElementById(inputId);
  const nameEl = document.getElementById(nameId);

  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('dragover'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
  zone.addEventListener('drop', e => {
    e.preventDefault();
    zone.classList.remove('dragover');
    if (e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      onFileSelected(input, nameEl, fileKey);
    }
  });
  input.addEventListener('change', () => onFileSelected(input, nameEl, fileKey));
}

function onFileSelected(input, nameEl, fileKey) {
  if (input.files.length) {
    state[fileKey] = input.files[0];
    nameEl.textContent = input.files[0].name;
  }
  document.getElementById('upload-btn').disabled = !(state.driversFile && state.ordersFile);
}

async function uploadFiles() {
  const formData = new FormData();
  formData.append('drivers_file', state.driversFile);
  formData.append('orders_file', state.ordersFile);

  const btn = document.getElementById('upload-btn');
  btn.disabled = true;
  document.getElementById('upload-status').textContent = 'Загрузка...';

  try {
    const res = await fetch('/api/upload', { method: 'POST', body: formData });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Ошибка загрузки');

    state.uploaded = true;
    state.geoAnomalies = data.geo_anomalies || [];
    document.getElementById('upload-status').textContent =
      `Заказов: ${data.orders_count}, водителей: ${data.drivers_count}, формат: ${data.orders_format}`;
    renderAnomalies();
    document.getElementById('route-btn').disabled = false;
    toast('Файлы загружены');
  } catch (e) {
    document.getElementById('upload-status').textContent = e.message;
    toast(e.message, true);
  } finally {
    btn.disabled = !(state.driversFile && state.ordersFile);
  }
}

async function refreshAnomalies() {
  const res = await fetch('/api/parse', { method: 'POST' });
  const data = await res.json();
  state.geoAnomalies = data.geo_anomalies || [];
  renderAnomalies();
}

function renderAnomalies() {
  const section = document.getElementById('anomalies-section');
  const tbody = document.querySelector('#anomalies-table tbody');
  tbody.innerHTML = '';

  if (!state.geoAnomalies.length) {
    section.classList.add('hidden');
    return;
  }
  section.classList.remove('hidden');

  state.geoAnomalies.forEach((a, i) => {
    const tr = document.createElement('tr');
    tr.dataset.index = i;
    tr.innerHTML = `
      <td>${a.entity_type}</td>
      <td>${a.entity_id}</td>
      <td>${a.field}</td>
      <td><input class="anomaly-input" type="number" step="0.0001" data-field="lat" value="${a.lat}"></td>
      <td><input class="anomaly-input" type="number" step="0.0001" data-field="lon" value="${a.lon}"></td>
      <td>${a.label || ''}</td>
    `;
    tr.dataset.origLat = a.lat;
    tr.dataset.origLon = a.lon;
    tbody.appendChild(tr);
  });
}

function collectFixes() {
  const fixes = [];
  document.querySelectorAll('#anomalies-table tbody tr').forEach(tr => {
    const i = parseInt(tr.dataset.index);
    const a = state.geoAnomalies[i];
    const lat = parseFloat(tr.querySelector('[data-field="lat"]').value);
    const lon = parseFloat(tr.querySelector('[data-field="lon"]').value);
    if (lat !== a.lat || lon !== a.lon) {
      fixes.push({
        entity_type: a.entity_type,
        entity_id: a.entity_id,
        field: a.field,
        lat, lon,
        orig_lat: parseFloat(tr.dataset.origLat),
        orig_lon: parseFloat(tr.dataset.origLon),
        label: a.label,
      });
    }
  });
  return fixes;
}

async function runRouting() {
  const btn = document.getElementById('route-btn');
  btn.disabled = true;
  document.getElementById('route-stats').textContent = 'Расчёт...';

  try {
    const fixes = collectFixes();
    const res = await fetch('/api/route', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ fixes }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Ошибка маршрутизации');

    state.resultData = data;
    const s = data.stats || {};
    document.getElementById('route-stats').textContent =
      `Водителей: ${s.used_drivers}/${s.total_drivers} | ` +
      `Заказов: ${s.assigned_orders} распределено, ${s.unassigned_count} нераспределено | ` +
      `Аномалий: ${s.anomalous_count} | Время: ${s.elapsed_sec} сек`;

    populateDriverFilter(data);
    renderResults();
    document.getElementById('results-section').classList.remove('hidden');
    toast('Маршруты построены');
  } catch (e) {
    document.getElementById('route-stats').textContent = e.message;
    toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
}

function populateDriverFilter(data) {
  const sel = document.getElementById('driver-filter');
  sel.innerHTML = '<option value="">Все</option>';
  const names = new Set();
  (data.summary || []).forEach(r => {
    if (r['Имя']) names.add(r['Имя']);
  });
  [...names].sort().forEach(n => {
    const opt = document.createElement('option');
    opt.value = n;
    opt.textContent = n;
    sel.appendChild(opt);
  });
}

function renderResults() {
  if (!state.resultData) return;
  const filter = document.getElementById('driver-filter').value;
  const rows = state.activeTab === 'summary'
    ? state.resultData.summary
    : state.resultData.detail;

  let filtered = rows || [];
  if (filter && state.activeTab === 'detail') {
    filtered = filtered.filter(r => r['Водитель'] === filter);
  } else if (filter && state.activeTab === 'summary') {
    filtered = filtered.filter(r => r['Имя'] === filter);
  }

  const table = document.getElementById('results-table');
  if (!filtered.length) {
    table.querySelector('thead').innerHTML = '';
    table.querySelector('tbody').innerHTML = '<tr><td>Нет данных</td></tr>';
    return;
  }

  const cols = Object.keys(filtered[0]);
  table.querySelector('thead').innerHTML =
    '<tr>' + cols.map(c => `<th>${c}</th>`).join('') + '</tr>';
  table.querySelector('tbody').innerHTML = filtered.map(row =>
    '<tr>' + cols.map(c => `<td>${row[c] ?? ''}</td>`).join('') + '</tr>'
  ).join('');
}

async function exportExcel() {
  const res = await fetch('/api/export', { method: 'POST' });
  if (!res.ok) {
    const err = await res.json();
    toast(err.error || 'Ошибка экспорта', true);
    return;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'invotaxi_routes.xlsx';
  a.click();
  URL.revokeObjectURL(url);
  toast('Excel скачан');
}

document.addEventListener('DOMContentLoaded', () => {
  loadConfig();
  setupDropzone('drivers-dropzone', 'drivers-file', 'drivers-name', 'driversFile');
  setupDropzone('orders-dropzone', 'orders-file', 'orders-name', 'ordersFile');

  document.getElementById('upload-btn').addEventListener('click', uploadFiles);
  document.getElementById('save-config-btn').addEventListener('click', saveConfig);
  document.getElementById('route-btn').addEventListener('click', runRouting);
  document.getElementById('export-btn').addEventListener('click', exportExcel);
  document.getElementById('driver-filter').addEventListener('change', renderResults);

  document.querySelectorAll('.tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      state.activeTab = tab.dataset.tab;
      renderResults();
    });
  });
});
