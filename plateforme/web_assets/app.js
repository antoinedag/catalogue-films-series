"use strict";

const $ = (id) => document.getElementById(id);
const STORAGE = "mauve.discovery.v1";
const fresh = () => ({ answers: {}, branch: [], platforms: [], finished: false });
let state = fresh(), history = [], config, view, busy = false, requestNumber = 0, controller, detailController;
let restoring = false, suppressClick = false;
let pointer, aimIndex = -1, radialObserver;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const formatCount = (n) => new Intl.NumberFormat("fr-FR").format(n);
const dateLabel = (value) => value ? new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "long", year: "numeric" }).format(new Date(value)) : "date inconnue";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}
function icon(name, className = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  if (className) svg.setAttribute("class", className);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", `#${name}`);
  svg.append(use);
  return svg;
}
function imageUrl(url) {
  try { const u = new URL(url); return u.protocol === "https:" && u.hostname === "image.tmdb.org" ? u.href : null; }
  catch { return null; }
}
function externalLink(url, label) {
  try {
    const u = new URL(url);
    if (u.protocol !== "https:" || !["www.youtube.com", "www.themoviedb.org", "themoviedb.org"].includes(u.hostname)) return null;
    const a = el("a", "detail-link", label);
    a.href = u.href; a.target = "_blank"; a.rel = "noopener noreferrer";
    return a;
  } catch { return null; }
}
function poster(url, title, className = "") {
  const fallback = () => { const node = el("span", `poster-fallback ${className}`); node.setAttribute("aria-label", `Affiche indisponible : ${title}`); node.append(icon("play")); return node; };
  const safe = imageUrl(url);
  if (!safe) return fallback();
  const img = el("img", className);
  img.src = safe; img.alt = title; img.loading = "lazy"; img.draggable = false;
  img.addEventListener("error", () => img.replaceWith(fallback()), { once: true });
  return img;
}
function save() {
  try { localStorage.setItem(STORAGE, JSON.stringify({ version: 1, state, history: history.slice(-100) })); } catch { /* The journey also works without browser storage. */ }
}
function remember() { history.push(structuredClone(state)); if (history.length > 100) history.shift(); }
function setError(message) { $("error-message").textContent = message; $("error").hidden = !message; }

async function discover() {
  const serial = ++requestNumber;
  controller?.abort(); controller = new AbortController();
  busy = true;
  $("choice-stage").setAttribute("aria-busy", "true");
  $("carousel").setAttribute("aria-busy", "true");
  $("recommendations").classList.add("updating");
  setError("");
  try {
    const response = await fetch("/api/discover", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(state), signal: controller.signal });
    const payload = await response.json();
    if (serial !== requestNumber) return;
    if (!response.ok) {
      if (restoring && response.status === 400) {
        restoring = false; state = fresh(); history = []; return discover();
      }
      throw new Error(payload.error || "Impossible de mettre à jour la sélection.");
    }
    restoring = false; view = payload; render(); save();
  } catch (error) {
    if (error.name !== "AbortError" && serial === requestNumber) {
      setError(error.message === "Failed to fetch" ? "Le serveur local ne répond plus. Vérifie qu’il est lancé, puis réessaie." : error.message);
      if (!view) $("choice-stage").replaceChildren(el("p", "description", "Tes histoires attendent le catalogue."));
    }
  } finally {
    if (serial === requestNumber) {
      busy = false; $("choice-stage").setAttribute("aria-busy", "false");
      $("carousel").setAttribute("aria-busy", "false");
      $("recommendations").classList.remove("updating");
    }
  }
}

function choiceCard(option, index, skip = false) {
  const key = view.step.key;
  const card = el("button", `choice-card${option.posters?.length && key !== "type" ? " has-posters" : ""}${skip ? " skip-card" : ""}${option.featured ? " popular-genre" : ""}`);
  card.type = "button";
  card.dataset.choice = String(index);
  card.dataset.skip = String(skip);
  card.setAttribute("aria-label", `${option.label}${skip ? "" : `, ${formatCount(option.count)} titres compatibles`}`);
  card.append(icon("play", "card-corner"), icon("play", "card-corner bottom"));
  if (option.posters?.length && key !== "type") {
    const stack = el("span", "card-posters"); stack.setAttribute("aria-hidden", "true");
    option.posters.forEach((url) => { const img = poster(url, ""); stack.append(img); }); card.append(stack);
  }
  const art = key === "type" ? (option.values[0] === "serie" ? "series" : "play") : key === "platform" ? "series" : "spark";
  card.append(icon(skip ? "spark" : art, "card-art"));
  card.append(el("span", "card-badge", skip ? "LIBRE" : key === "type" ? String(index + 1).padStart(2, "0") : `${formatCount(option.count)} TITRES`));
  card.append(el("span", `card-label${option.label.length > 18 ? " long" : ""}`, option.label));
  const subtitle = el("span", "card-subtitle", option.subtitle); subtitle.title = option.subtitle;
  card.append(subtitle);
  const verdict = el("span", "choice-verdict"); verdict.setAttribute("aria-hidden", "true");
  verdict.append(icon("check", "verdict-check"), icon("close", "verdict-cross"));
  card.append(verdict);
  card.addEventListener("click", (event) => {
    if (suppressClick) { event.preventDefault(); return; }
    if (skip) skipStep(); else choose(option, index);
  });
  return card;
}

