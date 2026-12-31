// Used by the upload, preview and processing pages.
const byId = id => document.getElementById(id);

// Upload page: drag and drop plus local preview
const drop = byId('drop');
if (drop) {
  const input = byId('file'), preview = byId('filePreview');
  let url = null;
  const render = () => {
    if (url) URL.revokeObjectURL(url);
    preview.replaceChildren();
    const file = input.files[0];
    if (!file) return;
    url = URL.createObjectURL(file);
    const element = document.createElement(file.type === 'application/pdf' ? 'iframe' : 'img');
    element.src = url;
    const name = document.createElement('p');
    name.textContent = `${file.name} (${(file.size / 1048576).toFixed(1)} MB)`;
    preview.append(name, element);
  };
  input.addEventListener('change', render);
  ['dragenter', 'dragover'].forEach(type => drop.addEventListener(type, e => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(type => drop.addEventListener(type, e => { e.preventDefault(); drop.classList.remove('over'); }));
  drop.addEventListener('drop', e => { input.files = e.dataTransfer.files; render(); });
  byId('uploadForm').addEventListener('reset', () => setTimeout(render));
}

// Preview page: rotate, crop, enhance, front-page choice
const canvas = byId('cropCanvas');
if (canvas) {
  const context = canvas.getContext('2d'), image = new Image();
  let turn = 0, box = null, start = null;
  const draw = () => {
    const sideways = turn % 180 !== 0;
    const scale = Math.min(1, 900 / Math.max(image.width, image.height));
    const w = image.width * scale, h = image.height * scale;
    canvas.width = sideways ? h : w;
    canvas.height = sideways ? w : h;
    context.save();
    context.filter = byId('enhance').checked ? 'contrast(1.25) brightness(1.04)' : 'none';
    context.translate(canvas.width / 2, canvas.height / 2);
    context.rotate(turn * Math.PI / 180);
    context.drawImage(image, -w / 2, -h / 2, w, h);
    context.restore();
    if (box) {
      context.strokeStyle = '#0f8b8d';
      context.lineWidth = 3;
      context.strokeRect(box[0] * canvas.width, box[1] * canvas.height, box[2] * canvas.width, box[3] * canvas.height);
    }
  };
  const point = e => {
    const r = canvas.getBoundingClientRect();
    return [Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1)];
  };
  const reset = () => { box = null; byId('crop').value = 'null'; draw(); };
  canvas.addEventListener('pointerdown', e => { start = point(e); canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', e => {
    if (!start) return;
    const p = point(e);
    box = [Math.min(start[0], p[0]), Math.min(start[1], p[1]), Math.abs(p[0] - start[0]), Math.abs(p[1] - start[1])];
    draw();
  });
  canvas.addEventListener('pointerup', () => {
    start = null;
    if (box && (box[2] < 0.1 || box[3] < 0.1)) reset();
    else byId('crop').value = JSON.stringify(box);
  });
  document.querySelectorAll('[data-rotate]').forEach(button => button.addEventListener('click', () => {
    turn = (turn + Number(button.dataset.rotate) + 360) % 360;
    byId('rotate').value = turn;
    reset();
  }));
  document.querySelectorAll('.thumb').forEach(thumb => thumb.addEventListener('click', () => {
    document.querySelectorAll('.thumb').forEach(t => t.classList.toggle('active', t === thumb));
    byId('frontPage').value = thumb.dataset.page;
    box = null;
    byId('crop').value = 'null';
    image.src = canvas.dataset.base.replace(/0$/, thumb.dataset.page);
  }));
  byId('clearCrop').addEventListener('click', reset);
  byId('enhance').addEventListener('change', draw);
  image.addEventListener('load', draw);
  image.src = canvas.dataset.src;
}

// Processing page
const processing = byId('processing');
if (processing) {
  const run = async () => {
    byId('procActions').hidden = true;
    byId('procStatus').textContent = 'Correcting the page, finding cells and reading values...';
    try {
      const response = await fetch(processing.dataset.url, { method: 'POST',
        headers: { 'X-CSRF-Token': document.querySelector('meta[name=csrf-token]').content } });
      const data = await response.json();
      if (data.ok) { location.replace(data.next); return; }
      byId('procStatus').textContent = data.error;
      byId('manual').hidden = !data.manual;
      if (data.manual) byId('manual').href = data.manual;
    } catch {
      byId('procStatus').textContent = 'The server could not be reached or your session ended. Try again.';
      byId('manual').hidden = true;
    }
    byId('procActions').hidden = false;
  };
  byId('retry').addEventListener('click', run);
  run();
}
