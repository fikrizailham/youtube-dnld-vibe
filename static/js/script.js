const urlForm = document.getElementById("url-form");
const urlInput = document.getElementById("url-input");
const fetchBtn = document.getElementById("fetch-btn");
const errorBox = document.getElementById("error-box");

const videoCard = document.getElementById("video-card");
const thumb = document.getElementById("thumb");
const videoTitle = document.getElementById("video-title");
const videoMeta = document.getElementById("video-meta");
const formatSelect = document.getElementById("format-select");
const downloadVideoBtn = document.getElementById("download-video-btn");
const downloadAudioBtn = document.getElementById("download-audio-btn");

const progressCard = document.getElementById("progress-card");
const progressLabel = document.getElementById("progress-label");
const progressFill = document.getElementById("progress-fill");
const downloadLink = document.getElementById("download-link");

let currentUrl = null;
let audioBest = null;
let pollTimer = null;

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function clearError() {
  errorBox.classList.add("hidden");
  errorBox.textContent = "";
}

function formatBytes(bytes) {
  if (!bytes) return "";
  const mb = bytes / (1024 * 1024);
  return mb >= 1024 ? `${(mb / 1024).toFixed(2)} GB` : `${mb.toFixed(1)} MB`;
}

function formatDuration(seconds) {
  if (!seconds) return "";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const parts = [];
  if (h) parts.push(String(h));
  parts.push(h ? String(m).padStart(2, "0") : String(m));
  parts.push(String(s).padStart(2, "0"));
  return parts.join(":");
}

urlForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearError();
  videoCard.classList.add("hidden");
  progressCard.classList.add("hidden");

  const url = urlInput.value.trim();
  if (!url) return;

  fetchBtn.disabled = true;
  fetchBtn.textContent = "Loading...";

  try {
    const res = await fetch("/api/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (!res.ok) {
      showError(data.error || "Something went wrong.");
      return;
    }
    renderVideo(url, data);
  } catch (err) {
    showError("Network error: " + err.message);
  } finally {
    fetchBtn.disabled = false;
    fetchBtn.textContent = "Fetch";
  }
});

function renderVideo(url, data) {
  currentUrl = url;
  audioBest = data.audio_best;

  thumb.src = data.thumbnail || "";
  videoTitle.textContent = data.title || "Untitled";
  const metaParts = [];
  if (data.uploader) metaParts.push(data.uploader);
  if (data.duration) metaParts.push(formatDuration(data.duration));
  videoMeta.textContent = metaParts.join(" • ");

  formatSelect.innerHTML = "";
  (data.formats || []).forEach((f, i) => {
    const opt = document.createElement("option");
    opt.value = f.format_id;
    const size = f.filesize ? ` (~${formatBytes(f.filesize)})` : "";
    const fps = f.fps ? `${f.fps}fps` : "";
    const label = [`${f.height}p`, fps, f.vcodec, size].filter(Boolean).join(" ");
    opt.textContent = label;
    if (i === 0) opt.selected = true;
    formatSelect.appendChild(opt);
  });

  downloadAudioBtn.disabled = !audioBest;

  videoCard.classList.remove("hidden");
}

downloadVideoBtn.addEventListener("click", () => {
  const formatId = formatSelect.value;
  startDownload(formatId, "video");
});

downloadAudioBtn.addEventListener("click", () => {
  startDownload(audioBest ? audioBest.format_id : "", "audio");
});

async function startDownload(formatId, mode) {
  clearError();
  downloadLink.classList.add("hidden");
  progressCard.classList.remove("hidden");
  progressLabel.textContent = "Starting...";
  progressFill.style.width = "0%";

  try {
    const res = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: currentUrl, format_id: formatId, mode }),
    });
    const data = await res.json();
    if (!res.ok) {
      showError(data.error || "Could not start download.");
      progressCard.classList.add("hidden");
      return;
    }
    pollProgress(data.job_id);
  } catch (err) {
    showError("Network error: " + err.message);
    progressCard.classList.add("hidden");
  }
}

function pollProgress(jobId) {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      const res = await fetch(`/api/progress/${jobId}`);
      const job = await res.json();
      if (!res.ok) {
        clearInterval(pollTimer);
        showError(job.error || "Lost track of the download job.");
        return;
      }

      if (job.status === "downloading") {
        progressLabel.textContent = `Downloading... ${job.percent}%`;
        progressFill.style.width = `${job.percent}%`;
      } else if (job.status === "merging") {
        progressLabel.textContent = "Merging streams (lossless remux)...";
        progressFill.style.width = "100%";
      } else if (job.status === "done") {
        clearInterval(pollTimer);
        progressLabel.textContent = "Done!";
        progressFill.style.width = "100%";
        downloadLink.href = `/api/file/${jobId}`;
        downloadLink.textContent = `Save "${job.display_name}"`;
        downloadLink.classList.remove("hidden");
      } else if (job.status === "error") {
        clearInterval(pollTimer);
        showError(job.error || "Download failed.");
        progressCard.classList.add("hidden");
      } else {
        progressLabel.textContent = "Starting...";
      }
    } catch (err) {
      clearInterval(pollTimer);
      showError("Network error while checking progress: " + err.message);
    }
  }, 1000);
}