function isRadial() { return !!view?.step && view.options.length > 2; }

function clearAim() {
  aimIndex = -1;
  $("choice-stage").classList.remove("is-aiming");
  $("choice-stage").querySelectorAll("[data-choice]").forEach(card => {
    card.classList.remove("is-target", "is-rejected");
    card.style.removeProperty("--selection-strength");
  });
  const caption = $("choice-stage").querySelector(".aim-caption");
  if (caption) caption.textContent = "Vise ton envie";
  $("choice-stage").querySelector(".orbit-canvas")?.classList.remove("has-aim");
  const slider = $("swipe-range");
  if (slider) { slider.value = "50"; slider.setAttribute("aria-valuetext", "Zone neutre : aucun choix"); slider.parentElement.classList.add("in-neutral"); }
}

function binaryFeedback(index, strength = 1) {
  const stage = $("choice-stage");
  const cards = [...stage.querySelectorAll(".choice-card")];
  if (!cards[index]) { clearAim(); return; }
  stage.classList.add("is-aiming");
  cards.forEach((card, i) => {
    card.classList.toggle("is-target", i === index);
    card.classList.toggle("is-rejected", i !== index);
    card.style.setProperty("--selection-strength", String(Math.min(1, strength)));
  });
  if (aimIndex !== index) $("interaction-status").textContent = `${cards[index].querySelector(".card-label").textContent} visé. Relâche après le geste pour choisir.`;
  aimIndex = index;
}

function previewSwipe(value) {
  const position = MauveSelection.swipePosition((value - 50) * 2.4);
  if (position.index < 0) {
    clearAim();
    $("interaction-status").textContent = "Zone neutre : tu peux continuer à réfléchir. Relâcher ici ne sélectionne rien.";
  } else binaryFeedback(position.index, position.strength);
  const slider = $("swipe-range");
  if (slider) {
    slider.value = String(position.value);
    slider.parentElement.classList.toggle("in-neutral", position.index < 0);
    slider.setAttribute("aria-valuetext", position.index < 0 ? "Zone neutre : aucun choix" : `${position.index === 0 ? "Gauche" : "Droite"} : ${$("choice-stage").querySelector(`[data-choice="${position.index}"] .card-label`)?.textContent || "choix"}`);
  }
  return position.index;
}

function commitBinary(index) {
  if (index < 0 || busy || !view?.step) return;
  if (view.options[index]) choose(view.options[index], index);
  else if (index === 1 && view.options.length === 1 && view.step.can_skip && !state.platforms.length) skipStep();
}

function renderSwipeSlider(stage) {
  const control = el("div", "swipe-slider in-neutral");
  const zone = el("span", "swipe-neutral-zone"); zone.setAttribute("aria-hidden", "true");
  const label = el("label", "sr-only", "Choix gauche ou droite. Les 20 % du centre sont neutres. Au clavier : flèches pour viser, Entrée pour choisir.");
  label.htmlFor = "swipe-range";
  const range = el("input", "swipe-range"); range.type = "range"; range.id = "swipe-range";
  range.min = "0"; range.max = "100"; range.step = "1"; range.value = "50";
  range.setAttribute("aria-valuetext", "Zone neutre : aucun choix");
  let activePointer = null;
  range.addEventListener("input", () => { if (!busy) previewSwipe(Number(range.value)); });
  range.addEventListener("pointerdown", event => {
    if (busy || event.button !== 0) return;
    activePointer = { id: event.pointerId, request: requestNumber };
    range.setPointerCapture?.(event.pointerId);
  });
  range.addEventListener("pointerup", event => {
    if (!activePointer || activePointer.id !== event.pointerId) return;
    const request = activePointer.request; activePointer = null;
    if (busy || request !== requestNumber) return;
    commitBinary(previewSwipe(Number(range.value)));
  });
  range.addEventListener("pointercancel", () => { activePointer = null; clearAim(); });
  range.addEventListener("keydown", event => {
    if (event.key === "Escape") { activePointer = null; clearAim(); }
    if (event.key === "Enter") { event.preventDefault(); commitBinary(previewSwipe(Number(range.value))); }
  });
  control.append(label, zone, range); stage.append(control);
}

