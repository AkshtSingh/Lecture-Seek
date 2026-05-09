const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const loadingEl = document.getElementById("loading");
const resultsEl = document.getElementById("results");
const resultCountEl = document.getElementById("result-count");
const player = document.getElementById("main-player");
const toastEl = document.getElementById("toast");
const searchButton = document.getElementById("search-button");
const uploadForm = document.getElementById("upload-form");
const uploadButton = document.getElementById("upload-button");
const uploadStatus = document.getElementById("upload-status");
const courseIdInput = document.getElementById("course-id-input");
const lectureTitleInput = document.getElementById("lecture-title-input");
const lectureVideoInput = document.getElementById("lecture-video-input");
const lecturesListEl = document.getElementById("lectures-list");
const refreshLecturesButton = document.getElementById("refresh-lectures-button");
const uploadModal = document.getElementById("upload-modal");
const uploadModalTitle = document.getElementById("upload-modal-title");
const uploadModalSubtitle = document.getElementById("upload-modal-subtitle");
const uploadModalStage = document.getElementById("upload-modal-stage");
const uploadModalDetail = document.getElementById("upload-modal-detail");
const uploadModalClose = document.getElementById("upload-modal-close");
const uploadModalSpinner = document.getElementById("upload-modal-spinner");
const uploadModalProgressPct = document.getElementById("upload-modal-progress-pct");
const uploadModalProgressBar = document.getElementById("upload-modal-progress-bar");
const deleteModal = document.getElementById("delete-modal");
const deleteModalTitle = document.getElementById("delete-modal-title");
const deleteModalSubtitle = document.getElementById("delete-modal-subtitle");
const deleteModalStage = document.getElementById("delete-modal-stage");
const deleteModalDetail = document.getElementById("delete-modal-detail");
const deleteModalSpinner = document.getElementById("delete-modal-spinner");
const deleteModalProgressPct = document.getElementById("delete-modal-progress-pct");
const deleteModalProgressBar = document.getElementById("delete-modal-progress-bar");
const deleteModalActions = document.getElementById("delete-modal-actions");
const deleteModalCancel = document.getElementById("delete-modal-cancel");
const deleteModalConfirm = document.getElementById("delete-modal-confirm");
const deleteModalClose = document.getElementById("delete-modal-close");
let statusPollTimer = null;
let progressUiTimer = null;
let isLoadingLectures = false;
const smoothProgressState = new Map();
let uploadModalPollTimer = null;
let currentUploadLectureId = null;
let deleteModalResolver = null;
let deleteModalBusy = false;

function showLoading(isLoading) {
  loadingEl.classList.toggle("hidden", !isLoading);
  loadingEl.classList.toggle("flex", isLoading);
  searchButton.disabled = isLoading;
  searchButton.classList.toggle("opacity-60", isLoading);
}

