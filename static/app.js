// --- NAVIGATION ENTRE ONGLETS ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.tab;
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.getElementById(`tab-${target}`).classList.add("active");
    btn.classList.add("active");
  });
});

// --- ONGLET 1 : IDENTIFICATION PAR IMAGE ---
const imgInput = document.getElementById("imgInput");
const imgPreview = document.getElementById("imgPreview");
const btnIdentify = document.getElementById("btnIdentify");
const imgResults = document.getElementById("imgResults");

imgInput.addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (!file) return;
  imgPreview.src = URL.createObjectURL(file);
  imgPreview.style.display = "block";
});

btnIdentify.addEventListener("click", async () => {
  const file = imgInput.files[0];
  if (!file) {
    alert("Sélectionne d'abord une image.");
    return;
  }

  btnIdentify.disabled = true;
  imgResults.innerHTML = "<p class='muted'>Analyse CLIP + FAISS en cours...</p>";

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/identify-image", { method: "POST", body: formData });
    const data = await res.json();

    imgResults.innerHTML = data.results
      .map(
        (r) => `
        <div class="score-row">
          <span><strong>${r.movie}</strong></span>
          <span class="score-val">${(r.score * 100).toFixed(1)} %</span>
        </div>`
      )
      .join("");
  } catch (err) {
    imgResults.innerHTML = "<p class='muted'>Erreur lors de l'analyse de l'image.</p>";
  } finally {
    btnIdentify.disabled = false;
  }
});

// --- ONGLET 2 : DÉTECTION MULTI-FRAMES WEBCAM ---
let scanInterval = null;
let streamRef = null;

const btnStartScan = document.getElementById("btnStartScan");
const video = document.getElementById("webcam");
const canvas = document.getElementById("canvas");
const camStatus = document.getElementById("camStatus");
const progressFill = document.getElementById("progressFill");

btnStartScan.addEventListener("click", async () => {
  if (!streamRef) {
    try {
      streamRef = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480 },
      });
      video.srcObject = streamRef;
    } catch (err) {
      camStatus.textContent = "Erreur : accès webcam refusé.";
      return;
    }
  }

  btnStartScan.disabled = true;
  progressFill.style.width = "0%";
  camStatus.textContent = "Initialisation...";

  let isFirst = true;
  let inFlight = false;

  scanInterval = setInterval(async () => {
    if (inFlight || video.readyState < 2) return;
    inFlight = true;

    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const base64 = canvas.toDataURL("image/jpeg", 0.8);

    try {
      const res = await fetch("/api/analyze-frame", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image_base64: base64, reset: isFirst }),
      });
      isFirst = false;
      const data = await res.json();

      if (data.status === "no_face") {
        camStatus.textContent = `Aucun visage détecté (${data.captures_valides}/${data.cible})`;
      } else if (data.status === "collecting") {
        const pct = (data.captures_valides / data.cible) * 100;
        progressFill.style.width = `${pct}%`;
        camStatus.textContent = `Analyse : ${data.emo_instantanee} (${data.captures_valides}/${data.cible})`;
      } else if (data.status === "done") {
        clearInterval(scanInterval);
        progressFill.style.width = "100%";
        camStatus.textContent = `Terminé ! Émotion : ${data.emotion.toUpperCase()}`;
        btnStartScan.disabled = false;
        renderFilms(data.emotion, data.films);
      }
    } catch (err) {
      clearInterval(scanInterval);
      camStatus.textContent = "Erreur réseau pendant l'analyse.";
      btnStartScan.disabled = false;
    } finally {
      inFlight = false;
    }
  }, 250);
});

// --- SÉLECTION MANUELLE D'HUMEUR ---
document.querySelectorAll("[data-mood]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const emotion = btn.dataset.mood;
    document.getElementById("moodSummary").innerHTML = "<p class='muted'>Recherche dans SQLite...</p>";
    const res = await fetch(`/api/recommend-by-mood/${emotion}`);
    const data = await res.json();
    renderFilms(data.emotion, data.films);
  });
});

// --- AFFICHAGE DES FILMS ---
function renderFilms(emotion, films) {
  document.getElementById("moodSummary").innerHTML = `
    <div class="summary-banner">
      Humeur retenue : <strong>${emotion.toUpperCase()}</strong> (${films.length} films VF)
    </div>
  `;

  document.getElementById("filmGrid").innerHTML = films
    .map(
      (f) => `
      <div class="film-card">
        <div class="film-title">${f.Titre} (${f.Annee || "N/A"})</div>
        <div class="film-meta">⭐ ${f.Note}/10 • ${f.Genres_Humeur}</div>
        <div class="film-synopsis">${f.Synopsis || "Synopsis non disponible."}</div>
      </div>`
    )
    .join("");
}