function renderRadial(stage) {
  stage.classList.add("radial-stage");
  const tools = el("div", "orbit-tools");
  tools.append(el("span", "orbit-count", `${view.options.length} choix · une seule étape`));
  if (view.options.length > 12) {
    const label = el("label", "orbit-search");
    label.append(el("span", "sr-only", "Rechercher parmi les choix"));
    const input = el("input"); input.type = "search"; input.placeholder = "Trouver un choix…"; input.autocomplete = "off";
    input.addEventListener("input", () => layoutRadial(input.value));
    label.append(input); tools.append(label);
  }
  const viewport = el("div", "orbit-viewport");
  viewport.setAttribute("aria-label", "Tous les choix en cercle. Le plateau défile si nécessaire.");
  const canvas = el("div", "orbit-canvas");
  const ray = el("span", "aim-ray"); ray.setAttribute("aria-hidden", "true");
  const hub = el("button", "aim-hub"); hub.type = "button";
  hub.setAttribute("aria-label", "Arc de sélection : maintiens, vise une carte et relâche dessus");
  hub.append(icon("bow", "aim-bow"));
  const caption = el("span", "aim-caption", "Vise ton envie"); caption.setAttribute("aria-hidden", "true");
  canvas.append(ray, hub, caption);
  view.options.forEach((option, index) => {
    const card = el("button", `radial-card${option.featured ? " popular-genre" : ""}`); card.type = "button"; card.dataset.choice = String(index);
    card.title = option.label;
    card.setAttribute("aria-label", `${option.label}, ${formatCount(option.count)} titres compatibles${option.featured ? ", parmi les cinq genres les plus populaires" : ""}`);
    const label = el("span", "radial-label", option.label);
    card.append(label, el("span", "radial-count", `${formatCount(option.count)} titres`));
    const check = icon("check", "radial-check"); card.append(check);
    card.addEventListener("click", event => {
      if (suppressClick) { event.preventDefault(); return; }
      choose(option, index);
    });
    card.addEventListener("focus", () => {
      const r = card.getBoundingClientRect();
      aimRadial({ clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 });
    });
    canvas.append(card);
  });
  viewport.append(canvas);
  const empty = el("p", "orbit-empty", "Aucun choix ne correspond à cette recherche."); empty.hidden = true;
  const hint = el("p", "orbit-scroll-hint", "Tous les choix sont sur ce plateau. Fais-le défiler si nécessaire, ou utilise la recherche.");
  stage.append(tools, viewport, empty, hint);
  layoutRadial();
  if (typeof ResizeObserver !== "undefined") {
    radialObserver = new ResizeObserver(() => layoutRadial(stage.querySelector("input")?.value || ""));
    radialObserver.observe(viewport);
  }
}

function layoutRadial(query = "") {
  const stage = $("choice-stage"), canvas = stage.querySelector(".orbit-canvas");
  if (!canvas) return;
  clearAim();
  const normalize = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const search = normalize(query.trim());
  const all = [...canvas.querySelectorAll(".radial-card")];
  all.forEach(card => { card.hidden = !normalize(view.options[Number(card.dataset.choice)].label).includes(search); });
  const cards = all.filter(card => !card.hidden);
  const viewport = stage.querySelector(".orbit-viewport");
  const width = viewport.clientWidth || Math.max(280, window.innerWidth - 48);
  const layout = MauveSelection.radialLayout(cards.length, width);
  canvas.classList.toggle("dense-orbit", layout.cardWidth < 128);
  canvas.style.width = `${layout.width}px`; canvas.style.height = `${layout.height}px`;
  canvas.style.setProperty("--orbit-card-width", `${layout.cardWidth}px`);
  canvas.style.setProperty("--orbit-card-height", `${layout.cardHeight}px`);
  canvas.querySelectorAll(".orbit-ring").forEach(ring => ring.remove());
  layout.rings.forEach(ring => {
    const node = el("span", "orbit-ring"); node.setAttribute("aria-hidden", "true");
    node.style.width = `${ring.radiusX * 2}px`; node.style.height = `${ring.radiusY * 2}px`;
    canvas.prepend(node);
  });
  cards.forEach((card, i) => {
    card.style.left = `${layout.width / 2 + layout.points[i].x}px`;
    card.style.top = `${layout.height / 2 + layout.points[i].y}px`;
  });
  stage.querySelector(".orbit-empty").hidden = cards.length > 0;
  viewport.hidden = cards.length === 0;
  stage.querySelector(".orbit-count").textContent = `${cards.length}${search ? ` / ${all.length}` : ""} choix · une seule étape`;
  requestAnimationFrame(() => {
    if (canvas.isConnected) {
      viewport.scrollLeft = Math.max(0, (viewport.scrollWidth - viewport.clientWidth) / 2);
      viewport.scrollTop = Math.max(0, (viewport.scrollHeight - viewport.clientHeight) / 2);
    }
  });
}

