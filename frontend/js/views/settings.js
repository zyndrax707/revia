/** Vue Paramètres — Ollama, téléchargement de modèles, test IA, assistant et stockage local. */

import { api } from "../api.js";
import { icon } from "../components/icons.js";
import { confirmModal, esc, showToast } from "../components/ui.js";

function formatBytes(bytes) {
  const b = Number(bytes) || 0;
  if (b < 1024) return `${b} o`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} Ko`;
  if (b < 1024 ** 3) return `${(b / (1024 * 1024)).toFixed(1)} Mo`;
  return `${(b / 1024 ** 3).toFixed(2)} Go`;
}

export async function renderSettingsView(container, ctx) {
  container.innerHTML = `<div class="loading-screen"><div class="spinner"></div><p>Vérification de la configuration locale...</p></div>`;

  let pullTimer = null;
  let activePull = null;
  let lastTestResult = null;
  let testingAi = false;

  const stopPullPolling = () => {
    if (pullTimer) {
      clearInterval(pullTimer);
      pullTimer = null;
    }
  };
  ctx.setViewCleanup(stopPullPolling);

  async function startDownload(modelName) {
    try {
      const init = await api.pullModel(modelName);
      activePull = {
        job_id: init.job_id,
        model: modelName,
        status: "running",
        message: "Préparation du téléchargement...",
        percent: 0,
        completed_bytes: 0,
        total_bytes: 0,
      };
      await render();

      stopPullPolling();
      pullTimer = setInterval(async () => {
        try {
          const st = await api.getPullStatus(init.job_id);
          activePull = st;
          if (st.status === "completed") {
            stopPullPolling();
            await api.updateSettings({ ollama_model: modelName });
            showToast(`Modèle « ${modelName} » installé et activé.`, "success");
            activePull = null;
            await render();
            return;
          }
          if (st.status === "failed" || st.status === "cancelled") {
            stopPullPolling();
            if (st.status === "failed") {
              showToast(st.error || "Échec du téléchargement.", "error", 6000);
            }
          }
          await render();
        } catch (err) {
          stopPullPolling();
          showToast(err.message, "error");
        }
      }, 650);
    } catch (err) {
      showToast(err.message || "Impossible de lancer le téléchargement.", "error", 5500);
    }
  }

  async function render() {
    try {
      const data = await api.getSettings();
      const s = data.settings;
      const o = data.ollama;
      const models = o.models || [];
      const installedNames = new Set(models.map((m) => m.name));
      const recommended = o.recommended_models || [];

      ctx.updateOllamaBadge?.(o);

      let alertClass = "alert-success";
      if (o.port_conflict || !o.running || !o.installed) alertClass = "alert-danger";
      else if (!o.model_available) alertClass = "alert-warning";

      const pullBoxHtml = activePull
        ? `
          <div class="alert alert-info" style="margin-top:14px;flex-direction:column;align-items:stretch;gap:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;">
              <strong>${esc(activePull.model)} — ${esc(activePull.message)}</strong>
              <span class="tabular" style="font-weight:600;">${activePull.percent || 0} %</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" style="width:${Math.max(4, activePull.percent || 0)}%"></div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;">
              <span class="tabular">${formatBytes(activePull.completed_bytes)} / ${formatBytes(activePull.total_bytes)}</span>
              ${
                activePull.status === "running"
                  ? `<button class="btn btn-secondary btn-sm" id="btn-cancel-pull">Annuler</button>`
                  : ""
              }
            </div>
          </div>
        `
        : "";

      container.innerHTML = `
        <div class="page-header">
          <div>
            <h1 class="page-title">Paramètres</h1>
            <p class="page-subtitle">Configuration du moteur IA local Ollama, des préférences de génération et du stockage SQLite.</p>
          </div>
          <div class="actions-row">
            <button class="btn btn-secondary" id="settings-open-wizard">
              ${icon("sparkles", 14)}
              <span>Assistant de configuration</span>
            </button>
            <button class="btn btn-secondary" id="settings-refresh-ollama">
              ${icon("refreshCw", 14)}
              <span>Actualiser Ollama</span>
            </button>
          </div>
        </div>

        <!-- Statut & Modèle Ollama -->
        <section class="card" style="margin-bottom:18px;">
          <h2 class="section-title">
            <span style="color:var(--text-muted);display:inline-flex;">${icon("cpu", 15)}</span>
            <span>Intelligence artificielle locale (Ollama)</span>
          </h2>

          <div class="alert ${alertClass}" style="margin-bottom:18px;flex-wrap:wrap;">
            <div style="flex:1;min-width:240px;">
              <div style="font-weight:600;margin-bottom:2px;">${esc(o.status_message)}</div>
              <div style="font-size:12.5px;opacity:0.9;">
                Installation : <strong>${o.installed ? "Détectée" : "Non détectée"}</strong>
                ${o.executable_path ? ` (${esc(o.executable_path)})` : ""} ·
                Service : <strong>${o.running ? (o.started_by_revia ? "Actif (lancé par Revia)" : "Actif (service externe réutilisé)") : "Arrêté"}</strong>
              </div>
            </div>
            <div class="actions-row">
              ${
                o.installed && !o.running && !o.port_conflict
                  ? `<button class="btn btn-primary btn-sm" id="btn-start-ollama">${icon("play", 13)}<span>Démarrer Ollama</span></button>`
                  : ""
              }
              <button class="btn btn-secondary btn-sm" id="btn-test-ollama" ${testingAi || !o.model_available ? "disabled" : ""}>
                ${testingAi ? `<span class="spinner spinner-sm"></span><span>Test...</span>` : `${icon("checkCircle", 13)}<span>Tester l'IA</span>`}
              </button>
            </div>
          </div>

          ${
            lastTestResult
              ? `<div class="alert ${lastTestResult.success ? "alert-success" : "alert-danger"}" style="margin-bottom:16px;">
                  <div>
                    <strong>${lastTestResult.success ? "Test de connexion réussi" : "Échec du test IA"}</strong>
                    <div style="font-size:12.5px;margin-top:2px;">${esc(lastTestResult.message)}</div>
                  </div>
                </div>`
              : ""
          }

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
            </div>

            <div class="form-group">
              <label class="form-label" for="set-ollama-url">Adresse locale du serveur Ollama</label>
              <input id="set-ollama-url" class="input" type="text" value="${esc(s.ollama_url)}" placeholder="http://127.0.0.1:11434" />
              <div style="font-size:12px;color:var(--text-muted);">
                Par défaut : http://127.0.0.1:11434 (strictement local).
              </div>
            </div>
          </div>

          <div class="switch-row" style="margin-bottom:14px;">
            <div>
              <div style="font-weight:600;font-size:13.5px;color:var(--text-primary);">Démarrer Ollama automatiquement au lancement</div>
              <div style="font-size:12.5px;color:var(--text-secondary);">
                Réutilise toujours un service Ollama déjà ouvert et ne l'arrête jamais à la fermeture de Revia.
              </div>
            </div>
            <label class="switch">
              <input type="checkbox" id="set-auto-start-ollama" ${s.auto_start_ollama !== false ? "checked" : ""} />
              <span class="switch-slider"></span>
            </label>
          </div>

          ${pullBoxHtml}

          <div style="margin-top:16px;">
            <div class="form-label" style="margin-bottom:8px;">Télécharger un modèle à la demande</div>
            ${recommended
              .map((m) => {
                const isInst = installedNames.has(m.name);
                return `
                  <div class="model-option-card ${isInst ? "installed" : ""}">
                    <div style="min-width:0;flex:1;">
                      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        <strong style="font-size:13.5px;">${esc(m.title)}</strong>
                        ${m.recommended ? `<span class="badge badge-blue">Recommandé</span>` : ""}
                        <span class="badge">${esc(m.size_label)}</span>
                      </div>
                      <div style="font-size:12.5px;color:var(--text-secondary);margin-top:2px;">${esc(m.description)}</div>
                    </div>
                    ${
                      isInst
                        ? `<span class="badge badge-success">${icon("check", 12)}<span>Installé</span></span>`
                        : `<button class="btn btn-secondary btn-sm" data-pull-model="${esc(m.name)}" ${!o.running || (activePull && activePull.status === "running") ? "disabled" : ""}>
                            ${icon("download", 13)}
                            <span>Installer</span>
                          </button>`
                    }
                  </div>
                `;
              })
              .join("")}
          </div>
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

        <!-- Soutenir Revia (Ko-fi Option 1 : Widget intégré aux couleurs de l'app) -->
        <section class="card" style="margin-top:18px;">
          <h2 class="section-title">
            <span style="color:var(--accent);display:inline-flex;">${icon("award", 15)}</span>
            <span>Soutenir Revia sur Ko-fi</span>
          </h2>
          <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;">
            <p style="margin:0;color:var(--text-secondary);font-size:13px;max-width:520px;">
              Revia est gratuit, open source et 100 % local. Si l'application vous aide dans vos révisions, vous pouvez soutenir son développement via Ko-fi.
            </p>
            <div id="kofi-inline-slot">
              <a class="btn btn-primary btn-sm" href="https://ko-fi.com/W0S12CUS0Q" target="_blank" rel="noopener noreferrer">
                <span>Soutenir sur Ko-fi</span>
              </a>
            </div>
          </div>
        </section>
      `;

      // Charger le widget Ko-fi intégré (Option 1) sans document.write
      const kofiSlot = container.querySelector("#kofi-inline-slot");
      if (kofiSlot) {
        const renderInlineKofi = () => {
          if (window.kofiwidget2) {
            try {
              window.kofiwidget2.init("Support me on Ko-fi", "#4F46E5", "W0S12CUS0Q");
              if (typeof window.kofiwidget2.getHTML === "function") {
                kofiSlot.innerHTML = window.kofiwidget2.getHTML();
              }
            } catch {
              // Conserve le bouton fallback aux couleurs de Revia
            }
          }
        };
        if (window.kofiwidget2) {
          renderInlineKofi();
        } else if (!document.getElementById("kofi-widget2-script")) {
          const sTag = document.createElement("script");
          sTag.id = "kofi-widget2-script";
          sTag.src = "https://storage.ko-fi.com/cdn/widget/Widget_2.js";
          sTag.async = true;
          sTag.onload = renderInlineKofi;
          document.head.appendChild(sTag);
        }
      }

      container.querySelector("#settings-open-wizard")?.addEventListener("click", () => {
        ctx.openOnboarding?.();
      });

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

      container.querySelector("#btn-test-ollama")?.addEventListener("click", async () => {
        testingAi = true;
        lastTestResult = null;
        await render();
        try {
          const target = container.querySelector("#set-ollama-model")?.value || o.effective_model || null;
          lastTestResult = await api.testOllama(target);
          showToast(
            lastTestResult.success ? "Connexion IA opérationnelle." : lastTestResult.message,
            lastTestResult.success ? "success" : "warning",
            4500
          );
        } catch (err) {
          lastTestResult = { success: false, message: err.message, latency_ms: 0 };
          showToast(err.message, "error");
        } finally {
          testingAi = false;
          await render();
        }
      });

      container.querySelectorAll("[data-pull-model]").forEach((btn) => {
        btn.addEventListener("click", () => startDownload(btn.dataset.pullModel));
      });

      container.querySelector("#btn-cancel-pull")?.addEventListener("click", async () => {
        if (activePull?.job_id) {
          await api.cancelPull(activePull.job_id).catch(() => {});
        }
        stopPullPolling();
        activePull = null;
        await render();
      });

      container.querySelector("#btn-save-settings")?.addEventListener("click", async () => {
        const payload = {
          ollama_model: container.querySelector("#set-ollama-model").value,
          ollama_url: container.querySelector("#set-ollama-url").value.trim(),
          default_card_count: Number(container.querySelector("#set-default-count").value) || 12,
          default_difficulty: container.querySelector("#set-default-diff").value,
          ocr_engine: container.querySelector("#set-ocr-engine").value,
          strict_source_mode: container.querySelector("#set-strict-mode").checked,
          auto_start_ollama: container.querySelector("#set-auto-start-ollama").checked,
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
