const $ = id => document.getElementById(id);
const video = $('video'), shot = $('shot'), message = $('cameraMsg');
let stream = null, facing = 'environment', ready = false;

const show = (ids, visible) => ids.forEach(id => { $(id).hidden = !visible; });
const stop = () => { stream?.getTracks().forEach(track => track.stop()); stream = null; };

async function start() {
  stop();
  if (!navigator.mediaDevices?.getUserMedia) {
    message.textContent = 'This browser blocks the camera here. Open the site on localhost or over HTTPS, or use Upload.';
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: false,
      video: { facingMode: { ideal: facing }, width: { ideal: 2560 }, height: { ideal: 1920 } } });
    video.srcObject = stream;
    await video.play();
    ready = false;
    show(['video', 'guide', 'capture', 'switchCam'], true);
    show(['shot', 'retake', 'use', 'openCam'], false);
    message.textContent = 'Fit the whole front page inside the dashed box, then capture.';
  } catch (error) {
    message.textContent = error.name === 'NotAllowedError'
      ? 'Camera permission was refused. Allow it from the address bar, then press Open camera.'
      : 'No usable camera was found. Use Upload instead.';
    show(['openCam'], true);
  }
}

$('openCam').addEventListener('click', start);
$('switchCam').addEventListener('click', () => { facing = facing === 'user' ? 'environment' : 'user'; start(); });
$('retake').addEventListener('click', start);
$('capture').addEventListener('click', () => {
  if (!video.videoWidth) return;
  shot.width = video.videoWidth;
  shot.height = video.videoHeight;
  shot.getContext('2d').drawImage(video, 0, 0);
  shot.toBlob(blob => {
    const files = new DataTransfer();
    files.items.add(new File([blob], `camera-${Date.now()}.jpg`, { type: 'image/jpeg' }));
    $('cameraFile').files = files.files;
    ready = true;
    stop();
    show(['video', 'guide', 'capture', 'switchCam'], false);
    show(['shot', 'retake', 'use'], true);
    message.textContent = 'Is the text sharp? Use this photo or retake it.';
  }, 'image/jpeg', 0.94);
});
$('cameraForm').addEventListener('submit', e => {
  if (!ready) { e.preventDefault(); return; }
  $('use').disabled = true;
  message.textContent = 'Uploading...';
});
window.addEventListener('pagehide', stop);
