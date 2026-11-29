(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const { el, poster, openDetail } = window.MauveUI;
  let stream = null, portrait = null, cameraSerial = 0, controllers = {}, serials = {}, previews = {};

  function stopCamera() {
    cameraSerial++;
    stream?.getTracks().forEach(track => track.stop()); stream = null;
    $("camera-video").srcObject = null; $("camera-video").hidden = true;
    $("camera-capture").hidden = true; $("camera-stop").hidden = true; $("camera-start").disabled = false;
  }
  function error(mode, message) { $(mode + "-error").hidden = !message; $(mode + "-error").textContent = message; }
  function preview(id, file) {
    if (previews[id]) URL.revokeObjectURL(previews[id]);
    previews[id] = file ? URL.createObjectURL(file) : null;
    $(id).hidden = !file;
    if (file) $(id).src = previews[id]; else $(id).removeAttribute("src");
  }
  function validFile(file) {
    if (!file) throw new Error("Choisis une image, ou prends une photo.");
    if (file.size > 8 * 1024 * 1024) throw new Error("Choisis une image de moins de 8 Mo.");
    return file;
  }
  function cancel(mode) {
    serials[mode] = (serials[mode] || 0) + 1; controllers[mode]?.abort();
    const button = $(mode === "image" ? "image-submit" : mode === "emotion" ? "emotion-submit" : "mood-submit");
    button.disabled = false; button.setAttribute("aria-busy", "false");
  }
  async function send(mode, url, body, json = false) {
    cancel(mode); const serial = serials[mode], display = mode === "emotion" ? "mood" : mode;
    const button = $(mode + "-submit"), controller = new AbortController(); controllers[mode] = controller;
    error(display, ""); button.disabled = true; button.setAttribute("aria-busy", "true");
    $(display + "-status").textContent = mode === "mood" ? "On prépare tes films…" : "Analyse en cours… Le premier chargement du modèle peut prendre quelques minutes.";
    try {
      const response = await fetch(url, { method: "POST", body: json ? JSON.stringify(body) : body,
        headers: json ? { "Content-Type": "application/json" } : {}, signal: controller.signal });
      const result = await response.json();
      if (serial !== serials[mode]) return null;
      if (!response.ok) throw new Error(result.error || "L’analyse est indisponible.");
      return result;
    } catch (e) {
      if (e.name !== "AbortError" && serial === serials[mode]) {
        error(display, e.message === "Failed to fetch" ? "Le serveur ne répond plus. Relance-le puis réessaie." : e.message);
        $(display + "-status").textContent = "";
      }
      return null;
    } finally { if (serial === serials[mode]) { button.disabled = false; button.setAttribute("aria-busy", "false"); } }
  }
  function card(item) {
    const button = el("button", "result-card taste-result"); button.type = "button";
    button.setAttribute("aria-label", `Voir ${item.titre}`);
    const visual = el("span", "poster"); visual.append(poster(item.poster_url, item.titre));
    button.append(visual, el("span", "result-title", item.titre), el("span", "result-meta", [item.annee, item.type === "serie" ? "Série" : "Film"].filter(Boolean).join(" · ")));
    if (item.mood_genres) button.append(el("span", "taste-reason", item.mood_genres.join(" · ")));
    button.addEventListener("click", () => openDetail(item.id)); return button;
  }
  $("scene-file").addEventListener("change", () => {
    cancel("image"); error("image", ""); $("image-status").textContent = ""; $("image-results").replaceChildren();
    preview("scene-preview", $("scene-file").files[0]);
  });
  $("image-form").addEventListener("submit", async event => {
    event.preventDefault();
    try {
      const data = new FormData(); data.append("image", validFile($("scene-file").files[0]));
      $("image-results").replaceChildren();
      const result = await send("image", "/api/identify", data); if (!result) return;
      $("image-status").textContent = result.notice;
      result.matches.forEach(match => {
        const section = el("section", "vision-match");
        section.append(el("h2", "", match.movie), el("p", "", `Similarité visuelle : ${match.score.toFixed(3)}. ${match.notice || ""}`));
        const cards = el("div", "taste-result-cards"); match.items.forEach(item => cards.append(card(item))); section.append(cards); $("image-results").append(section);
      });
    } catch (e) { error("image", e.message); }
  });
  $("face-file").addEventListener("change", () => {
    cancel("emotion"); stopCamera(); portrait = $("face-file").files[0] || null;
    preview("face-preview", portrait); error("mood", ""); $("mood-status").textContent = "";
  });
  $("camera-start").addEventListener("click", async () => {
    stopCamera(); const serial = cameraSerial; error("mood", ""); $("camera-start").disabled = true;
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Caméra indisponible ici. Utilise localhost ou HTTPS, ou importe un portrait.");
      const camera = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
      if (serial !== cameraSerial || window.MauveModes.current !== "mood") { camera.getTracks().forEach(track => track.stop()); return; }
      stream = camera; $("camera-video").srcObject = stream; $("camera-video").hidden = false;
      $("camera-capture").hidden = false; $("camera-stop").hidden = false;
    } catch (e) { if (serial === cameraSerial) { stopCamera(); error("mood", e.name === "NotAllowedError" ? "Accès caméra refusé. Tu peux importer un portrait ou choisir ton humeur." : e.message); } }
  });
  $("camera-stop").addEventListener("click", stopCamera);
  $("camera-capture").addEventListener("click", () => {
    const video = $("camera-video"), serial = cameraSerial;
    if (!video.videoWidth) { error("mood", "Attends que la caméra soit prête."); return; }
    const canvas = document.createElement("canvas"), scale = Math.min(1, 1280 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(blob => {
      if (serial !== cameraSerial || window.MauveModes.current !== "mood") return;
      if (!blob) { error("mood", "La photo n’a pas pu être prise. Réessaie."); return; }
      cancel("emotion"); portrait = blob; $("face-file").value = ""; preview("face-preview", portrait); stopCamera();
    }, "image/jpeg", .9);
  });
  $("emotion-form").addEventListener("submit", async event => {
    event.preventDefault(); cancel("mood"); $("mood-results").replaceChildren();
    try {
      const data = new FormData(); data.append("image", validFile(portrait), "portrait.jpg");
      const result = await send("emotion", "/api/emotion", data); if (!result) return;
      $("mood-choice").value = result.emotion;
      $("mood-status").textContent = "Expression estimée : " + $("mood-choice").selectedOptions[0].textContent + ". Confirme ton humeur ou change-la, puis demande tes films.";
    } catch (e) { error("mood", e.message); }
  });
  $("mood-choice").addEventListener("change", () => {
    cancel("emotion"); cancel("mood"); $("mood-results").replaceChildren(); $("mood-status").textContent = ""; error("mood", "");
  });
  $("mood-form").addEventListener("submit", async event => {
    event.preventDefault(); cancel("emotion"); $("mood-results").replaceChildren();
    const result = await send("mood", "/api/mood", { emotion: $("mood-choice").value }, true); if (!result) return;
    result.items.forEach(item => $("mood-results").append(card(item)));
    $("mood-status").textContent = `${result.items.length} films proposés. ${result.notice}`;
  });
  function reset() {
    stopCamera(); ["image", "emotion", "mood"].forEach(cancel); portrait = null;
    ["image-form", "emotion-form", "mood-form"].forEach(id => $(id).reset());
    ["scene-preview", "face-preview"].forEach(id => preview(id, null));
    ["image", "mood"].forEach(mode => { error(mode, ""); $(mode + "-status").textContent = ""; $(mode + "-results").replaceChildren(); });
  }
  window.addEventListener("mauve:mode-change", () => {
    stopCamera(); ["image", "emotion", "mood"].forEach(cancel);
    ["image", "mood"].forEach(mode => {
      if ($(mode + "-status").textContent.startsWith("Analyse en cours") || $(mode + "-status").textContent === "On prépare tes films…") $(mode + "-status").textContent = "";
    });
  });
  window.addEventListener("mauve:vision-reset", reset);
  window.addEventListener("pagehide", reset);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stopCamera(); });
})();
