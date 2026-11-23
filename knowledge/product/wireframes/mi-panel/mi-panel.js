/* Mi panel wireframes, rev a: the viewer. Builds the app shell from one nav config, switches light/dark and
   grid/slides, and makes the native controls work. It never computes product figures: every number is PLACEHOLDER
   text written in the HTML. No network, opens from file://. */
(function () {
  "use strict";

  // ---------------------------------------------------------------- icon sprite (functional glyphs, never text)
  const P = {
    pin: '<path d="M9.5 2.5l4 4-2.5 1-2.5 2.5.5 3-1 1L5 11 2.5 13.5M5 11L2 8l1-1 3 .5L8.5 5l1-2.5z"/>',
    check: '<path d="M3 8.5l3 3 7-7"/>',
    dots: '<circle cx="3.5" cy="8" r="1" fill="currentColor" stroke="none"/><circle cx="8" cy="8" r="1" fill="currentColor" stroke="none"/><circle cx="12.5" cy="8" r="1" fill="currentColor" stroke="none"/>',
    bubble: '<path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z"/>',
    lens: '<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>',
    info: '<circle cx="8" cy="8" r="5.5"/><path d="M8 7.5v3.5M8 5.2v.1"/>',
    up: '<path d="M8 13V3M4 7l4-4 4 4"/>',
    down: '<path d="M8 3v10M4 9l4 4 4-4"/>',
    trash: '<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.5 8.5h6l.5-8.5"/>',
    edit: '<path d="M10.5 2.5l3 3L6 13H3v-3z"/>',
    bell: '<path d="M4 11V7a4 4 0 018 0v4l1 1.5H3zM6.5 13.5a1.5 1.5 0 003 0"/>',
    chev: '<path d="M6 3.5L10.5 8 6 12.5"/>',
    chevd: '<path d="M3.5 6L8 10.5 12.5 6"/>',
    arrow: '<path d="M3 8h10M9 4l4 4-4 4"/>',
    sun: '<circle cx="8" cy="8" r="3"/><path d="M8 1.5v1.5M8 13v1.5M1.5 8H3M13 8h1.5M3.4 3.4l1 1M11.6 11.6l1 1M3.4 12.6l1-1M11.6 4.4l1-1"/>',
    moon: '<path d="M13 9.5A5.5 5.5 0 016.5 3 5.5 5.5 0 1013 9.5z"/>',
    send: '<path d="M8 13V3M4 7l4-4 4 4"/>',
    undo: '<path d="M5 6H10a3 3 0 010 6H7M5 6l2.5-2.5M5 6l2.5 2.5"/>',
    prev: '<path d="M10 3.5L5.5 8l4.5 4.5"/>',
    close: '<path d="M4 4l8 8M12 4l-8 8"/>',
  };
  const sprite = '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">' +
    Object.entries(P).map(([k, v]) => `<symbol id="i-${k}" viewBox="0 0 16 16">${v}</symbol>`).join("") + "</svg>";
  document.body.insertAdjacentHTML("afterbegin", sprite);
  const ic = (n, c = "") => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
  window.ic = ic;

  // ---------------------------------------------------------------- one nav config (mirrors AppShell.tsx + P-01)
  const NAV = [
    ["Panel", [["mipanel", "Mi panel", "mi-panel.html"], ["resumen", "Resumen", "lens-anadir.html"], ["alertas", "Alertas", null]]],
    ["Agentes", [["consulta", "Consulta", "consulta-anadir.html"], ["diag", "Diagnóstico · reglas", null], ["fases", "Próximas fases (5)", null]]],
    ["Datos", [["carga", "Carga", null], ["calidad", "Calidad del dato", null], ["explorador", "Explorador", null], ["missing", "Missing Rev", null], ["recon", "Reconciliación", null]]],
  ];
  const navLink = (id, label, href, active, mk) => {
    const cur = id === active ? ' aria-current="page"' : "";
    const h = href ? `href="${href}"` : 'href="#" data-nolink';
    const glyph = id === "fases" ? ic("chev", "s12") : "";
    const m = id === "mipanel" && mk ? `<i class="mk">${mk}</i>` : "";
    return `<a class="nav" ${h}${cur}>${glyph}${label}${m}</a>`;
  };
  const side = (active, mk) => `<nav class="side" aria-label="Navegación principal">` +
    NAV.map(([g, items]) => `<p class="eyebrow">${g}</p>` + items.map((x) => navLink(x[0], x[1], x[2], active, mk)).join("")).join("") + "</nav>";
  const topbar = (user) => `<header class="top">
      <button type="button" class="menubtn" data-act="navtoggle" aria-expanded="false">Menú</button>
      <a class="brand" href="index.html" aria-label="SPP Monitor · inicio"><span class="dot" aria-hidden="true"></span>SPP Monitor</a>
      <span class="vr" aria-hidden="true"></span><span class="ctx">Centro de Gobierno Agéntico</span>
      <div class="right"><button type="button" class="iconbtn" aria-label="Avisos" data-nolink>${ic("bell", "s20")}</button>
      <span class="user"><span class="avatar" aria-hidden="true">${user.slice(0, 2).toUpperCase()}</span><span class="nm">${user}</span></span></div></header>`;
  const FOOT = '<footer class="foot">SPP Products · Modelo de Gobierno Agéntico · Fase 1 · datos locales, no salen del portátil</footer>';
  const PH = '<div class="ph">PLACEHOLDER · cifras, clientes («Cliente A»…) y códigos de bloque inventados para este wireframe; no son del cierre real.</div>';

  document.querySelectorAll(".frame").forEach((f) => {
    const t = f.dataset.tpl && document.getElementById(f.dataset.tpl);
    if (t) f.innerHTML = t.innerHTML;
    const kind = f.dataset.shell;
    if (!kind) return;
    const content = f.innerHTML;
    const chat = kind === "chat";
    f.innerHTML = `<div class="app">${topbar(f.dataset.user || "lider.cg")}<div class="body">${side(f.dataset.active, f.dataset.navmk)}` +
      `<main class="main"${chat ? ' style="padding:0;display:flex;min-height:0"' : ""}>${chat ? content : `<div class="wrap">${content}</div>`}</main>` +
      `<div class="scrim" data-act="navtoggle"></div></div>${chat ? "" : FOOT}${PH}</div>`;
    if (chat && f.classList.contains("w1440")) f.querySelector(".body").style.height = "960px";
    if (f.dataset.pins) f._pins = new Set(f.dataset.pins.split(","));
    if (f.dataset.pinned) f.querySelectorAll(".pinbox:not(.fixed)").forEach((b) => {
      b.classList.add("pinned");
      const w = b.querySelector(".what"); if (w) w.textContent = f.dataset.pinned;
    });
  });
  requestAnimationFrame(() => document.querySelectorAll(".frame[data-scrollend] .scroller").forEach((s) => (s.scrollTop = s.scrollHeight)));
  document.querySelectorAll("[data-ic]").forEach((el) => el.insertAdjacentHTML("afterbegin", ic(el.dataset.ic, el.dataset.icc || "")));

  // ---------------------------------------------------------------- board bar: back link, view tabs, theme
  const isIndex = document.body.classList.contains("is-index");
  const bar = document.createElement("div");
  bar.className = "bar";
  bar.innerHTML = `${isIndex ? "" : '<a class="back" href="index.html">← Índice</a>'}<h1>${document.title}</h1><span class="sp"></span>` +
    (isIndex ? "" : '<div class="vtabs" role="tablist" aria-label="Vista"><button role="tab" aria-selected="true" data-view="grid">Cuadrícula</button><button role="tab" aria-selected="false" data-view="slides">Diapositivas</button></div>') +
    '<button type="button" class="themebtn" data-act="theme" aria-label="Cambiar tema claro u oscuro"><span class="knob"></span><span class="lbl"></span></button>';
  document.body.insertBefore(bar, document.body.children[1]);
  const root = document.documentElement;
  const setTheme = (t) => {
    root.dataset.theme = t;
    try { localStorage.setItem("mp-theme", t); } catch (e) { /* file:// without storage */ }
    bar.querySelector(".knob").innerHTML = ic(t === "dark" ? "moon" : "sun", "s12");
    bar.querySelector(".lbl").textContent = t === "dark" ? "Oscuro (propuesta)" : "Claro";
  };
  let saved = "light";
  try { saved = localStorage.getItem("mp-theme") || "light"; } catch (e) { /* ignore */ }
  setTheme(saved);

  // ---------------------------------------------------------------- fit frames (grid) and slideshow
  const W = (f) => (f.classList.contains("w390") ? 390 : 1440);
  function fitGrid() {
    document.querySelectorAll(".art .frame").forEach((f) => {
      const avail = f.closest(".frames").clientWidth;
      f.style.zoom = Math.min(1, avail / W(f));
    });
  }
  window.addEventListener("resize", () => (document.body.classList.contains("slides") ? fitSlide() : fitGrid()));
  fitGrid();

  let slides = [], cur = 0, stage = null, ph = null;
  function buildStage() {
    stage = document.createElement("div");
    stage.className = "stage";
    stage.innerHTML = '<div class="slot"></div><div class="rail"></div>';
    document.body.appendChild(stage);
  }
  function restore() {
    const f = slides[cur];
    if (f && ph) { ph.parentNode.insertBefore(f, ph); ph.remove(); ph = null; }
  }
  function show(i) {
    restore();
    cur = (i + slides.length) % slides.length;
    const f = slides[cur], art = f.closest(".art");
    ph = document.createComment("slot");
    f.parentNode.insertBefore(ph, f);
    const slot = stage.querySelector(".slot");
    slot.innerHTML = "";
    const plate = art.querySelector(".plate").cloneNode(true);
    plate.querySelectorAll(".statesw").forEach((x) => x.remove());
    plate.insertAdjacentHTML("beforeend", `<span>${W(f)} px</span>`);
    slot.appendChild(plate);
    slot.appendChild(f);
    slot.insertAdjacentHTML("beforeend", `<div class="pager"><button type="button" data-act="prev" aria-label="Anterior">${ic("prev")}</button><span>${cur + 1} / ${slides.length}</span><button type="button" data-act="next" aria-label="Siguiente">${ic("chev")}</button><span>← → para navegar · Esc vuelve a la cuadrícula</span></div>`);
    stage.querySelector(".rail").innerHTML = "";
    stage.querySelector(".rail").appendChild(art.querySelector(".notes").cloneNode(true));
    fitSlide();
  }
  function fitSlide() {
    const f = slides[cur];
    if (!f) return;
    const slot = stage.querySelector(".slot");
    f.style.zoom = 1;
    const h = f.getBoundingClientRect().height;
    const used = slot.querySelector(".plate").offsetHeight + slot.querySelector(".pager").offsetHeight + 24;
    f.style.zoom = Math.min(1, slot.clientWidth / W(f), (slot.clientHeight - used) / h);
  }
  function setView(v) {
    bar.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === v)));
    if (v === "slides") {
      if (!stage) buildStage();
      slides = [...document.querySelectorAll(".art .frame")];
      document.body.classList.add("slides");
      show(0);
    } else {
      restore();
      document.body.classList.remove("slides");
      fitGrid();
    }
  }

  // ---------------------------------------------------------------- interactions (delegated, so moved frames keep working)
  const frameOf = (el) => el.closest(".frame");
  const say = (f, msg) => { const l = f && f.querySelector(".live"); if (l) l.textContent = msg; };
  const closeMenus = (except) => document.querySelectorAll(".has-menu.open").forEach((m) => {
    if (m !== except) { m.classList.remove("open"); const b = m.querySelector("[aria-expanded]"); if (b) b.setAttribute("aria-expanded", "false"); }
  });
  function bounds(list) {
    const items = [...list.querySelectorAll(":scope > .pcard")];
    items.forEach((c, i) => {
      const up = c.querySelector('[data-act="up"]'), dn = c.querySelector('[data-act="down"]');
      if (up) up.disabled = i === 0;
      if (dn) dn.disabled = i === items.length - 1;
    });
    const f = frameOf(list), n = f.querySelector(".count");
    if (n) n.textContent = `${items.length} de 50 tarjetas`;
    return items;
  }
  document.querySelectorAll(".cards").forEach(bounds);
  const titleOf = (card) => card.querySelector(".pc-title").textContent.trim();

  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-act], [data-view], [data-nolink], .seg [role=radio]");
    if (!a) { closeMenus(); return; }
    const f = frameOf(a);
    if (a.dataset.view) return setView(a.dataset.view);
    if (a.hasAttribute("data-nolink")) { e.preventDefault(); say(f, "Esa pantalla queda fuera de este wireframe."); return; }
    if (a.matches(".seg [role=radio]")) return pickSeg(a, f);
    const act = a.dataset.act, card = a.closest(".pcard"), box = a.closest(".pinbox");
    switch (act) {
      case "theme": return setTheme(root.dataset.theme === "dark" ? "light" : "dark");
      case "prev": return show(cur - 1);
      case "next": return show(cur + 1);
      case "navtoggle": { const o = f.classList.toggle("nav-open"); f.querySelector(".menubtn").setAttribute("aria-expanded", String(o)); return; }
      case "state": {
        const art = a.closest(".art");
        art.querySelectorAll("[data-act=state]").forEach((b) => b.setAttribute("aria-pressed", String(b === a)));
        art.querySelectorAll(".frame").forEach((fr) => fr.classList.toggle("state-loading", a.dataset.state === "loading"));
        if (stage && slides[cur]) slides[cur].classList.toggle("state-loading", a.dataset.state === "loading");
        return;
      }
      case "menu": {
        const m = a.closest(".has-menu"), open = !m.classList.contains("open");
        closeMenus(m); m.classList.toggle("open", open); a.setAttribute("aria-expanded", String(open));
        if (open) { const first = m.querySelector(".menu button:not(:disabled)"); if (first) first.focus(); }
        return;
      }
      case "pin": {
        if (a.dataset.multi) { const m = a.closest(".has-menu"), o = !m.classList.contains("open"); closeMenus(m); m.classList.toggle("open", o); a.setAttribute("aria-expanded", String(o)); return; }
        return pinIt(box, a.dataset.what);
      }
      case "pin-fmt": closeMenus(); return pinIt(box, a.dataset.what);
      case "pin-lens": {
        const k = currentBlock(f); f._pins = f._pins || new Set(); f._pins.add(k);
        return pinIt(box, `Lente Responsable · ${k}`);
      }
      case "pin-undo": {
        box.classList.remove("pinned");
        if (f._pins) f._pins.delete(currentBlock(f));
        const b = box.querySelector("button.pin-idle, .pin-idle button"); if (b) b.focus();
        say(f, "Quitada de Mi panel.");
        return;
      }
      case "rename": {
        closeMenus(); card.classList.add("renaming");
        const inp = card.querySelector(".rename input"); inp.value = titleOf(card); inp.focus(); inp.select(); return;
      }
      case "rename-save": return saveName(card);
      case "rename-cancel": card.classList.remove("renaming"); return;
      case "up": case "down": {
        closeMenus();
        const list = card.parentElement;
        if (act === "up" && card.previousElementSibling) list.insertBefore(card, card.previousElementSibling);
        if (act === "down" && card.nextElementSibling) list.insertBefore(card.nextElementSibling, card);
        const items = bounds(list);
        say(f, `«${titleOf(card)}» movida a la posición ${items.indexOf(card) + 1} de ${items.length}.`);
        card.querySelector('[data-act="menu"]').focus();
        return;
      }
      case "del": closeMenus(); card.classList.add("confirming"); card.querySelector('[data-act="del-ok"]').focus(); return;
      case "del-cancel": card.classList.remove("confirming"); return;
      case "del-ok": {
        const list = card.parentElement, t = titleOf(card); card.remove();
        const items = bounds(list);
        say(f, `«${t}» quitada de tu panel. ${items.length === 1 ? "Queda 1 tarjeta" : `Quedan ${items.length} tarjetas`}.`);
        return;
      }
      default: return;
    }
  });

  function pinIt(box, what) {
    box.classList.add("pinned");
    const w = box.querySelector(".what"); if (w) w.textContent = what || "";
    const done = box.querySelector(".pin-done"); if (done) done.focus();
  }
  function saveName(card) {
    const v = card.querySelector(".rename input").value.trim();
    if (v) card.querySelector(".pc-title").textContent = v.slice(0, 120);
    card.classList.remove("renaming");
    say(frameOf(card), v ? `Nombre cambiado a «${v.slice(0, 120)}».` : "El nombre no puede quedar vacío: se mantiene el anterior.");
  }
  // the lens definition = its filters: block + period (any change is another card)
  function currentBlock(f) {
    const val = (k) => { const on = f.querySelector(`.seg[data-key="${k}"] [aria-checked="true"]`); return on ? on.textContent.trim() : ""; };
    const p = val("period");
    return `Responsable = ${val("block")}${p && p !== "Todos" ? ` · Periodo = ${p}` : ""}`;
  }
  function pickSeg(btn, f) {
    const seg = btn.closest(".seg");
    seg.querySelectorAll("[role=radio]").forEach((b) => { b.setAttribute("aria-checked", String(b === btn)); b.tabIndex = b === btn ? 0 : -1; });
    if (seg.dataset.key === "block") f.querySelectorAll(".blk").forEach((s) => (s.textContent = btn.textContent.trim()));
    if (seg.dataset.key === "block" || seg.dataset.key === "period") {
      const k = currentBlock(f), box = f.querySelector(".pinbox");
      if (box) {
        const pinned = !!(f._pins && f._pins.has(k));
        box.classList.toggle("pinned", pinned);
        const w = box.querySelector(".what"); if (w) w.textContent = `Lente Responsable · ${k}`;
        say(f, pinned ? `Esta vista (${k}) ya está en tu panel.` : `Vista ${k}: todavía no está en tu panel.`);
      }
    }
  }

  document.addEventListener("keydown", (e) => {
    const t = e.target;
    if (t.matches && t.matches(".rename input")) {
      if (e.key === "Enter") { e.preventDefault(); saveName(t.closest(".pcard")); }
      if (e.key === "Escape") { t.closest(".pcard").classList.remove("renaming"); }
      return;
    }
    if (e.key === "Escape" && document.querySelector(".has-menu.open")) { closeMenus(); return; }
    if (!document.body.classList.contains("slides") || /INPUT|TEXTAREA|SELECT/.test(t.tagName)) return;
    if (e.key === "ArrowRight" || e.key === "PageDown") { e.preventDefault(); show(cur + 1); }
    if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); show(cur - 1); }
    if (e.key === "Escape") setView("grid");
  });
})();