function aimRadial(event) {
  const canvas = $("choice-stage").querySelector(".orbit-canvas");
  if (!canvas || busy) return -1;
  const bounds = canvas.getBoundingClientRect();
  const dx = event.clientX - (bounds.left + bounds.width / 2);
  const dy = event.clientY - (bounds.top + bounds.height / 2);
  const distance = Math.hypot(dx, dy);
  const cards = [...canvas.querySelectorAll(".radial-card:not([hidden])")];
  let target, nearest = 23;
  if (distance > 64) cards.forEach(card => {
    const delta = MauveSelection.distanceToRect(event.clientX, event.clientY, card.getBoundingClientRect());
    if (delta < nearest) { nearest = delta; target = card; }
  });
  const index = target ? Number(target.dataset.choice) : -1;
  canvas.style.setProperty("--aim-angle", `${Math.atan2(dy, dx)}rad`);
  canvas.style.setProperty("--aim-length", `${Math.max(62, distance - 16)}px`);
  canvas.classList.toggle("has-aim", distance > 64);
  cards.forEach(card => card.classList.toggle("is-target", card === target));
  canvas.querySelector(".aim-caption").textContent = target ? view.options[index].label : pointer ? "Vise une carte, puis relâche" : "Vise ton envie";
  if (target && aimIndex !== index) $("interaction-status").textContent = `${view.options[index].label} visé.`;
  aimIndex = index;
  return index;
}

