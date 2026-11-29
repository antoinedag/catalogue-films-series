(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const { el, poster, openDetail } = window.MauveUI;
  let stream = null, portrait = null, cameraSerial = 0, controllers = {}, serials = {}, previews = {};
  let scanSerial = 0, scanController = null, scanning = false;
  const FRAME_TARGET = 15;
  const frameTicks = Array.from({ length: FRAME_TARGET }, (_, index) => {
    const tick = el("span", "frame-tick", String(index + 1).padStart(2, "0"));
    tick.setAttribute("aria-hidden", "true"); $("frame-track").append(tick); return tick;
  });

  function frameProgress(count, state, message) {
    $("frame-progress").hidden = false; $("frame-progress").dataset.state = state;
    $("frame-count").replaceChildren(document.createTextNode(String(count) + " "), el("span", "", "/ 15"));
    $("frame-track").setAttribute("aria-valuenow", String(count));
    $("frame-track").setAttribute("aria-valuetext", `${count} captures valides sur ${FRAME_TARGET}`);
    $("frame-heading").textContent = state === "done" ? "Les 15 captures sont réunies" : "Lecture de ton expression";
    $("frame-status").textContent = message;
    frameTicks.forEach((tick, index) => {
      tick.classList.toggle("is-complete", index < count);
      tick.classList.toggle("is-active", index === count && state !== "done" && state !== "stopped");
    });
    $("camera-stage").classList.toggle("is-waiting", state === "waiting");
    $("camera-badge").textContent = state === "waiting" ? "À la recherche d’un visage" : `Capture ${Math.min(count + 1, FRAME_TARGET)} / ${FRAME_TARGET}`;
  }
  function hideFrameProgress() {
    $("frame-progress").hidden = true;
    $("camera-stage").classList.remove("is-waiting");
  }
  function cancelScan() {
    scanSerial++; scanController?.abort(); scanController = null;
    if (scanning) {
      frameProgress(Number($("frame-track").getAttribute("aria-valuenow")), "stopped", "Analyse interrompue. Tu peux relancer une nouvelle série de captures.");
      $("mood-status").textContent = "";
    }
    scanning = false; $("camera-stage").classList.remove("is-scanning", "is-waiting");
    $("camera-capture").disabled = false; $("camera-stop").textContent = "Fermer la caméra";
    $("camera-capture").setAttribute("aria-busy", "false"); $("face-file").disabled = false;
  }

  function stopCamera() {
    cancelScan();
    cameraSerial++;
    stream?.getTracks().forEach(track => track.stop()); stream = null;
    $("camera-video").srcObject = null; $("camera-video").hidden = true;
    $("camera-capture").hidden = true; $("camera-stop").hidden = true; $("camera-start").disabled = false;
    $("camera-stage").hidden = true; $("emotion-submit").hidden = false;
    if (portrait) $("face-preview").hidden = false;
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
  function suggestEmotion(emotion) {
    $("mood-choice").value = emotion;
    $("mood-status").textContent = "Expression estimée : " + $("mood-choice").selectedOptions[0].textContent + ". Confirme ton humeur ou change-la, puis demande tes films.";
  }
  async function scanFrames() {
    if (scanning || !stream) return;
    const video = $("camera-video");
    if (!video.videoWidth || !video.videoHeight || video.readyState < 2) {
      error("mood", "Attends que la caméra soit prête."); return;
    }
    cancel("emotion"); cancel("mood"); error("mood", ""); $("mood-results").replaceChildren();
    scanning = true; const serial = ++scanSerial, controller = new AbortController(); scanController = controller;
    $("camera-capture").disabled = true; $("camera-capture").setAttribute("aria-busy", "true");
    $("camera-stop").textContent = "Arrêter l’analyse"; $("face-file").disabled = true;
    $("camera-stage").classList.add("is-scanning"); $("mood-status").textContent = "";
    frameProgress(0, "scanning", "Première capture en cours… Le premier chargement du modèle peut prendre un peu de temps.");
    const canvas = document.createElement("canvas"), scale = Math.min(1, 960 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
    let session = null, count = 0, emptyFrames = 0, lastFrame = null;
    const timeout = setTimeout(() => controller.abort(), 180000);
    try {
      while (serial === scanSerial && stream) {
        canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
        const encoded = canvas.toDataURL("image/jpeg", .8);
        const response = await fetch("/api/analyze-frame", {
          method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
          body: JSON.stringify({ image_base64: encoded, session_id: session, reset: session === null }),
        });
        const result = await response.json();
        if (serial !== scanSerial) return;
        if (!response.ok) throw new Error(result.error || "L’analyse des captures est indisponible.");
        if (result.cible !== FRAME_TARGET || !Number.isInteger(result.captures_valides) ||
            result.captures_valides < count || result.captures_valides > FRAME_TARGET || !result.session_id) {
          throw new Error("La progression reçue est invalide. Relance l’analyse.");
        }
        session = result.session_id; count = result.captures_valides;
        if (result.status === "no_face") {
          frameProgress(count, "waiting", "Aucun visage détecté. Replace-toi face à la caméra : la progression reprendra ici.");
          if (++emptyFrames >= 120) throw new Error("Aucun visage détecté assez longtemps. Essaie avec un meilleur éclairage.");
        } else if (result.status === "collecting" || result.status === "done") {
          emptyFrames = 0; lastFrame = encoded;
          frameProgress(count, result.status === "done" ? "done" : "scanning",
            result.status === "done" ? "Analyse terminée. Tu peux confirmer ou corriger l’humeur proposée." :
              `${count} capture${count > 1 ? "s" : ""} validée${count > 1 ? "s" : ""}. Garde ton visage dans le cadre…`);
          if (result.status === "done") {
            if (count !== FRAME_TARGET || !["happy", "sad", "angry", "neutral"].includes(result.emotion)) {
              throw new Error("L’analyse est incomplète. Relance les captures.");
            }
            const bytes = Uint8Array.from(atob(lastFrame.split(",")[1]), char => char.charCodeAt(0));
            portrait = new Blob([bytes], { type: "image/jpeg" });
            $("face-file").value = ""; preview("face-preview", portrait);
            scanning = false; stopCamera(); suggestEmotion(result.emotion); return;
          }
        } else { throw new Error("La capture n’a pas pu être analysée. Réessaie."); }
        // One request at a time; only the server's valid-frame count advances the UI.
        await new Promise(resolve => setTimeout(resolve, 200));
      }
    } catch (e) {
      if (serial === scanSerial) {
        scanning = false; stopCamera();
        const message = e.name === "AbortError" ? "L’analyse a pris trop de temps. Relance les captures." :
          e.name === "SyntaxError" ? "Le serveur a renvoyé une réponse illisible. Réessaie." :
          e.message === "Failed to fetch" ? "Le serveur ne répond plus. Relance-le puis réessaie." : e.message;
        frameProgress(count, "stopped", message); error("mood", message);
      }
    } finally { clearTimeout(timeout); }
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
    cancel("emotion"); stopCamera(); hideFrameProgress(); portrait = $("face-file").files[0] || null;
    preview("face-preview", portrait); error("mood", ""); $("mood-status").textContent = "";
  });
  $("camera-start").addEventListener("click", async () => {
    stopCamera(); hideFrameProgress(); cancel("emotion"); const serial = cameraSerial; error("mood", ""); $("camera-start").disabled = true;
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Caméra indisponible ici. Utilise localhost ou HTTPS, ou importe un portrait.");
      const camera = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
      if (serial !== cameraSerial || window.MauveModes.current !== "mood") { camera.getTracks().forEach(track => track.stop()); return; }
      stream = camera; $("camera-video").srcObject = stream; $("camera-video").hidden = false;
      $("camera-capture").hidden = false; $("camera-stop").hidden = false;
      $("camera-stage").hidden = false; $("camera-badge").textContent = "Prêt à analyser";
      $("emotion-submit").hidden = true; $("face-preview").hidden = true;
    } catch (e) { if (serial === cameraSerial) { stopCamera(); error("mood", e.name === "NotAllowedError" ? "Accès caméra refusé. Tu peux importer un portrait ou choisir ton humeur." : e.message); } }
  });
  $("camera-stop").addEventListener("click", stopCamera);
  $("camera-capture").addEventListener("click", scanFrames);
  $("emotion-form").addEventListener("submit", async event => {
    event.preventDefault(); cancel("mood"); $("mood-results").replaceChildren();
    if (stream) { await scanFrames(); return; }
    try {
      const data = new FormData(); data.append("image", validFile(portrait), "portrait.jpg");
      const result = await send("emotion", "/api/emotion", data); if (!result) return;
      suggestEmotion(result.emotion);
    } catch (e) { error("mood", e.message); }
  });
  $("mood-choice").addEventListener("change", () => {
    stopCamera(); hideFrameProgress(); cancel("emotion"); cancel("mood"); $("mood-results").replaceChildren(); $("mood-status").textContent = ""; error("mood", "");
  });
  $("mood-form").addEventListener("submit", async event => {
    event.preventDefault(); stopCamera(); cancel("emotion"); $("mood-results").replaceChildren();
    const result = await send("mood", "/api/mood", { emotion: $("mood-choice").value }, true); if (!result) return;
    result.items.forEach(item => $("mood-results").append(card(item)));
    $("mood-status").textContent = `${result.items.length} films proposés. ${result.notice}`;
  });
  function reset() {
    stopCamera(); hideFrameProgress(); ["image", "emotion", "mood"].forEach(cancel); portrait = null;
    ["image-form", "emotion-form", "mood-form"].forEach(id => $(id).reset());
    ["scene-preview", "face-preview"].forEach(id => preview(id, null));
    ["image", "mood"].forEach(mode => { error(mode, ""); $(mode + "-status").textContent = ""; $(mode + "-results").replaceChildren(); });
  }
  window.addEventListener("mauve:mode-change", () => {
    stopCamera(); hideFrameProgress(); ["image", "emotion", "mood"].forEach(cancel);
    ["image", "mood"].forEach(mode => {
      if ($(mode + "-status").textContent.startsWith("Analyse en cours") || $(mode + "-status").textContent === "On prépare tes films…") $(mode + "-status").textContent = "";
    });
  });
  window.addEventListener("mauve:vision-reset", reset);
  window.addEventListener("pagehide", reset);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stopCamera(); });
})();
