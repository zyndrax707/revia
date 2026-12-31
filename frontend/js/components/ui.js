/** Composants UI réutilisables, formatters et modales personnalisées. */

import { icon } from "./icons.js";

export function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export const EXERCISE_LABELS = {
  flashcard: "Flashcard",
  qcm: "QCM",
  true_false: "Vrai ou Faux",
  open: "Question ouverte",
  definition: "Définition",
  chronology: "Dates & chronologie",
};

export const DIFFICULTY_LABELS = {
  facile: "Facile",
  moyen: "Moyen",
  difficile: "Difficile",
  mixte: "Mixte",
};

export function formatDuration(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(rem).padStart(2, "0")}s`;
  return `${rem}s`;
}

export function formatClock(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (h > 0) {
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

export function formatDate(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function showToast(message, type = "info", durationMs = 3600) {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  const toastIcon =
    type === "success"
      ? `<span style="color:var(--success);display:inline-flex;">${icon("checkCircle", 16)}</span>`
      : type === "error"
      ? `<span style="color:var(--danger);display:inline-flex;">${icon("alertCircle", 16)}</span>`
      : type === "warning"
      ? `<span style="color:var(--warning);display:inline-flex;">${icon("alertCircle", 16)}</span>`
      : `<span style="color:var(--accent);display:inline-flex;">${icon("sparkles", 15)}</span>`;
  el.innerHTML = `${toastIcon}<span>${esc(message)}</span>`;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateY(4px)";
    el.style.transition = "all 160ms ease";
    setTimeout(() => el.remove(), 170);
  }, durationMs);
}

export function closeModal() {
  const root = document.getElementById("modal-root");
  if (!root) return;
  root.classList.add("hidden");
  root.innerHTML = "";
}

export function openModal({ title, bodyHtml, wide = false, onMount = null }) {
  const root = document.getElementById("modal-root");
  if (!root) return;
  root.innerHTML = `
    <div class="modal-box ${wide ? "wide" : ""}">
      <div class="modal-header">
        <h3 class="modal-title">${esc(title)}</h3>
        <button class="icon-btn" id="modal-close-x" aria-label="Fermer">${icon("x", 16)}</button>
      </div>
      <div class="modal-body">${bodyHtml}</div>
    </div>
  `;
  root.classList.remove("hidden");
  root.querySelector("#modal-close-x")?.addEventListener("click", closeModal);
  root.onclick = (e) => {
    if (e.target === root) closeModal();
  };
  if (onMount) onMount(root);
}

export function confirmModal({
  title,
  message,
  confirmLabel = "Confirmer",
  danger = false,
}) {
  return new Promise((resolve) => {
    openModal({
      title,
      bodyHtml: `
        <p style="margin:0;color:var(--text-secondary);">${esc(message)}</p>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="confirm-cancel">Annuler</button>
          <button class="btn ${danger ? "btn-danger-soft" : "btn-primary"}" id="confirm-ok">${esc(confirmLabel)}</button>
        </div>
      `,
      onMount: (root) => {
        root.querySelector("#confirm-cancel")?.addEventListener("click", () => {
          closeModal();
          resolve(false);
        });
        root.querySelector("#confirm-ok")?.addEventListener("click", () => {
          closeModal();
          resolve(true);
        });
      },
    });
  });
}

export function promptModal({
  title,
  label,
  initialValue = "",
  placeholder = "",
  confirmLabel = "Enregistrer",
}) {
  return new Promise((resolve) => {
    openModal({
      title,
      bodyHtml: `
        <div class="form-group">
          <label class="form-label" for="prompt-input">${esc(label)}</label>
          <input id="prompt-input" class="input" type="text" value="${esc(initialValue)}" placeholder="${esc(placeholder)}" />
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="prompt-cancel">Annuler</button>
          <button class="btn btn-primary" id="prompt-ok">${esc(confirmLabel)}</button>
        </div>
      `,
      onMount: (root) => {
        const input = root.querySelector("#prompt-input");
        setTimeout(() => {
          input?.focus();
          input?.select();
        }, 30);
        const submit = () => {
          const val = (input?.value || "").trim();
          if (!val) {
            input?.focus();
            return;
          }
          closeModal();
          resolve(val);
        };
        root.querySelector("#prompt-cancel")?.addEventListener("click", () => {
          closeModal();
          resolve(null);
        });
        root.querySelector("#prompt-ok")?.addEventListener("click", submit);
        input?.addEventListener("keydown", (e) => {
          if (e.key === "Enter") submit();
        });
      },
    });
  });
}
