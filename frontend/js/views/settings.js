/** Vue Paramètres — Vérification Ollama, choix du modèle, génération et confidentialité locale. */

import { api } from "../api.js";
import { icon } from "../components/icons.js";
import { confirmModal, esc, showToast } from "../components/ui.js";

function formatBytes(bytes) {
  const b = Number(bytes) || 0;
  if (b < 1024) return `${b} o`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} Ko`;
  return `${(b / (1024 * 1024)).toFixed(2)} Mo`;
}

export async function renderSettingsView(container, ctx) {
  container.innerHTML = `<div class="loading-screen"><div class="spinner"></div><p>Vérification de la configuration locale...</p></div>`;

  async function render() {
    try {
      const data = await api.getSettings();
      const s = data.settings;
      const o = data.ollama;
      const models = o.models || [];

      ctx.updateOllamaBadge?.(o);

      let alertClass = "alert-success";
      if (!o.running || !o.installed) alertClass = "alert-danger";
      else if (!o.model_available) alertClass = "alert-warning";

      container.innerHTML = `
        <div class="page-header">
          <div>
            <h1 class="page-title">Paramètres</h1>
            <p class="page-subtitle">Configuration du moteur IA local Ollama, des préférences de génération et du stockage SQLite.</p>
          </div>
          <button class="btn btn-secondary" id="settings-refresh-ollama">
            ${icon("refreshCw", 14)}
            <span>Actualiser Ollama</span>
          </button>
        </div>

        <!-- Statut & Modèle Ollama -->
        <section class="card" style="margin-bottom:18px;">
          <h2 class="section-title">
            <span style="color:var(--text-muted);display:inline-flex;">${icon("cpu", 15)}</span>
            <span>Intelligence artificielle locale (Ollama)</span>
          </h2>

          <div class="alert ${alertClass}" style="margin-bottom:18px;">
            <div>
              <div style="font-weight:600;margin-bottom:2px;">${esc(o.status_message)}</div>
              <div style="font-size:12.5px;opacity:0.9;">
                Installation : <strong>${o.installed ? "Détectée" : "Non détectée"}</strong>
                ${o.executable_path ? ` (${esc(o.executable_path)})` : ""} ·
                Service local : <strong>${o.running ? "En cours d'exécution" : "Arrêté"}</strong>
              </div>
            </div>
            ${
              o.installed && !o.running
                ? `<button class="btn btn-primary btn-sm" id="btn-start-ollama">${icon("play", 13)}<span>Démarrer Ollama</span></button>`
                : ""
            }
          </div>

          <div class="grid-2">
            <div class="form-group">
              <label class="form-label" for="set-ollama-model">Modèle Ollama utilisé</label>
              <select id="set-ollama-model" class="select">
                <option value="">Automatique (recommandé : ${esc(o.effective_model || "aucun")})</option>
                ${models
                  .map(
                    (m) =>
                      `<option value="${esc(m.name)}" ${s.ollama_model === m.name ? "selected" : ""}>
                        ${esc(m.name)} — ${m.parameter_size || "?"} (${m.size_gb} Go)
                      </option>`
                  )
                  .join("")}
                ${
                  s.ollama_model && !models.some((m) => m.name === s.ollama_model)
                    ? `<option value="${esc(s.ollama_model)}" selected>${esc(s.ollama_model)} (INDISPONIBLE)</option>`
                    : ""
                }
              </select>
              <div style="font-size:12px;color:var(--text-muted);">
                Pour installer un modèle local : exécutez <code style="background:var(--bg-subtle);padding:1px 5px;border-radius:4px;border:1px solid var(--border-subtle);">ollama pull qwen2.5:3b</code> ou <code style="background:var(--bg-subtle);padding:1px 5px;border-radius:4px;border:1px solid var(--border-subtle);">ollama pull mistral:7b</code>.
              </div>
            </div>

            <div class="form-group">
              <label class="form-label" for="set-ollama-url">Adresse locale du serveur Ollama</label>
              <input id="set-ollama-url" class="input" type="text" value="${esc(s.ollama_url)}" placeholder="http://127.0.0.1:11434" />
              <div style="font-size:12px;color:var(--text-muted);">
                Par défaut : http://127.0.0.1:11434 (strictement local).
              </div>
            </div>
          </div>

          ${
            models.length
              ? `<div style="margin-top:4px;">
                  <div class="form-label" style="margin-bottom:8px;">Modèles installés localement (${models.length})</div>
                  <div class="chip-group">
                    ${models
                      .map(
                        (m) => `
                      <span class="badge ${m.name === o.effective_model ? "badge-blue" : ""}">
                        ${esc(m.name)} · ${m.size_gb} Go
                      </span>
                    `
                      )
                      .join("")}
                  </div>
                </div>`
              : ""
          }
        </section>

        <!-- Préférences de génération & OCR -->
        <section class="card" style="margin-bottom:18px;">
          <h2 class="section-title">
            <span style="color:var(--text-muted);display:inline-flex;">${icon("sparkles", 15)}</span>
            <span>Génération d'exercices et extraction OCR</span>
          </h2>

          <div class="grid-3">
            <div class="form-group">
              <label class="form-label" for="set-default-count">Nombre de flashcards par génération</label>
              <input id="set-default-count" class="input tabular" type="number" min="1" max="60" value="${s.default_card_count}" />
            </div>

            <div class="form-group">
              <label class="form-label" for="set-default-diff">Difficulté par défaut</label>
              <select id="set-default-diff" class="select">
                <option value="facile" ${s.default_difficulty === "facile" ? "selected" : ""}>Facile</option>
                <option value="moyen" ${s.default_difficulty === "moyen" ? "selected" : ""}>Moyen</option>
                <option value="difficile" ${s.default_difficulty === "difficile" ? "selected" : ""}>Difficile</option>
                <option value="mixte" ${s.default_difficulty === "mixte" ? "selected" : ""}>Progressif / Mixte</option>
              </select>
            </div>

            <div class="form-group">
              <label class="form-label" for="set-ocr-engine">Moteur OCR local</label>
              <select id="set-ocr-engine" class="select">
                <option value="auto" ${s.ocr_engine === "auto" ? "selected" : ""}>Automatique (Windows OCR + RapidOCR)</option>
                <option value="windows" ${s.ocr_engine === "windows" ? "selected" : ""}>Windows OCR natif (recommandé FR)</option>
                <option value="rapidocr" ${s.ocr_engine === "rapidocr" ? "selected" : ""}>RapidOCR ONNX (autonome)</option>
              </select>
            </div>
          </div>

          <div class="switch-row" style="margin-bottom:18px;">
            <div>
              <div style="font-weight:600;font-size:13.5px;color:var(--text-primary);">Mode fidélité stricte au cours</div>
              <div style="font-size:12.5px;color:var(--text-secondary);">
                Contraint l'IA à s'appuyer uniquement sur les faits présents dans vos documents et vérifie la provenance des réponses.
              </div>
            </div>
            <label class="switch">
              <input type="checkbox" id="set-strict-mode" ${s.strict_source_mode ? "checked" : ""} />
              <span class="switch-slider"></span>
            </label>
          </div>

          <div style="display:flex;justify-content:flex-end;">
            <button class="btn btn-primary" id="btn-save-settings">Enregistrer les paramètres</button>
          </div>
        </section>

        <!-- Confidentialité & Stockage local -->
        <section class="card">
          <h2 class="section-title">
            <span style="color:var(--text-muted);display:inline-flex;">${icon("shieldCheck", 15)}</span>
            <span>Confidentialité et stockage local (SQLite)</span>
          </h2>
          <div class="alert alert-info" style="margin-bottom:16px;">
            <div>
              <strong>Zéro serveur externe · Zéro compte · 100 % privé</strong>
              <div style="font-size:12.5px;margin-top:3px;">
                Vos cours, extractions OCR, decks, réponses et statistiques restent exclusivement sur votre PC dans la base SQLite locale.
              </div>
            </div>
          </div>

          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:14px;padding:12px 14px;border-radius:var(--radius-md);background:var(--bg-subtle);border:1px solid var(--border-subtle);margin-bottom:16px;">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              <span style="color:var(--text-muted);display:inline-flex;">${icon("database", 16)}</span>
              <div style="min-width:0;">
                <div style="font-size:11.5px;color:var(--text-muted);">Emplacement de la base SQLite</div>
                <div style="font-size:12.5px;font-family:Consolas, monospace;word-break:break-all;color:var(--text-primary);">${esc(s.storage?.db_path || "")}</div>
              </div>
            </div>
            <span class="badge badge-blue tabular">Taille : ${formatBytes(s.storage?.db_size_bytes || 0)}</span>
          </div>

          <div class="actions-row">
            <a class="btn btn-secondary btn-sm" href="/api/settings/export" download>
              ${icon("download", 13)}
              <span>Exporter une sauvegarde JSON</span>
            </a>
            <button class="btn btn-warning-soft btn-sm" id="btn-reset-stats">
              ${icon("rotateCcw", 13)}
              <span>Réinitialiser les statistiques</span>
            </button>
            <button class="btn btn-danger-soft btn-sm" id="btn-reset-all">
              ${icon("trash", 13)}
              <span>Effacer toutes les données</span>
            </button>
          </div>
        </section>
      `;

      container.querySelector("#settings-refresh-ollama")?.addEventListener("click", async () => {
        await render();
        showToast("État d'Ollama actualisé.", "info");
      });

      container.querySelector("#btn-start-ollama")?.addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        btn.disabled = true;
        btn.textContent = "Démarrage...";
        try {
          await api.startOllama();
          showToast("Service Ollama démarré.", "success");
          await render();
        } catch (err) {
          showToast(err.message, "error", 5500);
          btn.disabled = false;
          btn.textContent = "Démarrer Ollama";
        }
      });

      container.querySelector("#btn-save-settings")?.addEventListener("click", async () => {
        const payload = {
          ollama_model: container.querySelector("#set-ollama-model").value,
          ollama_url: container.querySelector("#set-ollama-url").value.trim(),
          default_card_count: Number(container.querySelector("#set-default-count").value) || 12,
          default_difficulty: container.querySelector("#set-default-diff").value,
          ocr_engine: container.querySelector("#set-ocr-engine").value,
          strict_source_mode: container.querySelector("#set-strict-mode").checked,
        };
        try {
          const updated = await api.updateSettings(payload);
          ctx.updateOllamaBadge?.(updated.ollama);
          showToast("Paramètres sauvegardés.", "success");
          await render();
        } catch (err) {
          showToast(err.message, "error");
        }
      });

      container.querySelector("#btn-reset-stats")?.addEventListener("click", async () => {
        const ok = await confirmModal({
          title: "Réinitialiser les statistiques ?",
          message: "Les sessions de révision, erreurs et compteurs seront remis à zéro. Vos cours et decks seront conservés.",
          confirmLabel: "Réinitialiser les stats",
          danger: true,
        });
        if (!ok) return;
        await api.resetStats();
        ctx.refreshSidebarBadges?.();
        showToast("Statistiques réinitialisées.", "success");
        await render();
      });

      container.querySelector("#btn-reset-all")?.addEventListener("click", async () => {
        const ok = await confirmModal({
          title: "Effacer toutes les données locales ?",
          message: "Tous vos dossiers, cours, decks, cartes et statistiques seront définitivement supprimés de SQLite.",
          confirmLabel: "Tout supprimer",
          danger: true,
        });
        if (!ok) return;
        await api.resetAll();
        ctx.refreshSidebarBadges?.();
        showToast("Base locale vidée.", "success");
        await render();
      });
    } catch (err) {
      showToast(err.message, "error");
      container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  await render();
}