function render() {
  const step = view.step;
  const initial = step?.key === "type";
  $("question").replaceChildren();
  $("question").classList.toggle("question-single", !initial && !view.complete);
  if (initial) {
    $("question").append(document.createTextNode("Ce soir, tu es plutôt…"), el("span", "", "film ou série ?"));
  } else if (view.final_result) {
    $("question").append(document.createTextNode("On a trouvé"), el("span", "", "ton histoire."));
  } else if (view.complete) {
    $("question").append(document.createTextNode("Le prochain coup de cœur"), el("span", "", "est peut-être ici."));
  } else { $("question").textContent = step.title; }
  $("description").textContent = view.final_result ? "Un seul programme correspond à tes envies. Plus besoin d’affiner." : view.complete ? "Ta sélection, affinée au fil de tes envies." : step.description;
  $("chapter-label").textContent = view.complete ? "À TOI DE LANCER L’HISTOIRE" : step.label.toUpperCase();
  $("step-count").textContent = view.complete ? "SÉLECTION" : `${String(step.index + 1).padStart(2, "0")} / ${step.total}`;
  $("intro-note").hidden = !initial;
  $("notice").replaceChildren();
  if (step?.estimated) $("notice").append(el("strong", "", "Critère estimé. "), document.createTextNode("Une indication d’ambiance, dont la confiance est précisée dans les fiches."));
  if (step?.missing_duration) $("notice").append(document.createTextNode(`${formatCount(step.missing_duration)} titre(s) sans durée connue seront exclus si tu choisis une durée. Pour les séries : durée médiane d’un épisode.`));
  $("notice").hidden = !$("notice").childNodes.length;
  radialObserver?.disconnect(); pointer = null; aimIndex = -1;
  const stage = $("choice-stage"); stage.replaceChildren(); stage.classList.remove("single-choice", "radial-stage", "is-aiming");
  $("discovery").classList.toggle("has-radial", isRadial());
  stage.setAttribute("aria-label", isRadial() ? "Tous les choix : vise une carte depuis l’arc central, ou clique dessus" : "Choisis une carte, ou glisse à gauche ou à droite");
  if (view.final_result) {
    const result = view.final_result;
    $("interaction-status").textContent = `${result.titre} est le seul programme compatible. Voici ton résultat final.`;
    const final = el("div", "completion single-result"); final.setAttribute("aria-labelledby", "single-result-title");
    const copy = el("div", "single-result-copy");
    copy.append(el("p", "eyebrow", "TON RÉSULTAT FINAL"));
    const title = el("h2", "", result.titre); title.id = "single-result-title"; copy.append(title);
    copy.append(el("p", "detail-meta", [result.annee, result.type === "film" ? "Film" : "Série", result.note != null ? `★ ${result.note.toFixed(1)} / 10` : null].filter(Boolean).join(" · ")));
    const button = el("button", "primary-button", "Voir la fiche"); button.type = "button";
    button.addEventListener("click", () => openDetail(result.id)); copy.append(button);
    final.append(poster(result.poster_url, result.titre, "single-result-poster"), copy); stage.append(final);
  } else if (view.complete) {
    const complete = el("div", "completion"); complete.append(icon("spark"), el("p", "", `${formatCount(view.total)} histoire${view.total > 1 ? "s" : ""} ${view.total > 1 ? "correspondent" : "correspond"} à tes envies. Explore les affiches ci-dessous pour trouver la tienne.`));
    const button = el("button", "primary-button", "Explorer ma sélection"); button.type = "button";
    button.addEventListener("click", () => $("recommendations").scrollIntoView({ behavior: reducedMotion.matches ? "instant" : "smooth", block: "start" }));
    complete.append(button); stage.append(complete);
  } else if (isRadial()) {
    renderRadial(stage);
  } else {
    view.options.forEach((option, index) => stage.append(choiceCard(option, index)));
    if (view.options.length === 1 && step.can_skip && !state.platforms.length) {
      stage.append(choiceCard({ label: "Peu importe", subtitle: "Garder toutes les possibilités.", values: [] }, 1, true));
    } else if (view.options.length < 2) stage.classList.add("single-choice");
    if (!view.options.length) {
      stage.append(el("p", "description", state.platforms.length ? "Toutes les plateformes disponibles sont sélectionnées. Tu peux continuer." : "Aucune préférence disponible à cette étape. Passe ce critère ou reviens en arrière."));
    }
    if (stage.querySelectorAll(".choice-card").length === 2) renderSwipeSlider(stage);
  }
  $("gesture-hint").hidden = view.complete || !view.options.length;
  $("gesture-hint").replaceChildren();
  if (isRadial()) {
    $("gesture-hint").append(el("span", "", "Depuis l’arc : maintiens, vise, relâche."), el("span", "hint-or", "Ou clique sur une carte."));
  } else {
    $("gesture-hint").append(el("span", "keycap", "←"), el("span", "", "Glisse puis relâche"), el("span", "hint-or", "au centre, tu restes indécis"), el("span", "keycap", "→"));
  }
  $("back").hidden = !history.length;
  $("skip").hidden = !step?.can_skip || (step.key === "platform" && state.platforms.length > 0);
  $("finish").hidden = !view.show_results || view.complete;
  $("continue-platforms").hidden = step?.key !== "platform" || !state.platforms.length;
  $("selected-platforms").replaceChildren();
  view.platforms.forEach((p) => {
    const chip = el("span", "platform-chip", p.name); const remove = el("button", "", "×"); remove.type = "button";
    remove.setAttribute("aria-label", `Retirer ${p.name}`);
    remove.addEventListener("click", () => { if (busy) return; remember(); state.platforms = state.platforms.filter((id) => id !== p.id); state.branch = []; discover(); });
    chip.append(remove); $("selected-platforms").append(chip);
  });
  $("selected-platforms").hidden = !view.platforms.length || view.complete;
  renderCrumbs(); renderProgress(); renderResults();
}

function renderCrumbs() {
  const nav = $("breadcrumbs"); nav.replaceChildren(); nav.hidden = !view.chips.length;
  view.chips.forEach((chip) => {
    const button = el("button", "crumb", chip.value); button.type = "button";
    button.title = `Modifier : ${chip.label}`;
    button.append(el("span", "", "×"));
    button.addEventListener("click", () => {
      if (busy) return;
      remember(); const order = config.steps.map((s) => s.key); const start = order.indexOf(chip.key);
      Object.keys(state.answers).forEach((key) => { if (order.indexOf(key) >= start) delete state.answers[key]; });
      state.branch = []; state.platforms = []; state.finished = false; discover();
    }); nav.append(button);
  });
}
function renderProgress() {
  $("progress").replaceChildren();
  const total = view.step?.total || (state.answers.type === "serie" ? 12 : 11);
  for (let i = 0; i < total; i++) {
    const dot = el("span", view.complete || i < view.step.index ? "done" : i === view.step.index ? "active" : "");
    dot.setAttribute("aria-hidden", "true"); $("progress").append(dot);
  }
  $("progress").setAttribute("aria-label", view.complete ? "Sélection terminée" : `Étape ${view.step.index + 1} sur ${total}`);
}
function renderResults() {
  $("recommendations").hidden = !view.show_results || !!view.final_result;
  $("carousel").replaceChildren();
  $("match-count").textContent = `${formatCount(view.total)} titre${view.total > 1 ? "s" : ""}`;
  $("catalogue-date").textContent = dateLabel(view.catalogue_date);
  if (!view.show_results || view.final_result) return;
  if (!view.results.length) {
    const empty = el("div", "empty-results"); empty.append(el("strong", "", "Un peu trop précis ?"), el("span", "", "Aucun titre ne correspond à tous ces choix. Modifie une préférence pour élargir ta sélection."));
    $("carousel").append(empty); return;
  }
  view.results.forEach((result, i) => {
    const card = el("button", "result-card"); card.type = "button"; card.setAttribute("aria-label", `Voir la fiche : ${result.titre}`);
    const visual = el("span", "poster"); visual.append(poster(result.poster_url, result.titre), el("span", "result-rank", String(i + 1)));
    if (result.note != null) visual.append(el("span", "result-rating", `★ ${result.note.toFixed(1)}`));
    card.append(visual, el("span", "result-title", result.titre), el("span", "result-meta", [result.annee, result.type === "film" ? "Film" : "Série", result.duration_minutes ? `${Math.round(result.duration_minutes)} min${result.type === "serie" ? " / ép." : ""}` : null].filter(Boolean).join(" · ")));
    card.addEventListener("click", () => openDetail(result.id)); $("carousel").append(card);
  });
  $("carousel").scrollLeft = 0;
}

