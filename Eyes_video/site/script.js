const video = document.getElementById("asciiVideo");
const playBtn = document.getElementById("playBtn");
const centerPlay = document.getElementById("centerPlay");
const muteBtn = document.getElementById("muteBtn");
const fsBtn = document.getElementById("fsBtn");
const progressWrap = document.getElementById("progressWrap");
const progressFill = document.getElementById("progressFill");
const timeLabel = document.getElementById("timeLabel");

function fmtTime(sec) {
  if (!Number.isFinite(sec)) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function syncPlayState() {
  const paused = video.paused;
  playBtn.textContent = paused ? "Play" : "Pause";
  centerPlay.classList.toggle("hidden", !paused);
}

function togglePlay() {
  if (video.paused) {
    video.play().catch(() => {});
  } else {
    video.pause();
  }
}

playBtn.addEventListener("click", togglePlay);
centerPlay.addEventListener("click", togglePlay);
video.addEventListener("click", togglePlay);
video.addEventListener("play", syncPlayState);
video.addEventListener("pause", syncPlayState);

function syncMuteState() {
  muteBtn.textContent = video.muted ? "Sound: Off" : "Sound: On";
}

muteBtn.addEventListener("click", () => {
  video.muted = !video.muted;
  syncMuteState();
});

syncPlayState();
syncMuteState();

fsBtn.addEventListener("click", () => {
  if (document.fullscreenElement) {
    document.exitFullscreen();
  } else {
    video.requestFullscreen?.();
  }
});

video.addEventListener("loadedmetadata", () => {
  timeLabel.textContent = `${fmtTime(0)} / ${fmtTime(video.duration)}`;
});

video.addEventListener("timeupdate", () => {
  const pct = video.duration ? (video.currentTime / video.duration) * 100 : 0;
  progressFill.style.width = `${pct}%`;
  timeLabel.textContent = `${fmtTime(video.currentTime)} / ${fmtTime(video.duration)}`;
});

progressWrap.addEventListener("click", (e) => {
  if (!video.duration) return;
  const rect = progressWrap.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  video.currentTime = ratio * video.duration;
});
