(function () {
  "use strict";
  const { el, poster, openDetail } = window.MauveUI;
  const form = document.getElementById("header-search");
  const input = document.getElementById("program-search");
  const panel = document.getElementById("program-search-panel");
  const list = document.getElementById("program-suggestions");
  const status = document.getElementById("program-search-status");
  let timer, controller, serial = 0, items = [], active = -1;

  function close() {
    clearTimeout(timer); controller?.abort(); serial++;
    panel.hidden = true; list.replaceChildren(); items = []; active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    list.setAttribute("aria-busy", "false");
  }
  function show(message) {
    panel.hidden = false; status.textContent = message;
    input.setAttribute("aria-expanded", "true");
  }
  function activate(position) {
    if (!items.length) return;
    active = (position + items.length) % items.length;
    [...list.children].forEach((option, index) => {
      option.classList.toggle("is-active", index === active);
      option.setAttribute("aria-selected", String(index === active));
    });
    input.setAttribute("aria-activedescendant", list.children[active].id);
    list.children[active].scrollIntoView({ block: "nearest" });
  }
  function choose(index) {
    const item = items[index];
    if (!item) return;
    close(); input.focus(); openDetail(item.id);
  }
  async function search() {
    close();
    const query = input.value.trim(), requestSerial = serial;
    if (query.length < 2) { show("Écris au moins deux caractères."); return; }
    controller = new AbortController();
    show("Recherche…"); list.setAttribute("aria-busy", "true");
    try {
      const result = await fetch(`/api/search?scope=all&q=${encodeURIComponent(query)}`, { signal: controller.signal });
      const payload = await result.json();
      if (requestSerial !== serial) return;
      if (!result.ok) throw new Error(payload.error || "Recherche indisponible.");
      items = payload.items;
      items.forEach((item, index) => {
        const option = el("div", "program-suggestion");
        option.id = `program-option-${index}`; option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        const copy = el("span");
        copy.append(el("strong", "", item.titre), el("small", "", `${item.annee || "Année inconnue"} · ${item.type === "serie" ? "Série" : "Film"}`));
        option.append(poster(item.poster_url, item.titre), copy);
        option.addEventListener("pointerdown", event => event.preventDefault());
        option.addEventListener("click", () => choose(index));
        list.append(option);
      });
      show(items.length ? `${items.length} programme${items.length > 1 ? "s" : ""}${payload.has_more ? " affichés · Précise le titre pour affiner." : " · Choisis une fiche."}` : "Aucun programme trouvé. Essaie un autre titre ou une autre orthographe.");
    } catch (error) {
      if (error.name !== "AbortError" && requestSerial === serial) show("Recherche indisponible. Réessaie dans un instant.");
    } finally {
      if (requestSerial === serial) list.setAttribute("aria-busy", "false");
    }
  }
  input.addEventListener("input", () => {
    close();
    if (input.value.trim().length < 2) {
      if (input.value) show("Écris au moins deux caractères.");
      return;
    }
    show("Recherche…"); timer = setTimeout(search, 180);
  });
  input.addEventListener("focus", () => { if (panel.hidden && input.value.trim().length >= 2) search(); });
  input.addEventListener("keydown", event => {
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); }
    if (["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      if (items.length) activate(active < 0 ? (event.key === "ArrowDown" ? 0 : items.length - 1) : active + (event.key === "ArrowDown" ? 1 : -1));
      else if (panel.hidden) search();
    }
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!panel.hidden && items.length) choose(active < 0 ? 0 : active);
    else search();
  });
  form.addEventListener("focusout", event => { if (!form.contains(event.relatedTarget)) close(); });
  document.addEventListener("pointerdown", event => { if (!form.contains(event.target)) close(); });
  window.addEventListener("mauve:mode-change", close);
})();
