(function () {
  "use strict";
  const { el, icon, poster, openDetail } = window.MauveUI;
  const $ = id => document.getElementById(id);
  const STORAGE = "mauve.tastes.v1";
  let seeds = [null, null, null], response = null, recommendBusy = false;
  let recommendController, recommendationSerial = 0;
  const searches = [null, null, null], searchSerials = [0, 0, 0];
  let restoreResults = false;
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE) || "null");
    if (saved?.version === 1 && Array.isArray(saved.seeds) && saved.seeds.length === 3) {
      const seen = new Set();
      seeds = saved.seeds.map(seed => {
        if (!seed || typeof seed.id !== "string" || !/^movie:[1-9]\d*$/.test(seed.id) || typeof seed.titre !== "string" || seen.has(seed.id)) return null;
        seen.add(seed.id); return seed;
      });
      restoreResults = saved.hadResults === true && seeds.every(Boolean);
    }
  } catch { /* Start with three empty slots if storage is unavailable or damaged. */ }

  function save() {
    try { localStorage.setItem(STORAGE, JSON.stringify({ version: 1, seeds, hadResults: !!response })); } catch { /* Optional persistence. */ }
  }
  function updateSubmit() {
    const count = seeds.filter(Boolean).length;
    $("seed-count").textContent = `${count} / 3 films choisis`;
    $("taste-submit").disabled = count !== 3 || recommendBusy;
    $("taste-submit").textContent = recommendBusy ? "On cherche tes histoires…" : "Trouver mes 5 films";
  }
  function invalidate() {
    recommendationSerial++; recommendController?.abort(); recommendBusy = false; response = null;
    $("taste-results").hidden = true; $("taste-result-cards").replaceChildren();
    $("taste-results").setAttribute("aria-busy", "false");
    $("taste-status").textContent = ""; $("taste-error").hidden = true;
  }
  function closeSearch(index) {
    const list = $(`seed-suggestions-${index}`), input = $(`seed-input-${index}`);
    if (list) { list.hidden = true; list.replaceChildren(); }
    if (input) { input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); }
  }
  function chooseSeed(index, seed) {
    if (seeds.some((current, i) => i !== index && current?.id === seed.id)) {
      $("taste-status").textContent = "Ce film est déjà choisi. Ajoute un autre coup de cœur."; return;
    }
    invalidate(); seeds[index] = seed; save(); renderSlots();
    const next = seeds.findIndex(seed => !seed);
    if (next >= 0) $(`seed-input-${next}`)?.focus();
    else $("taste-submit").focus();
  }
  function renderSlots() {
    searches.forEach((controller, index) => { controller?.abort(); searchSerials[index]++; });
    $("seed-slots").replaceChildren();
    seeds.forEach((seed, index) => {
      const slot = el("div", `seed-slot${seed ? " has-seed" : ""}`);
      slot.append(el("span", "seed-index", String(index + 1).padStart(2, "0")));
      if (seed) {
        slot.append(poster(seed.poster_url, seed.titre, "seed-selected-poster"));
        const copy = el("div", "seed-selected-copy"); copy.append(el("strong", "", seed.titre), el("span", "", seed.annee || "Année inconnue"));
        const remove = el("button", "seed-remove"); remove.type = "button"; remove.setAttribute("aria-label", `Changer ${seed.titre}`); remove.append(icon("close"));
        remove.addEventListener("click", () => { invalidate(); seeds[index] = null; save(); renderSlots(); $(`seed-input-${index}`)?.focus(); });
        slot.append(copy, remove);
      } else {
        const label = el("label", "", "Un film que tu aimes"); label.htmlFor = `seed-input-${index}`;
        const input = el("input", "seed-input"); input.id = label.htmlFor; input.type = "search"; input.placeholder = "Ex. Interstellar"; input.maxLength = 120;
        input.setAttribute("role", "combobox"); input.setAttribute("aria-autocomplete", "list"); input.setAttribute("aria-expanded", "false");
        const list = el("div", "seed-suggestions"); list.id = `seed-suggestions-${index}`; list.setAttribute("role", "listbox"); list.setAttribute("aria-label", `Résultats pour le film ${index + 1}`); list.hidden = true;
        input.setAttribute("aria-controls", list.id);
        const note = el("p", "seed-search-note", "Le titre, l’affiche et l’année pour choisir le bon film.");
        let timer, active = -1, items = [];
        function activate(position) {
          if (!items.length) return;
          active = (position + items.length) % items.length;
          [...list.children].forEach((child, i) => { child.classList.toggle("is-active", i === active); child.setAttribute("aria-selected", String(i === active)); });
          input.setAttribute("aria-activedescendant", `${list.id}-${active}`);
        }
        async function search() {
          if (!input.isConnected || modes.current !== "taste") return;
          const query = input.value.trim(), serial = ++searchSerials[index];
          searches[index]?.abort(); searches[index] = new AbortController();
          closeSearch(index); items = []; active = -1;
          if (query.length < 2) { note.textContent = "Écris au moins deux caractères."; return; }
          note.textContent = "Recherche…";
          try {
            const result = await fetch(`/api/search?q=${encodeURIComponent(query)}`, { signal: searches[index].signal });
            const payload = await result.json();
            if (!result.ok) throw new Error(payload.error || "Recherche indisponible.");
            if (serial !== searchSerials[index] || !input.isConnected) return;
            items = payload.items.filter(item => !seeds.some(seed => seed?.id === item.id));
            items.forEach((item, position) => {
              const option = el("button", "seed-suggestion"); option.type = "button"; option.id = `${list.id}-${position}`;
              option.setAttribute("role", "option"); option.setAttribute("aria-selected", "false");
              const copy = el("span"); copy.append(el("strong", "", item.titre), el("small", "", `${item.annee || "Année inconnue"} · Film`));
              option.append(poster(item.poster_url, item.titre), copy);
              option.addEventListener("pointerdown", event => event.preventDefault());
              option.addEventListener("click", () => chooseSeed(index, item)); list.append(option);
            });
            list.hidden = !items.length; input.setAttribute("aria-expanded", String(items.length > 0));
            note.textContent = payload.approximate && items.length ? "Tu pensais peut-être à l’un de ces films ?" : items.length ? "Choisis le film dans les résultats." : payload.items.length ? "Ce film est déjà choisi. Essaie un autre coup de cœur." : "Aucun film disponible. Essaie un autre titre ou une autre orthographe.";
          } catch (error) {
            if (error.name !== "AbortError" && serial === searchSerials[index]) note.textContent = "Recherche indisponible. Vérifie le serveur puis réessaie.";
          }
        }
        input.addEventListener("input", () => {
          clearTimeout(timer); searches[index]?.abort(); searchSerials[index]++; closeSearch(index);
          timer = setTimeout(search, 180);
        });
        input.addEventListener("keydown", event => {
          if (["ArrowDown", "ArrowUp"].includes(event.key) && items.length && !list.hidden) { event.preventDefault(); activate(active + (event.key === "ArrowDown" ? 1 : -1)); }
          if (event.key === "Enter") { event.preventDefault(); if (!list.hidden && items.length) chooseSeed(index, items[active >= 0 ? active : 0]); else { clearTimeout(timer); search(); } }
          if (event.key === "Escape") closeSearch(index);
        });
        slot.append(label, input, list, note);
      }
      $("seed-slots").append(slot);
    });
    updateSubmit();
  }

  function renderResults() {
    $("taste-result-cards").replaceChildren();
    $("taste-results").hidden = !response;
    if (!response) return;
    response.items.forEach((item, index) => {
      const card = el("button", "result-card taste-result"); card.type = "button"; card.dataset.titleId = item.id; card.setAttribute("aria-label", `Voir ${item.titre}`);
      const visual = el("span", "poster"); visual.append(poster(item.poster_url, item.titre), el("span", "result-rank", String(index + 1)));
      if (item.note != null) visual.append(el("span", "result-rating", `★ ${item.note.toFixed(1)}`));
      card.append(visual, el("span", "result-title", item.titre), el("span", "result-meta", [item.annee, "Film"].filter(Boolean).join(" · ")),
        el("span", "taste-affinity", `Proximité de contenu : ${Math.round(item.similarity * 100)} %`));
      item.reasons.slice(0, 2).forEach(reason => card.append(el("span", "taste-reason", reason)));
      card.addEventListener("click", () => openDetail(item.id)); $("taste-result-cards").append(card);
    });
    const count = response.items.length;
    $("taste-status").textContent = count ? `${count} film${count > 1 ? "s" : ""} à découvrir.${response.notice ? " " + response.notice : ""}` : "Aucun film avec suffisamment de votes et des genres communs. Change un de tes films pour élargir la recherche.";
  }

  async function recommend() {
    if (!seeds.every(Boolean)) return;
    const serial = ++recommendationSerial;
    recommendController?.abort(); recommendController = new AbortController(); recommendBusy = true;
    $("taste-error").hidden = true; $("taste-status").textContent = "On rapproche tes trois univers…";
    $("taste-results").setAttribute("aria-busy", "true"); updateSubmit();
    try {
      const result = await fetch("/api/recommend", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title_ids: seeds.map(seed => seed.id) }), signal: recommendController.signal });
      const payload = await result.json();
      if (serial !== recommendationSerial) return;
      if (!result.ok) throw new Error(payload.error || "Impossible de préparer les recommandations.");
      response = payload; seeds = payload.seeds; renderSlots(); renderResults(); save();
    } catch (error) {
      if (error.name !== "AbortError" && serial === recommendationSerial) {
        $("taste-error").hidden = false; $("taste-error").textContent = error.message === "Failed to fetch" ? "Le serveur ne répond plus. Relance-le, puis réessaie." : error.message;
        $("taste-status").textContent = "";
      }
    } finally {
      if (serial === recommendationSerial) { recommendBusy = false; $("taste-results").setAttribute("aria-busy", "false"); updateSubmit(); }
    }
  }

  const modes = window.MauveModes = { current: "home" };
  function setMode(mode, updateHash = true) {
    if (!["home", "explore", "taste", "image", "mood"].includes(mode)) mode = "home";
    modes.current = mode; document.body.dataset.mode = mode;
    $("home-view").hidden = mode !== "home"; $("explore-view").hidden = mode !== "explore"; $("taste-view").hidden = mode !== "taste";
    $("image-view").hidden = mode !== "image"; $("mood-view").hidden = mode !== "mood";
    $("mode-switch").hidden = mode === "home"; $("mode-switch").dataset.active = mode;
    $("restart").hidden = mode === "home";
    document.querySelectorAll("#mode-switch button").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.mode === mode)));
    document.title = `MovieCard — ${{ taste: "Mes goûts", explore: "Explorer", image: "Image", mood: "Humeur" }[mode] || "Trouve ta prochaine histoire"}`;
    if (updateHash) {
      const hash = { explore: "#explorer", taste: "#mes-gouts", image: "#image", mood: "#humeur" }[mode] || "";
      if (location.hash !== hash) window.history.pushState(null, "", location.pathname + location.search + hash);
    }
    if (mode !== "taste") searches.forEach((controller, index) => { controller?.abort(); searchSerials[index]++; closeSearch(index); });
    window.dispatchEvent(new CustomEvent("mauve:mode-change", { detail: mode }));
  }
  const readLocation = () => setMode(({ "#explorer": "explore", "#mes-gouts": "taste", "#image": "image", "#humeur": "mood" })[location.hash] || "home", false);
  document.querySelectorAll("[data-mode]").forEach(button => { if (button.tagName === "BUTTON") button.addEventListener("click", () => setMode(button.dataset.mode)); });
  document.querySelector(".brand").addEventListener("click", event => { event.preventDefault(); setMode("home"); });
  window.addEventListener("hashchange", readLocation); window.addEventListener("popstate", readLocation);
  window.addEventListener("mauve:taste-reset", () => { invalidate(); seeds = [null, null, null]; save(); renderSlots(); });
  document.addEventListener("click", event => { if (!event.target.closest?.(".seed-slot")) seeds.forEach((_, index) => closeSearch(index)); });
  $("taste-form").addEventListener("submit", event => { event.preventDefault(); recommend(); });
  renderSlots(); readLocation();
  if (restoreResults) recommend();
})();