async function choose(option, index) {
  if (busy || !view.step) return;
  const choosingRequest = requestNumber;
  busy = true;
  $("interaction-status").textContent = `${option.label} sélectionné.`;
  const card = $("choice-stage").querySelector(`[data-choice="${index}"]`);
  if (card) {
    if (!isRadial()) binaryFeedback(index);
    card.classList.add("selection-confirmed");
    if (!reducedMotion.matches) await new Promise((resolve) => setTimeout(resolve, 230));
  }
  if (choosingRequest !== requestNumber) return;
  remember();
  if (view.step.key === "platform") {
    state.platforms = [...new Set([...state.platforms, option.values[0]])]; state.branch = [];
  } else {
    state.answers[view.step.key] = option.values[0]; state.branch = [];
  }
  discover();
}
function skipStep() {
  if (busy || !view.step?.can_skip) return;
  remember(); state.answers[view.step.key] = null; state.branch = []; state.platforms = []; discover();
}
function back() {
  if (busy || !history.length) return;
  state = history.pop(); discover();
}
function restart() { controller?.abort(); state = fresh(); history = []; discover(); }

async function openDetail(id) {
  detailController?.abort(); detailController = new AbortController();
  const activeController = detailController;

  $("detail-content").replaceChildren(el("div", "detail-loading", "On ouvre la fiche…"));
  if (!$("detail-dialog").open) $("detail-dialog").showModal();
  try {
    const response = await fetch(`/api/titles/${encodeURIComponent(id)}`, { signal: activeController.signal });
    const data = await response.json(); if (!response.ok) throw new Error(data.error || "Fiche indisponible.");
    if (activeController !== detailController || !$("detail-dialog").open) return;
    const layout = el("div", "detail-layout"), copy = el("div", "detail-copy");
    layout.append(poster(data.poster_url, data.titre, "detail-poster"), copy);
    copy.append(el("p", "eyebrow", data.type === "film" ? "UNE NOUVELLE HISTOIRE" : "ENCORE UN ÉPISODE ?"));
    const title = el("h2", "", data.titre); title.id = "detail-title"; copy.append(title);
    copy.append(el("p", "detail-meta", [data.annee, data.duration_minutes ? `${Math.round(data.duration_minutes)} min${data.type === "serie" ? " / épisode" : ""}` : "Durée inconnue", data.language, data.note != null ? `★ ${data.note.toFixed(1)} / 10 (${formatCount(data.votes || 0)} votes)` : null].filter(Boolean).join(" · ")));
    copy.append(el("p", "detail-meta", data.genres.join(" · ")), el("p", "detail-synopsis", data.synopsis));
    copy.append(el("h3", "", "Où regarder en France"));
    const providers = el("div", "provider-list");
    data.providers.forEach((p) => { const item = el("div", "provider", p.name); item.append(el("small", "", p.offers.join(" · "))); providers.append(item); });
    if (!data.providers.length) providers.append(el("p", "detail-date", "Aucun accès par abonnement ou gratuit renseigné en France."));
    copy.append(providers, el("p", "detail-date", `Disponibilités ${data.providers_date ? `relevées le ${dateLabel(data.providers_date)}` : "non datées"} · TMDB / JustWatch. À vérifier sur la plateforme.`));
    for (const link of [externalLink(data.watch_url, "Vérifier les disponibilités"), externalLink(data.trailer_url, "Voir la bande-annonce")]) if (link) copy.append(link);
    const estimates = el("section", "estimates"); estimates.append(el("h3", "", "Les nuances de cette histoire"), el("p", "detail-date", "Catégories estimées à partir des métadonnées. L’ambiance musicale ne décrit pas nécessairement la bande originale."));
    const list = el("dl"); data.estimates.forEach((estimate) => {
      const group = el("div"); const dd = el("dd", "", estimate.value || "Non renseigné");
      dd.append(el("small", "", ` · confiance ${estimate.confidence}`)); group.append(el("dt", "", estimate.label), dd); list.append(group);
    }); estimates.append(list); copy.append(estimates);
    const recommendationSections = [
  { key: "similar", title: "Vous apprécierez aussi" },
  { key: "actors", title: "Des mêmes acteurs" },
  { key: "producer", title: "Du même producteur" },
  { key: "era", title: "De la même époque" },
  { key: "music", title: "Du même univers musical" },
  { key: "clothing", title: "Du même style vestimentaire" },
  { key: "time", title: "À regarder au même moment de la journée" },
];

const recommendations = el("div", "detail-recommendations");

for (const section of recommendationSections) {
  const titles = (data.recommendations?.[section.key] || [])
    .filter((item) => String(item.id) !== String(data.id ?? id));

  if (!titles.length) continue;

  const row = el("section", "recommendation-section");
  const track = el("div", "recommendation-track");

  for (const [index, item] of titles.entries()) {
    const card = el("button", "recommendation-card");
    card.type = "button";
    card.hidden = index >= 5;
    card.append(
      poster(item.poster_url, item.titre, "recommendation-poster"),
      el("span", "recommendation-title", item.titre || "Titre inconnu")
    );

    if (item.annee) {
      card.append(el("span", "recommendation-year", String(item.annee)));
    }

    card.addEventListener("click", () => openDetail(item.id));
    track.append(card);
  }

  row.append(el("h3", "", section.title), track);

  if (titles.length > 5) {
    const more = el("button", "recommendation-more", "Voir plus");
    more.type = "button";
    more.setAttribute("aria-expanded", "false");

    more.addEventListener("click", () => {
      const expanded = more.getAttribute("aria-expanded") === "true";

      track.querySelectorAll(".recommendation-card").forEach((card, index) => {
        card.hidden = expanded && index >= 5;
      });

      more.textContent = expanded ? "Voir plus" : "Voir moins";
      more.setAttribute("aria-expanded", String(!expanded));
    });

    row.append(more);
  }

  recommendations.append(row);
}

if (recommendations.childElementCount) {
  copy.append(recommendations);
}
    $("detail-content").replaceChildren(layout);
  } catch (error) {
    if (error.name !== "AbortError") $("detail-content").replaceChildren(el("p", "detail-loading", error.message || "Impossible de charger cette fiche."));
  }
}

