// Mark editing: live server-side recalculation and confirmed save.
const form = document.getElementById('marksForm');
if (form) {
  let timer = null, latest = null;
  const set = (id, value) => { document.getElementById(id).textContent = value; };

  async function recalculate() {
    const response = await fetch(form.dataset.recalc, { method: 'POST', body: new FormData(form) });
    if (!response.ok) return;
    latest = await response.json();
    set('sumA', latest.part_a); set('sumBC', latest.part_bc); set('sumTotal', latest.total);
    set('sumMax', latest.max); set('sumPct', `${latest.percentage}%`);
    const words = form.querySelector('[name=grand_total_words]');
    if (words && (!words.value || words.dataset.auto)) {
      const names = ['ZERO', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX', 'SEVEN', 'EIGHT', 'NINE'];
      const total = Number(latest.total);
      words.value = total > 0 ? [...String(Math.floor(total))].map(d => names[d]).join(' ') + (total % 1 ? ' POINT FIVE' : '') : '';
      words.dataset.auto = '1';
    }
    const box = document.getElementById('problems');
    box.replaceChildren(...[['danger', latest.errors], ['warning', latest.warnings]].filter(([, list]) => list.length)
      .map(([type, list]) => {
        const alert = document.createElement('div');
        alert.className = `alert alert-${type} py-2`;
        list.forEach(text => { const line = document.createElement('div'); line.textContent = text; alert.append(line); });
        return alert;
      }));
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(recalculate, 250); };

  form.addEventListener('input', e => {
    if (e.target.name === 'grand_total_words') delete e.target.dataset.auto;
    const row = e.target.closest('.q-row');
    if (row && e.target.classList.contains('q-mark')) {
      row.querySelector('.q-status').value = e.target.value === '' ? 'unreadable' : 'attempted';
    }
    later();
  });
  form.addEventListener('change', e => {
    const row = e.target.closest('.q-row');
    if (!row) return later();
    if (e.target.classList.contains('q-status')) {
      if (e.target.value !== 'attempted') row.querySelector('.q-mark').value = '';
    }
    if (e.target.classList.contains('q-move') && e.target.value) {
      // Swap this row's value with the chosen question
      const other = [...form.querySelectorAll('.q-row')].find(r => r.dataset.label === e.target.value);
      for (const selector of ['.q-status', '.q-mark']) {
        const a = row.querySelector(selector), b = other.querySelector(selector);
        [a.value, b.value] = [b.value, a.value];
      }
      e.target.value = '';
    }
    later();
  });

  form.addEventListener('submit', async e => {
    e.preventDefault();
    const action = e.submitter?.value || 'verify';
    clearTimeout(timer);
    await recalculate();
    const summary = latest ? `Grand total ${latest.total} of ${latest.max} (${latest.percentage}%).` : '';
    if (!confirm(`${action === 'approve' ? 'Approve and save' : 'Save'} these marks? ${summary}`)) return;
    const body = new FormData(form);
    body.set('action', action);
    try {
      const response = await fetch(form.action, { method: 'POST', body });
      const data = await response.json();
      if (data.ok) location.href = data.next;
      else alert(data.error);
    } catch {
      alert('Save failed: the server could not be reached or your session ended. Reload and try again.');
    }
  });
  recalculate();
}
