// MangaShelf — small progressive enhancements on top of server-rendered pages.

(function () {
  const root = document.documentElement;

  // ---- Theme: system → light → dark ------------------------------------------------------
  const order = ["system", "light", "dark"];
  function applyTheme(pref) {
    root.dataset.themePref = pref;
    if (pref === "system") delete root.dataset.theme;
    else root.dataset.theme = pref;
  }
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-theme-toggle]");
    if (!btn) return;
    const next = order[(order.indexOf(root.dataset.themePref || "system") + 1) % order.length];
    try { localStorage.setItem("theme", next); } catch (_) {}
    applyTheme(next);
    btn.setAttribute("title", { system: "Tema: sistema", light: "Tema: claro", dark: "Tema: oscuro" }[next]);
  });

  // ---- Modal driven by htmx ----------------------------------------------------------------
  const modal = () => document.getElementById("modal");
  document.addEventListener("htmx:afterSwap", (e) => {
    if (e.detail.target.id === "modal-body") {
      const m = modal();
      if (!m.open) m.showModal();
      const first = m.querySelector("textarea, input:not([type=hidden]):not([type=checkbox])");
      if (first) first.focus({ preventScroll: true });
    }
  });
  document.body.addEventListener("closeModal", () => modal() && modal().close());
  document.addEventListener("click", (e) => {
    const m = modal();
    if (e.target.closest("[data-close-modal]") || e.target === m) m.close();
  });

  // Little bounce on the tile that just changed.
  document.addEventListener("htmx:afterSettle", (e) => {
    const tile = e.detail.elt.closest?.(".vol-cell")?.querySelector(".vol");
    if (tile) {
      tile.classList.remove("pulse");
      void tile.offsetWidth;
      tile.classList.add("pulse");
    }
  });

  // ---- Toasts ------------------------------------------------------------------------------
  function dismissToasts() {
    document.querySelectorAll(".toast").forEach((t, i) => {
      setTimeout(() => {
        t.classList.add("hide");
        setTimeout(() => t.remove(), 320);
      }, 3800 + i * 400);
    });
  }
  dismissToasts();

  // ---- Close the user menu when clicking elsewhere ----------------------------------------
  document.addEventListener("click", (e) => {
    document.querySelectorAll("details.menu[open]").forEach((d) => {
      if (!d.contains(e.target)) d.removeAttribute("open");
    });
  });

  // ---- Confirm destructive forms -----------------------------------------------------------
  document.addEventListener("submit", (e) => {
    const msg = e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });
})();