$("skip").addEventListener("click", skipStep);
$("back").addEventListener("click", back);
$("restart").addEventListener("click", () => {
  if (window.MauveModes?.current === "taste") window.dispatchEvent(new Event("mauve:taste-reset"));
  else if (["image", "mood"].includes(window.MauveModes?.current)) window.dispatchEvent(new Event("mauve:vision-reset"));
  else restart();
});
$("retry").addEventListener("click", () => config ? discover() : start());
$("continue-platforms").addEventListener("click", () => {
  if (busy || !state.platforms.length) return;
  remember(); state.answers.platform = [...state.platforms]; state.platforms = []; state.branch = []; discover();
});
$("finish").addEventListener("click", () => {
  if (busy) return;
  remember();
  if (state.platforms.length) state.answers.platform = [...state.platforms];
  state.platforms = []; state.branch = []; state.finished = true; discover();
});
$("close-detail").addEventListener("click", () => $("detail-dialog").close());
$("detail-dialog").addEventListener("close", () => detailController?.abort());
$("detail-dialog").addEventListener("click", (event) => { if (event.target === $("detail-dialog")) { const r = $("detail-dialog").getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) $("detail-dialog").close(); } });
for (const [id, direction] of [["carousel-prev", -1], ["carousel-next", 1]]) $(id).addEventListener("click", () => $("carousel").scrollBy({ left: direction * $("carousel").clientWidth * .75, behavior: reducedMotion.matches ? "instant" : "smooth" }));
document.addEventListener("keydown", (event) => {
  if (window.MauveModes?.current !== "explore") return;
  if ($("detail-dialog").open || busy || !view?.step || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)) return;
  if (event.target.closest?.(".carousel")) return;
  if (event.key === "Escape") { pointer = null; clearAim(); return; }
  if (isRadial()) {
    const cards = [...$("choice-stage").querySelectorAll(".radial-card:not([hidden])")];
    let position = cards.indexOf(document.activeElement);
    const direction = ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : ["ArrowRight", "ArrowDown"].includes(event.key) ? 1 : 0;
    if (direction && cards.length) {
      event.preventDefault(); position = position < 0 ? (direction > 0 ? 0 : cards.length - 1) : (position + direction + cards.length) % cards.length;
      cards[position].focus();
    }
    return;
  }
  const index = event.key === "ArrowLeft" ? 0 : event.key === "ArrowRight" ? 1 : -1;
  if (index >= 0) { const card = $("choice-stage").querySelector(`[data-choice="${index}"]`); if (card) { event.preventDefault(); card.click(); } }
});
$("choice-stage").addEventListener("pointerdown", (event) => {
  if (busy || !view?.step || event.button !== 0 || event.target.closest("input, .orbit-tools, .card-subtitle")) return;
  const radial = isRadial();
  pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, dx: 0, dy: 0, dragging: false, radial, request: requestNumber, span: $("swipe-range")?.getBoundingClientRect().width || 240 };
  if (radial && event.target.closest(".aim-hub")) {
    pointer.dragging = true;
    $("choice-stage").setPointerCapture(event.pointerId);
    $("choice-stage").classList.add("is-aiming");
    event.preventDefault();
  }
});
$("choice-stage").addEventListener("pointermove", (event) => {
  if (busy) return;
  if (isRadial() && (!pointer || pointer.id === event.pointerId)) aimRadial(event);
  if (!pointer || event.pointerId !== pointer.id) return;
  const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y;
  pointer.dx = dx; pointer.dy = dy;
  if (!pointer.radial && !pointer.dragging && Math.abs(dy) > Math.abs(dx) && Math.abs(dy) > 12) { pointer = null; clearAim(); return; }
  if (pointer.dragging || (pointer.radial ? Math.hypot(dx, dy) : Math.abs(dx)) > 10) {
    pointer.dragging = true;
    $("choice-stage").setPointerCapture(event.pointerId);
    if (!pointer.radial) previewSwipe(MauveSelection.swipePosition(dx, pointer.span).value);
  }
});
function endPointer(event, canceled = false) {
  if (!pointer || pointer.id !== event.pointerId) return;
  const done = pointer;
  const target = done.radial && !canceled ? aimRadial(event) : -1;
  pointer = null;
  if ($("choice-stage").hasPointerCapture?.(event.pointerId)) $("choice-stage").releasePointerCapture(event.pointerId);
  if (done.request !== requestNumber) { clearAim(); return; }
  if (done.dragging) {
    if (!canceled && (!done.radial || Math.hypot(done.dx, done.dy) > 10)) {
      suppressClick = true; setTimeout(() => { suppressClick = false; }, 250);
    }
    if (!canceled && done.radial && target >= 0) {
      choose(view.options[target], target); return;
    }
    if (!canceled && !done.radial) {
      const index = previewSwipe(MauveSelection.swipePosition(event.clientX - done.x, done.span).value);
      if (index >= 0) { commitBinary(index); return; }
    }
  }
  clearAim();
}
$("choice-stage").addEventListener("pointerup", (event) => endPointer(event));
$("choice-stage").addEventListener("pointercancel", (event) => endPointer(event, true));
$("choice-stage").addEventListener("lostpointercapture", (event) => endPointer(event, true));
$("choice-stage").addEventListener("pointerleave", () => {
  if (!pointer && !busy) clearAim();
});
window.addEventListener("resize", () => {
  if (isRadial()) layoutRadial($("choice-stage").querySelector("input")?.value || "");
});

