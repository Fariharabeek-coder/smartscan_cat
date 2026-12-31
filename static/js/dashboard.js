const data = JSON.parse(document.getElementById('chartData').textContent);
const colours = ['#0f8b8d', '#0b1f3a', '#5eb3b4', '#8a9bb5'];
for (const [name, set] of Object.entries(data)) {
  const ring = name === 'scans';
  new Chart(document.getElementById(`chart-${name}`), {
    type: ring ? 'doughnut' : 'bar',
    data: { labels: set.labels, datasets: [{ data: set.values, borderRadius: ring ? 0 : 6,
      backgroundColor: ring ? ['#1a8f55', '#c62f3b', '#d97706'] : colours }] },
    options: { maintainAspectRatio: false, plugins: { legend: { display: ring, position: 'bottom' } },
      scales: ring ? {} : { y: { beginAtZero: true, ...(name !== 'bands' ? { max: 100 } : { ticks: { precision: 0 } }) } } }
  });
}