function formatTime(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function showToast(message) {
  toastEl.textContent = message;
  toastEl.classList.remove("hidden");
  setTimeout(() => toastEl.classList.add("hidden"), 3000);
}

function setUploadStatus(message, isError = false) {
  uploadStatus.textContent = message;
  uploadStatus.classList.toggle("text-rose-300", isError);
  uploadStatus.classList.toggle("text-emerald-300", !isError);
}

function setModalOpen(isOpen) {
  uploadModal.classList.toggle("hidden", !isOpen);
  uploadModal.classList.toggle("flex", isOpen);
}

function setDeleteModalOpen(isOpen) {
  deleteModal.classList.toggle("hidden", !isOpen);
  deleteModal.classList.toggle("flex", isOpen);
}

function setUploadModalState({
  title = "Processing lecture",
  subtitle = "Working…",
  stage = "Working…",
  detail = "",
  pct = 0,
  colorClass = "bg-sky-500",
  showSpinner = true,
} = {}) {
  uploadModalTitle.textContent = title;
  uploadModalSubtitle.textContent = subtitle;
  uploadModalStage.textContent = stage;
  uploadModalDetail.textContent = detail;

  const clampedPct = Math.max(0, Math.min(100, Number(pct) || 0));
  uploadModalProgressPct.textContent = `${Math.round(clampedPct)}%`;
  uploadModalProgressBar.style.width = `${clampedPct}%`;
  uploadModalProgressBar.className = `h-2 rounded-full transition-[width] duration-700 ease-out ${colorClass}`;
  uploadModalSpinner.classList.toggle("hidden", !showSpinner);
}

function setDeleteModalState({
  title = "Delete lecture",
  subtitle = "Confirm deletion",
  stage = "Ready to delete",
  detail = "",
  pct = 0,
  colorClass = "bg-rose-500",
  showSpinner = false,
  showActions = true,
} = {}) {
  deleteModalTitle.textContent = title;
  deleteModalSubtitle.textContent = subtitle;
  deleteModalStage.textContent = stage;
  deleteModalDetail.textContent = detail;
  const clampedPct = Math.max(0, Math.min(100, Number(pct) || 0));
  deleteModalProgressPct.textContent = `${Math.round(clampedPct)}%`;
  deleteModalProgressBar.style.width = `${clampedPct}%`;
  deleteModalProgressBar.className = `h-2 rounded-full transition-[width] duration-700 ease-out ${colorClass}`;
  deleteModalSpinner.classList.toggle("hidden", !showSpinner);
  deleteModalActions.classList.toggle("hidden", !showActions);
}

function closeDeleteModalWithResult(result) {
  if (deleteModalResolver) {
    deleteModalResolver(result);
    deleteModalResolver = null;
  }
  setDeleteModalOpen(false);
}

function askDeleteConfirmation(lecture) {
  deleteModalBusy = false;
  setDeleteModalOpen(true);
  setDeleteModalState({
    title: "Delete lecture",
    subtitle: `Lecture: ${lecture.lecture_title}`,
    stage: "Confirm deletion",
    detail: `Lecture No: ${lecture.lecture_no ?? "-"} • This will delete transcript segments and history for this lecture.`,
    pct: 0,
    colorClass: "bg-rose-500",
    showSpinner: false,
    showActions: true,
  });

  return new Promise((resolve) => {
    deleteModalResolver = resolve;
  });
}

function stopUploadModalPolling() {
  if (uploadModalPollTimer) {
    clearInterval(uploadModalPollTimer);
    uploadModalPollTimer = null;
  }
  currentUploadLectureId = null;
}

async function pollUploadModalTranscription(lectureId) {
  stopUploadModalPolling();
  currentUploadLectureId = lectureId;

  const tick = async () => {
    try {
      const response = await fetch(`/api/transcription-status/${lectureId}`);
      if (!response.ok) return;
      const payload = await response.json();
      const status = String(payload.status || "unknown").toLowerCase();
      const serverPct = Number(payload.progress_pct ?? 0);

      const meta = getProgressMeta(status, serverPct);
      const title = "Transcribing lecture";
      const subtitle = "Transcription status";
      const detail =
        status === "processing" || status === "queued"
          ? "Transcription is running in the background. You can keep using the app."
          : status === "done"
            ? `Transcription complete. Segments: ${payload.segment_count ?? 0}`
            : status === "failed"
              ? `Transcription failed: ${payload.error || "Unknown error"}`
              : "Checking status…";

      setUploadModalState({
        title,
        subtitle,
        stage: `Status: ${status}`,
        detail,
        pct: meta.pct,
        colorClass: status === "done" ? "bg-emerald-500" : status === "failed" ? "bg-rose-500" : meta.barColorClass,
        showSpinner: meta.isActive,
      });

      if (status === "done" || status === "failed") {
        stopUploadModalPolling();
        await loadLectures();
        setTimeout(() => setModalOpen(false), 1200);
      }
    } catch {
      // ignore (modal stays visible; next tick may succeed)
    }
  };

  await tick();
  uploadModalPollTimer = setInterval(tick, 1500);
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function getProgressMeta(status, progressPct) {
  const normalized = String(status || "").toLowerCase();
  const pct =
    Number.isFinite(Number(progressPct)) && progressPct !== null && progressPct !== undefined
      ? Math.max(0, Math.min(100, Number(progressPct)))
      : normalized === "done"
        ? 100
        : normalized === "failed"
          ? 100
          : normalized === "processing"
            ? 60
            : normalized === "queued"
              ? 5
              : 0;

  const barColorClass =
    normalized === "done"
      ? "bg-emerald-500"
      : normalized === "failed"
        ? "bg-rose-500"
        : normalized === "processing" || normalized === "queued"
          ? "bg-amber-400"
          : "bg-slate-600";

  const isActive = ["queued", "processing"].includes(normalized);
  return { pct, barColorClass, isActive };
}

function getSmoothProgressPct(lectureId, status, serverProgressPct) {
  const normalized = String(status || "").toLowerCase();
  const serverPct = Number.isFinite(Number(serverProgressPct)) ? Number(serverProgressPct) : 0;

  if (!["queued", "processing"].includes(normalized)) {
    smoothProgressState.delete(lectureId);
    return Math.max(0, Math.min(100, serverPct));
  }

  const target = 95; // never reach 100% until backend says done/failed
  const now = Date.now();
  const existing = smoothProgressState.get(lectureId);
  const startFrom = Math.max(serverPct || 0, normalized === "queued" ? 2 : 8);

  if (!existing) {
    const initial = Math.min(target, startFrom);
    smoothProgressState.set(lectureId, { pct: initial, lastTs: now });
    return initial;
  }

  const dtSeconds = Math.max(0, (now - existing.lastTs) / 1000);
  // Exponential easing toward target: fast early, slow near the end.
  // Smaller tau -> faster.
  const tau = normalized === "queued" ? 1.8 : 6.5;
  const next = target - (target - existing.pct) * Math.exp(-dtSeconds / tau);
  const clamped = Math.min(target, Math.max(existing.pct, next, startFrom, serverPct));
  smoothProgressState.set(lectureId, { pct: clamped, lastTs: now });
  return clamped;
}

function updateActiveProgressBarsInDom() {
  if (!smoothProgressState.size) return;

  const now = Date.now();
  for (const [lectureId, state] of smoothProgressState.entries()) {
    // Advance progress a bit on each tick without server polling.
    const dtSeconds = Math.max(0, (now - state.lastTs) / 1000);
    const tau = 6.5;
    const target = 95;
    const next = target - (target - state.pct) * Math.exp(-dtSeconds / tau);
    const pct = Math.min(target, Math.max(state.pct, next));
    smoothProgressState.set(lectureId, { pct, lastTs: now });

    const bar = document.getElementById(`progress-bar-${lectureId}`);
    const label = document.getElementById(`progress-pct-${lectureId}`);
    if (bar) bar.style.width = `${pct}%`;
    if (label) label.textContent = `${Math.round(pct)}%`;
  }
}

async function logView(lectureId, completionPct = 0) {
  // Demo student id. In production this should come from an authenticated user session/JWT.
  const payload = { student_id: 1, lecture_id: lectureId, completion_pct: completionPct };
  try {
    await fetch("/api/log-view", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (error) {
    // Logging failure is non-blocking for search/playback UX.
    console.error("Failed to log view history", error);
  }
}

function createResultCard(item) {
  const card = document.createElement("button");
  card.type = "button";
  card.className =
    "w-full rounded-xl border border-slate-800 bg-slate-950 p-3 text-left transition hover:border-sky-500 hover:bg-slate-800/60";

  card.innerHTML = `
    <p class="text-sm font-semibold text-sky-300">${escapeHtml(item.lecture_title)}</p>
    <p class="mt-1 text-xs text-slate-400">Jump to ${formatTime(item.start_time)}</p>
    <p class="mt-2 line-clamp-3 text-sm text-slate-200">${escapeHtml(item.text_content)}</p>
  `;

  card.addEventListener("click", async () => {
    // If the selected result belongs to a different lecture video, swap source first.
    if (player.getAttribute("src") !== item.media_url) {
      player.setAttribute("src", item.media_url);
      player.load();
      await new Promise((resolve) => {
        player.addEventListener("loadedmetadata", resolve, { once: true });
      });
    }

    player.currentTime = Number(item.start_time) || 0;
    try {
      await player.play();
    } catch (error) {
      // Browser autoplay policies may block play(); user can press play manually.
      console.warn("Playback was blocked by browser policy.", error);
    }
    logView(item.lecture_id, 10);
  });

  return card;
}

function renderResults(results) {
  resultsEl.innerHTML = "";
  resultCountEl.textContent = String(results.length);

  if (!results.length) {
    resultsEl.innerHTML =
      '<p class="rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-400">No matching transcript segments found.</p>';
    return;
  }

  const fragment = document.createDocumentFragment();
  results.forEach((item) => fragment.appendChild(createResultCard(item)));
  resultsEl.appendChild(fragment);
}

function createLectureListItem(lecture) {
  const container = document.createElement("div");
  container.className = "w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2";

  const loadButton = document.createElement("button");
  loadButton.type = "button";
  loadButton.className =
    "w-full text-left transition hover:bg-slate-800/60 rounded-md px-1 py-1";
  const status = lecture.transcription_status || "unknown";
  const progress = getProgressMeta(status, lecture.transcription_progress_pct);
  const statusColorClass =
    status === "done"
      ? "text-emerald-300"
      : status === "failed"
        ? "text-rose-300"
        : status === "processing" || status === "queued"
          ? "text-amber-300"
          : "text-slate-400";
  const progressSection = progress.isActive
    ? `
    <div class="mt-2">
      <div class="flex items-center justify-between">
        <p class="text-[11px] text-slate-400">Transcription progress</p>
        <p id="progress-pct-${lecture.lecture_id}" class="text-[11px] text-slate-300">${Math.round(progress.pct)}%</p>
      </div>
      <div class="mt-1 h-2 w-full rounded-full bg-slate-800">
        <div
          id="progress-bar-${lecture.lecture_id}"
          class="h-2 rounded-full ${progress.barColorClass} ${progress.isActive ? "animate-pulse" : ""} transition-[width] duration-700 ease-out"
          style="width: ${progress.pct}%;"
        ></div>
      </div>
    </div>
  `
    : "";

  loadButton.innerHTML = `
    <p class="text-sm font-semibold text-emerald-300">${escapeHtml(lecture.lecture_title)}</p>
    <p class="text-xs text-slate-400">Lecture No: ${lecture.lecture_no ?? "-"} | Course ID: ${lecture.course_id}</p>
    <p class="text-xs ${statusColorClass}">Transcription: ${escapeHtml(status)}</p>
    ${progressSection}
  `;
  loadButton.addEventListener("click", () => {
    player.setAttribute("src", lecture.media_url);
    player.load();
    showToast(`Loaded lecture: ${lecture.lecture_title}`);
  });

  const actions = document.createElement("div");
  actions.className = "mt-2 flex items-center justify-end gap-2";

  const deleteButton = document.createElement("button");
  deleteButton.type = "button";
  deleteButton.className =
    "rounded-md border border-rose-900/60 bg-rose-950/30 px-3 py-1 text-xs font-semibold text-rose-200 transition hover:bg-rose-900/30 disabled:opacity-60";
  deleteButton.textContent = "Delete";

  deleteButton.addEventListener("click", async (event) => {
    event.stopPropagation();
    const confirmed = await askDeleteConfirmation(lecture);
    if (!confirmed) return;

    deleteButton.disabled = true;
    try {
      deleteModalBusy = true;
      setDeleteModalState({
        title: "Deleting lecture",
        subtitle: `Lecture: ${lecture.lecture_title}`,
        stage: "Deleting…",
        detail: "Removing lecture and related records from the database.",
        pct: 35,
        colorClass: "bg-rose-500",
        showSpinner: true,
        showActions: false,
      });
      const response = await fetch(`/api/lectures/${lecture.lecture_id}`, { method: "DELETE" });
      if (!response.ok) {
        const errorPayload = await response.json().catch(() => ({ detail: "Delete failed." }));
        throw new Error(errorPayload.detail || `Delete failed (HTTP ${response.status})`);
      }

      // If the deleted lecture is currently loaded, clear the player.
      if (player.getAttribute("src") === lecture.media_url) {
        player.removeAttribute("src");
        player.load();
      }

      setDeleteModalState({
        title: "Lecture deleted",
        subtitle: `Lecture: ${lecture.lecture_title}`,
        stage: "Completed",
        detail: "Lecture and related data were deleted successfully.",
        pct: 100,
        colorClass: "bg-emerald-500",
        showSpinner: false,
        showActions: false,
      });
      showToast("Lecture deleted.");
      await loadLectures();
      setTimeout(() => setDeleteModalOpen(false), 1000);
    } catch (error) {
      console.error(error);
      showToast(error.message || "Delete failed. Check server logs.");
      setDeleteModalState({
        title: "Delete failed",
        subtitle: `Lecture: ${lecture.lecture_title}`,
        stage: "Error",
        detail: error.message || "Delete failed. Check backend logs.",
        pct: 100,
        colorClass: "bg-rose-500",
        showSpinner: false,
        showActions: true,
      });
    } finally {
      deleteModalBusy = false;
      deleteButton.disabled = false;
    }
  });

  actions.appendChild(deleteButton);
  container.appendChild(loadButton);
  container.appendChild(actions);
  return container;
}

function renderLectures(lectures) {
  lecturesListEl.innerHTML = "";
  if (!lectures.length) {
    lecturesListEl.innerHTML =
      '<p class="rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-400">No uploaded lectures found.</p>';
    return;
  }
  const fragment = document.createDocumentFragment();
  lectures.forEach((lecture) => fragment.appendChild(createLectureListItem(lecture)));
  lecturesListEl.appendChild(fragment);
}

async function loadLectures() {
  if (isLoadingLectures) return;
  isLoadingLectures = true;
  try {
    const response = await fetch("/api/lectures?limit=100");
    if (!response.ok) throw new Error(`Failed to load lectures (HTTP ${response.status})`);
    const payload = await response.json();
    const lectures = payload.lectures || [];
    const lecturesWithStatus = await Promise.all(
      lectures.map(async (lecture) => {
        try {
          const statusResponse = await fetch(`/api/transcription-status/${lecture.lecture_id}`);
          if (!statusResponse.ok) {
            return { ...lecture, transcription_status: "unknown", transcription_progress_pct: 0 };
          }
          const statusPayload = await statusResponse.json();
          const status = statusPayload.status || "unknown";
          const smoothPct = getSmoothProgressPct(
            lecture.lecture_id,
            status,
            statusPayload.progress_pct ?? 0
          );
          return {
            ...lecture,
            transcription_status: status,
            transcription_progress_pct: smoothPct,
          };
        } catch {
          return { ...lecture, transcription_status: "unknown", transcription_progress_pct: 0 };
        }
      })
    );
    renderLectures(lecturesWithStatus);
    const hasActiveTranscription = lecturesWithStatus.some((lecture) =>
      ["queued", "processing"].includes(lecture.transcription_status)
    );

    if (hasActiveTranscription) {
      if (!statusPollTimer) {
        statusPollTimer = setInterval(() => {
          void loadLectures();
        }, 5000);
      }
      if (!progressUiTimer) {
        progressUiTimer = setInterval(() => {
          updateActiveProgressBarsInDom();
        }, 250);
      }
    } else if (statusPollTimer) {
      clearInterval(statusPollTimer);
      statusPollTimer = null;
      if (progressUiTimer) {
        clearInterval(progressUiTimer);
        progressUiTimer = null;
      }
    }
  } catch (error) {
    console.error(error);
    lecturesListEl.innerHTML =
      '<p class="rounded-lg border border-rose-900 bg-rose-950/20 p-3 text-sm text-rose-300">Could not load lectures.</p>';
  } finally {
    isLoadingLectures = false;
  }
}

searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = searchInput.value.trim();
  if (!query) return;

  showLoading(true);
  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
    if (!response.ok) {
      throw new Error(`Search failed with HTTP ${response.status}`);
    }

    const payload = await response.json();
    renderResults(payload.results || []);
  } catch (error) {
    console.error(error);
    showToast("Search failed. Please check server logs and try again.");
  } finally {
    showLoading(false);
  }
});

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const courseId = Number(courseIdInput.value);
  const lectureTitle = lectureTitleInput.value.trim();
  const selectedFile = lectureVideoInput.files?.[0];

  if (!courseId || !lectureTitle || !selectedFile) {
    setUploadStatus("Please provide course ID, lecture title, and an MP4 file.", true);
    return;
  }

  if (!selectedFile.name.toLowerCase().endsWith(".mp4")) {
    setUploadStatus("Only .mp4 videos are supported.", true);
    return;
  }

  uploadButton.disabled = true;
  uploadButton.classList.add("opacity-60");
  setUploadStatus("Uploading lecture video...");
  setModalOpen(true);
  setUploadModalState({
    title: "Uploading lecture",
    subtitle: lectureTitle ? `Lecture: ${lectureTitle}` : "Uploading…",
    stage: "Uploading…",
    detail: "Uploading your video to the server.",
    pct: 8,
    colorClass: "bg-sky-500",
    showSpinner: true,
  });

  try {
    const formData = new FormData();
    formData.append("course_id", String(courseId));
    formData.append("lecture_title", lectureTitle);
    formData.append("video", selectedFile);

    const response = await fetch("/api/upload-lecture", {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      const errorPayload = await response.json().catch(() => ({ detail: "Upload failed." }));
      throw new Error(errorPayload.detail || "Upload failed.");
    }

    const payload = await response.json();
    setUploadStatus(
      "Lecture uploaded. Automatic transcription started; search will work after processing completes."
    );
    setUploadModalState({
      title: "Upload complete",
      subtitle: lectureTitle ? `Lecture: ${lectureTitle}` : "Upload complete",
      stage: "Queued for transcription…",
      detail: "Now transcribing audio into searchable text.",
      pct: 18,
      colorClass: "bg-amber-400",
      showSpinner: true,
    });

    // Immediate usability: set uploaded video into the main player.
    if (payload.media_url) {
      player.setAttribute("src", payload.media_url);
      player.load();
    }
    await loadLectures();
    if (payload.lecture_id) {
      await pollUploadModalTranscription(payload.lecture_id);
    } else {
      setTimeout(() => setModalOpen(false), 1200);
    }
    showToast("Lecture upload complete. Transcription is running in background.");

    uploadForm.reset();
  } catch (error) {
    console.error(error);
    setUploadStatus(error.message || "Upload failed. Check backend logs.", true);
    showToast("Lecture upload failed.");
    setUploadModalState({
      title: "Upload failed",
      subtitle: lectureTitle ? `Lecture: ${lectureTitle}` : "Upload failed",
      stage: "Error",
      detail: error.message || "Upload failed. Check backend logs.",
      pct: 100,
      colorClass: "bg-rose-500",
      showSpinner: false,
    });
  } finally {
    uploadButton.disabled = false;
    uploadButton.classList.remove("opacity-60");
  }
});

refreshLecturesButton.addEventListener("click", async () => {
  await loadLectures();
});

uploadModalClose.addEventListener("click", () => {
  stopUploadModalPolling();
  setModalOpen(false);
});

deleteModalCancel.addEventListener("click", () => {
  if (deleteModalBusy) return;
  closeDeleteModalWithResult(false);
});

deleteModalConfirm.addEventListener("click", () => {
  if (deleteModalBusy) return;
  closeDeleteModalWithResult(true);
});

deleteModalClose.addEventListener("click", () => {
  if (deleteModalBusy) return;
  closeDeleteModalWithResult(false);
});

void loadLectures();
