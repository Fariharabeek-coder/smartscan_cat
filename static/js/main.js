// Shared behaviour: mobile menu, confirmations, select-all, question pattern editor.
document.getElementById('menuBtn')?.addEventListener('click', e => {
  e.stopPropagation();
  document.getElementById('sidebar').classList.toggle('open');
});
document.querySelector('.content')?.addEventListener('click', () => document.getElementById('sidebar').classList.remove('open'));

document.querySelectorAll('form[data-confirm]').forEach(form => form.addEventListener('submit', e => {
  if (!confirm(form.dataset.confirm)) e.preventDefault();
}));

document.getElementById('selectAll')?.addEventListener('change', e => {
  document.querySelectorAll('.row-check').forEach(box => { box.checked = e.target.checked; });
});

const pattern = document.getElementById('pattern');
if (pattern) {
  const blank = pattern.querySelector('tr').cloneNode(true);
  document.getElementById('addRow').addEventListener('click', () => {
    const row = blank.cloneNode(true);
    row.querySelectorAll('input').forEach(input => { input.value = ''; });
    pattern.appendChild(row);
  });
  pattern.addEventListener('click', e => {
    if (e.target.classList.contains('remove-row') && pattern.rows.length > 1) e.target.closest('tr').remove();
  });
}
