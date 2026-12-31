// Image viewer, cell highlighting and student lookup.
const image = document.getElementById('sheetImage'), stage = document.getElementById('stage');
const overlay = document.getElementById('overlay'), kind = document.getElementById('imageKind');
const regions = JSON.parse(document.getElementById('regions').textContent);
let zoom = 1, angle = 0;

regions.forEach(region => {
  const div = document.createElement('div');
  div.dataset.key = region.key;
  const [x, y, w, h] = region.box.map(v => `${v * 100}%`);
  Object.assign(div.style, { left: x, top: y, width: w, height: h });
  overlay.append(div);
});
function load() {
  image.src = kind.value;
  overlay.hidden = !(kind.selectedOptions[0].dataset.regions && document.getElementById('showRegions').checked);
}
const apply = () => { stage.style.width = `${zoom * 100}%`; stage.style.transform = `rotate(${angle}deg)`; };
kind.addEventListener('change', load);
document.getElementById('showRegions').addEventListener('change', load);
document.querySelectorAll('[data-zoom]').forEach(b => b.addEventListener('click', () => {
  zoom = Math.min(4, Math.max(0.5, zoom * Number(b.dataset.zoom)));
  apply();
}));
document.getElementById('turn').addEventListener('click', () => { angle = (angle + 90) % 360; apply(); });
load();

const register = document.querySelector('[name=register_number]'), note = document.getElementById('studentNote');
async function lookup() {
  if (!register.value.trim()) return;
  const response = await fetch(`/api/student?register=${encodeURIComponent(register.value.trim())}`);
  const student = await response.json();
  const fields = ['roll_number', 'department_id', 'semester', 'year', 'section'];
  fields.forEach(f => { document.querySelector(`[name=${f}]`).readOnly = student.found; });
  if (student.found) {
    fields.forEach(f => { document.querySelector(`[name=${f}]`).value = student[f] ?? ''; });
    note.textContent = 'Existing student. Their record is shown and will not be changed here.';
  } else {
    note.textContent = 'New register number. A student record will be created from these details.';
  }
}
register.addEventListener('change', lookup);
lookup();
