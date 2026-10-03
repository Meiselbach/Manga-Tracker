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

  // ---- Offline mode ---------------------------------------------------------------------------
  const loggedIn = document.body.dataset.auth === "1";
  const banner = document.getElementById("offline-banner");

  function showConnection() {
    if (banner) banner.hidden = navigator.onLine;
    document.documentElement.classList.toggle("is-offline", !navigator.onLine);
  }
  window.addEventListener("online", showConnection);
  window.addEventListener("offline", showConnection);
  showConnection();

  // Offline the saved pages are read-only: don't let a click pretend to save something.
  document.addEventListener("submit", (e) => {
    if (!navigator.onLine) {
      e.preventDefault();
      alert("Sin conexión: los cambios no se pueden guardar ahora.");
    }
  }, true);
  document.addEventListener("htmx:beforeRequest", (e) => {
    if (!navigator.onLine) e.preventDefault();
  });

  async function saveForOffline(force) {
    const reg = await navigator.serviceWorker.ready;
    const last = Number(localStorage.getItem("offline-saved-at") || 0);
    if (!force && Date.now() - last < 24 * 3600 * 1000) return;
    const res = await fetch("/offline/urls.json", { credentials: "same-origin" });
    const { urls } = await res.json();
    if (urls.length && reg.active) {
      reg.active.postMessage({ type: "save-for-offline", urls });
      localStorage.setItem("offline-saved-at", String(Date.now()));
    }
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => {
      if (loggedIn && navigator.onLine) {
        // Refresh the offline copy of your collection at most once a day, when the browser is idle.
        (window.requestIdleCallback || setTimeout)(() => saveForOffline(false).catch(() => {}), 3000);
      }
    }).catch(() => {});

    navigator.serviceWorker.addEventListener("message", (e) => {
      if (e.data && e.data.type === "offline-saved") {
        document.querySelectorAll("[data-offline-status]").forEach((el) => {
          el.textContent = `✓ ${e.data.saved} páginas guardadas en este dispositivo`;
        });
      }
    });

    document.addEventListener("click", (e) => {
      if (e.target.closest("[data-save-offline]")) {
        try { localStorage.removeItem("offline-saved-at"); } catch (_) {}
        document.querySelectorAll("[data-offline-status]").forEach((el) => { el.textContent = "Guardando…"; });
        saveForOffline(true).catch(() => {});
      }
    });

    // Logging out forgets the saved copy, in case the device is shared.
    document.addEventListener("submit", (e) => {
      if (e.target.matches("[data-logout]") && navigator.serviceWorker.controller) {
        navigator.serviceWorker.controller.postMessage({ type: "logout" });
        try { localStorage.removeItem("offline-saved-at"); } catch (_) {}
      }
    });
  }
})();
