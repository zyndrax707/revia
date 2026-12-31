/** Orchestrateur SPA StudyAI — Navigation, synchronisation Ollama & état global. */

import { api } from "./api.js";
import { showToast } from "./components/ui.js";
import { renderHomeView } from "./views/home.js";
import { renderCoursesView } from "./views/courses.js";
import { renderStudyView } from "./views/study.js";
import { renderStatsView } from "./views/stats.js";
import { renderSettingsView } from "./views/settings.js";

const mainEl = document.getElementById("main-content");
const sidebarEl = document.getElementById("sidebar");
const backdropEl = document.getElementById("sidebar-backdrop");
const mobileMenuBtn = document.getElementById("mobile-menu-btn");

let currentRoute = "home";
let currentCleanup = null;

const state = {
  pendingImport: null,
  ollama: null,
};

function closeMobileSidebar() {
  sidebarEl?.classList.remove("open");
  backdropEl?.classList.remove("open");
}

mobileMenuBtn?.addEventListener("click", () => {
  sidebarEl?.classList.toggle("open");
  backdropEl?.classList.toggle("open");
});
backdropEl?.addEventListener("click", closeMobileSidebar);

function updateOllamaBadge(ollama) {
  state.ollama = ollama;
  const dot = document.getElementById("sidebar-ollama-dot");
  const mobileDot = document.getElementById("mobile-ollama-dot");
  const label = document.getElementById("sidebar-ollama-label");
  const model = document.getElementById("sidebar-ollama-model");

  let cls = "err";
  let labelText = "Ollama hors ligne";
  let modelText = "Configurer";

  if (ollama?.running && ollama?.model_available) {
    cls = "ok";
    labelText = "Ollama prêt (local)";
    modelText = ollama.effective_model || "Modèle actif";
  } else if (ollama?.running) {
    cls = "warn";
    labelText = "Modèle indisponible";
    modelText = ollama.configured_model || "Aucun modèle";
  } else if (ollama?.installed) {
    cls = "warn";
    labelText = "Ollama arrêté";
    modelText = "Cliquer pour lancer";
  }

  for (const d of [dot, mobileDot]) {
    if (!d) continue;
    d.classList.remove("ok", "warn", "err");
    d.classList.add(cls);
  }
  if (label) label.textContent = labelText;
  if (model) model.textContent = modelText;
}

async function refreshSidebarBadges() {
  try {
    const active = await api.getActiveSessions();
    const count = (active.sessions || []).length;
    const badge = document.getElementById("nav-active-badge");
    if (badge) {
      if (count > 0) {
        badge.textContent = String(count);
        badge.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
      }
    }
  } catch {
    // Ignore
  }
}

function setActiveNav(route) {
  document.querySelectorAll(".nav-item[data-route]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.route === route);
  });
}

async function navigate(route, params = {}) {
  closeMobileSidebar();
  if (currentCleanup) {
    try {
      currentCleanup();
    } catch {
      // Ignore cleanup errors
    }
    currentCleanup = null;
  }

  currentRoute = route;
  setActiveNav(route);

  const ctx = {
    state,
    navigate,
    startStudy,
    updateOllamaBadge,
    refreshSidebarBadges,
    setViewCleanup: (fn) => {
      currentCleanup = fn;
    },
  };

  if (route === "home") await renderHomeView(mainEl, ctx);
  else if (route === "courses") await renderCoursesView(mainEl, ctx, params);
  else if (route === "study") await renderStudyView(mainEl, ctx, params);
  else if (route === "stats") await renderStatsView(mainEl, ctx);
  else if (route === "settings") await renderSettingsView(mainEl, ctx);
}

async function startStudy(deckId, mode = "full") {
  try {
    const session = await api.startSession({ deck_id: deckId, mode });
    await refreshSidebarBadges();
    await navigate("study", { session });
  } catch (err) {
    showToast(err.message || "Impossible de démarrer la session.", "error", 4500);
  }
}

document.querySelectorAll(".nav-item[data-route]").forEach((btn) => {
  btn.addEventListener("click", () => navigate(btn.dataset.route));
});

document.getElementById("sidebar-ollama-pill")?.addEventListener("click", () => {
  navigate("settings");
});

async function bootstrap() {
  api
    .checkOllama()
    .then(updateOllamaBadge)
    .catch(() => updateOllamaBadge(null));
  refreshSidebarBadges();
  await navigate("home");
}

bootstrap();