async function start() {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE) || "null");
    if (stored?.version === 1 && stored.state && Array.isArray(stored.history)) {
      state = { ...fresh(), ...stored.state, branch: [] };
      history = stored.history.slice(-100).filter((item) => item && typeof item === "object").map((item) => ({ ...fresh(), ...item, branch: [] }));
      history = history.filter((item, index) => index === 0 || JSON.stringify(item) !== JSON.stringify(history[index - 1]));
      while (history.length && JSON.stringify(history.at(-1)) === JSON.stringify(state)) history.pop();
      restoring = true;
    }
  } catch { state = fresh(); history = []; }
  try {
    const response = await fetch("/api/config"); if (!response.ok) throw new Error("Le catalogue est indisponible.");
    config = await response.json();
    if (!window.MauveModes || window.MauveModes.current === "home") document.title = `${config.brand} — Trouve ta prochaine histoire`;
    await discover();
  } catch (error) { setError(error.message); $("choice-stage").replaceChildren(); busy = false; }
}
window.MauveUI = { el, icon, poster, openDetail, formatCount };
window.addEventListener("mauve:mode-change", event => {
  pointer = null; clearAim();
  if (event.detail === "explore" && isRadial()) requestAnimationFrame(() => layoutRadial($("choice-stage").querySelector("input")?.value || ""));
});
start();
