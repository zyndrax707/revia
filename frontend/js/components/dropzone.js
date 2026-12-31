/** Composant réutilisable d'importation par glisser-déposer multi-fichiers. */

import { api } from "../api.js";
import { icon } from "./icons.js";
import { esc, showToast } from "./ui.js";

export function mountDropzone(container, { onExtracted, buttonText = "Sélectionner des fichiers" } = {}) {
  if (!container) return;
  const uid = "dz-" + Math.random().toString(36).slice(2, 8);

  container.innerHTML = `
    <div class="dropzone" id="${uid}-zone" tabindex="0">
      <input type="file" id="${uid}-input" multiple accept=".pdf,.jpg,.jpeg,.png,.webp,.txt,.docx" class="hidden" />
      <div class="dropzone-icon" aria-hidden="true">${icon("upload", 18)}</div>
      <div style="font-weight:600;font-size:14px;color:var(--text-primary);margin-bottom:4px;">
        Glissez-déposez vos supports de cours ici
      </div>
      <div style="color:var(--text-muted);font-size:12.5px;margin-bottom:14px;">
        PDF (natifs et scannés via OCR local), images JPG / PNG / WEBP, DOCX et TXT
      </div>
      <button type="button" class="btn btn-secondary btn-sm" id="${uid}-btn">
        ${icon("plus", 14)}
        <span>${esc(buttonText)}</span>
      </button>
      <div id="${uid}-status" class="hidden" style="margin-top:12px;display:flex;align-items:center;justify-content:center;gap:8px;color:var(--accent);font-size:13px;">
        <span class="spinner spinner-sm"></span>
        <span>Extraction et OCR local en cours...</span>
      </div>
    </div>
  `;

  const zone = container.querySelector(`#${uid}-zone`);
  const input = container.querySelector(`#${uid}-input`);
  const btn = container.querySelector(`#${uid}-btn`);
  const statusEl = container.querySelector(`#${uid}-status`);

  async function processFiles(fileList) {
    if (!fileList || fileList.length === 0) return;
    statusEl.classList.remove("hidden");
    btn.disabled = true;
    try {
      const result = await api.extractFiles(fileList);
      if (result.errors && result.errors.length > 0) {
        for (const err of result.errors) {
          showToast(`${err.filename} : ${err.error}`, "warning", 5000);
        }
      }
      if (result.files && result.files.length > 0) {
        showToast(
          `${result.files.length} fichier(s) extrait(s) localement.`,
          "success"
        );
        if (onExtracted) onExtracted(result);
      }
    } catch (err) {
      showToast(err.message || "Erreur lors de l'extraction.", "error", 5500);
    } finally {
      statusEl.classList.add("hidden");
      btn.disabled = false;
      input.value = "";
    }
  }

  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    input.click();
  });

  zone.addEventListener("click", () => input.click());
  zone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      input.click();
    }
  });

  input.addEventListener("change", () => processFiles(input.files));

  zone.addEventListener("dragover", (e) => {
    e.preventDefault();
    zone.classList.add("dragover");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("dragover");
    processFiles(e.dataTransfer?.files);
  });
}
