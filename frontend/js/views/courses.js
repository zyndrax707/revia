/** Vue Mes cours — Dossiers, importation multi-fichiers, éditeur de texte, générateur IA et decks. */

import { api } from "../api.js";
import { mountDropzone } from "../components/dropzone.js";
import { icon } from "../components/icons.js";
import { mountStructureVerification } from "../components/structurePreview.js";
import {
  closeModal,
  confirmModal,
  DIFFICULTY_LABELS,
  esc,
  EXERCISE_LABELS,
  formatDate,
  openModal,
  promptModal,
  showToast,
} from "../components/ui.js";

const FOLDER_COLORS = [
  "#4F46E5",
  "#0284C7",
  "#059669",
  "#D97706",
  "#DB2777",
  "#DC2626",
];

function countWords(text) {
  const m = (text || "").trim().match(/\S+/g);
  return m ? m.length : 0;
}

export async function renderCoursesView(container, ctx, params = {}) {
  let selectedFolderId = params.folderId ?? null;
  let selectedCourseId = params.courseId ?? null;
  let showImportMode = Boolean(params.openImport || ctx.state.pendingImport);
  let activePollTimer = null;

  const cleanup = () => {
    if (activePollTimer) {
      clearInterval(activePollTimer);
      activePollTimer = null;
    }
  };
  ctx.setViewCleanup(cleanup);

  async function openFolderModal(existing = null) {
    const chosenColorInit = existing?.color || FOLDER_COLORS[0];
    openModal({
      title: existing ? "Modifier le dossier" : "Nouveau dossier ou matière",
      bodyHtml: `
        <div class="form-group">
          <label class="form-label" for="folder-name-input">Nom du dossier / matière</label>
          <input id="folder-name-input" class="input" type="text" value="${esc(existing?.name || "")}" placeholder="Ex. : Histoire contemporaine, Droit civil, Biologie..." />
        </div>
        <div class="form-group">
          <label class="form-label">Couleur du repère</label>
          <div class="chip-group" id="folder-color-picker">
            ${FOLDER_COLORS.map(
              (c) => `
              <button type="button" class="chip-btn ${c === chosenColorInit ? "selected" : ""}" data-color="${c}">
                <span class="folder-dot" style="background:${c};"></span>
              </button>
            `
            ).join("")}
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="folder-cancel">Annuler</button>
          <button class="btn btn-primary" id="folder-save">${existing ? "Enregistrer" : "Créer"}</button>
        </div>
      `,
      onMount: (root) => {
        let color = chosenColorInit;
        const input = root.querySelector("#folder-name-input");
        setTimeout(() => input?.focus(), 30);

        root.querySelectorAll("[data-color]").forEach((btn) => {
          btn.addEventListener("click", () => {
            color = btn.dataset.color;
            root.querySelectorAll("[data-color]").forEach((b) => b.classList.remove("selected"));
            btn.classList.add("selected");
          });
        });

        root.querySelector("#folder-cancel")?.addEventListener("click", closeModal);
        const save = async () => {
          const name = (input?.value || "").trim();
          if (!name) {
            input?.focus();
            return;
          }
          try {
            if (existing) {
              await api.updateFolder(existing.id, { name, color });
              showToast("Dossier mis à jour.", "success");
            } else {
              await api.createFolder({ name, color });
              showToast("Dossier créé.", "success");
            }
            closeModal();
            await render();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
        root.querySelector("#folder-save")?.addEventListener("click", save);
        input?.addEventListener("keydown", (e) => {
          if (e.key === "Enter") save();
        });
      },
    });
  }

  async function openCardsInspectorModal(deckId) {
    try {
      const deck = await api.getDeck(deckId);
      const renderModalBody = (root) => {
        const listEl = root.querySelector("#cards-inspector-list");
        if (!deck.cards.length) {
          listEl.innerHTML = `<div class="alert alert-info">Ce deck ne contient plus aucune carte.</div>`;
          return;
        }
        listEl.innerHTML = deck.cards
          .map(
            (card, idx) => `
          <div class="card" style="padding:14px 16px;margin-bottom:10px;background:var(--bg-subtle);">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px;flex-wrap:wrap;">
              <div class="chip-group">
                <span class="badge badge-blue">#${idx + 1} · ${esc(EXERCISE_LABELS[card.card_type] || card.card_type)}</span>
                <span class="badge ${card.status === "mastered" ? "badge-success" : card.status === "to_review" ? "badge-warning" : ""}">
                  ${card.status === "mastered" ? "Maîtrisée" : card.status === "to_review" ? "À revoir" : "Non vue"}
                </span>
                ${card.section_label ? `<span class="badge">${esc(card.section_label)}</span>` : ""}
              </div>
              <div class="actions-row">
                <button class="btn btn-secondary btn-sm" data-edit-card="${card.id}">${icon("pencil", 12)}<span>Modifier</span></button>
                <button class="btn btn-danger-soft btn-sm" data-del-card="${card.id}">${icon("trash", 12)}<span>Supprimer</span></button>
              </div>
            </div>
            <div style="font-weight:600;margin-bottom:5px;color:var(--text-primary);">Q : ${esc(card.question)}</div>
            <div style="color:var(--accent-text);font-size:13px;">R : ${esc(card.answer)}</div>
            ${
              card.is_reversible && card.reverse_question
                ? `<div style="margin-top:6px;padding:6px 10px;border-radius:6px;background:var(--bg-surface);border:1px solid var(--border-subtle);font-size:12px;color:var(--text-secondary);">
                    <strong>Sens inversé :</strong> ${esc(card.reverse_question)} → <em>${esc(card.reverse_answer)}</em>
                  </div>`
                : ""
            }
            ${card.explanation ? `<div style="color:var(--text-secondary);font-size:12.5px;margin-top:4px;">${esc(card.explanation)}</div>` : ""}
          </div>
        `
          )
          .join("");

        listEl.querySelectorAll("[data-del-card]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            const cid = Number(btn.dataset.delCard);
            await api.deleteCard(cid);
            deck.cards = deck.cards.filter((c) => c.id !== cid);
            showToast("Carte supprimée.", "success");
            renderModalBody(root);
            await render();
          });
        });

        listEl.querySelectorAll("[data-edit-card]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const cid = Number(btn.dataset.editCard);
            const card = deck.cards.find((c) => c.id === cid);
            if (!card) return;
            openModal({
              title: "Modifier la carte",
              bodyHtml: `
                <div class="form-group">
                  <label class="form-label">Question / Affirmation</label>
                  <textarea id="edit-card-q" class="textarea" style="min-height:90px;">${esc(card.question)}</textarea>
                </div>
                <div class="form-group">
                  <label class="form-label">Réponse</label>
                  <textarea id="edit-card-a" class="textarea" style="min-height:90px;">${esc(card.answer)}</textarea>
                </div>
                <div class="form-group">
                  <label class="form-label">Explication</label>
                  <textarea id="edit-card-e" class="textarea" style="min-height:70px;">${esc(card.explanation || "")}</textarea>
                </div>
                <div class="modal-footer">
                  <button class="btn btn-secondary" id="edit-card-cancel">Annuler</button>
                  <button class="btn btn-primary" id="edit-card-save">Enregistrer</button>
                </div>
              `,
              onMount: (editRoot) => {
                editRoot.querySelector("#edit-card-cancel")?.addEventListener("click", () => {
                  openCardsInspectorModal(deckId);
                });
                editRoot.querySelector("#edit-card-save")?.addEventListener("click", async () => {
                  const q = editRoot.querySelector("#edit-card-q").value.trim();
                  const a = editRoot.querySelector("#edit-card-a").value.trim();
                  const ex = editRoot.querySelector("#edit-card-e").value.trim();
                  if (!q || !a) {
                    showToast("La question et la réponse sont obligatoires.", "warning");
                    return;
                  }
                  await api.updateCard(cid, { question: q, answer: a, explanation: ex });
                  showToast("Carte modifiée.", "success");
                  openCardsInspectorModal(deckId);
                });
              },
            });
          });
        });
      };

      openModal({
        title: `Cartes du deck — ${deck.title}`,
        wide: true,
        bodyHtml: `<div id="cards-inspector-list"></div>`,
        onMount: renderModalBody,
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function renderImportPanel(folders) {
    const draft = ctx.state.pendingImport || { files: [], combined_text: "", structure: [], structure_summary: null, errors: [] };
    let draftFiles = [...(draft.files || [])];
    const draftText = draft.combined_text || "";
    ctx.state.pendingImport = null;

    const firstName = draftFiles[0]?.filename?.replace(/\.[^.]+$/, "") || "";

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Importer et vérifier un cours</h1>
          <p class="page-subtitle">Importez vos fichiers, vérifiez la structure extraite (titres, listes, tableaux), modifiez si besoin, puis lancez la génération.</p>
        </div>
        <button class="btn btn-secondary" id="import-back-btn">
          ${icon("arrowLeft", 14)}
          <span>Retour à mes cours</span>
        </button>
      </div>

      <div class="card" style="margin-bottom:18px;">
        <h2 class="section-title">1. Fichiers sources (traitement 100 % local)</h2>
        <div id="import-dropzone"></div>
        <div id="import-files-meta" style="margin-top:12px;"></div>
      </div>

      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
          <h2 class="section-title" style="margin:0;">2. Vérification de la structure extraite avant génération</h2>
          <button type="button" class="btn btn-ghost btn-sm" id="clear-draft-text">Réinitialiser le texte</button>
        </div>

        <div class="grid-2">
          <div class="form-group">
            <label class="form-label" for="course-title-input">Titre du cours</label>
            <input id="course-title-input" class="input" type="text" value="${esc(firstName)}" placeholder="Ex. : Chapitre 3 — La Révolution industrielle" />
          </div>
          <div class="form-group">
            <label class="form-label" for="course-folder-select">Dossier / matière</label>
            <select id="course-folder-select" class="select">
              <option value="">Sans dossier</option>
              ${folders.map((f) => `<option value="${f.id}">${esc(f.name)}</option>`).join("")}
            </select>
          </div>
        </div>

        <div id="import-structure-preview" style="margin-bottom:18px;"></div>

        <div class="actions-row" style="justify-content:flex-end;">
          <button type="button" class="btn btn-secondary" id="save-course-only-btn">Enregistrer le cours</button>
          <button type="button" class="btn btn-primary" id="save-and-generate-btn">
            <span>Valider et passer à la génération</span>
            ${icon("arrowRight", 14)}
          </button>
        </div>
      </div>
    `;

    const titleInput = container.querySelector("#course-title-input");
    const folderSelect = container.querySelector("#course-folder-select");
    const metaEl = container.querySelector("#import-files-meta");

    const structCtrl = mountStructureVerification(
      container.querySelector("#import-structure-preview"),
      {
        initialMarkdown: draftText,
        initialBlocks: draft.structure || null,
        initialSummary: draft.structure_summary || null,
        editable: true,
      }
    );

    function refreshMeta() {
      if (!draftFiles.length) {
        metaEl.innerHTML = "";
        return;
      }
      metaEl.innerHTML = `
        <div style="display:flex;flex-wrap:wrap;gap:6px;">
          ${draftFiles
            .map(
              (f, idx) => `
            <span class="badge ${f.ocr_used ? "badge-violet" : "badge-blue"}">
              ${esc(f.filename)} · ${f.pages || 1} p. · ${f.word_count} mots
              ${f.ocr_used ? " · OCR local" : ""}
              <button type="button" data-remove-file="${idx}" style="background:none;border:none;color:inherit;cursor:pointer;padding:0 2px;display:inline-flex;" title="Retirer de la liste">${icon("x", 12)}</button>
            </span>
          `
            )
            .join("")}
        </div>
      `;
      metaEl.querySelectorAll("[data-remove-file]").forEach((b) => {
        b.addEventListener("click", () => {
          draftFiles.splice(Number(b.dataset.removeFile), 1);
          refreshMeta();
        });
      });
    }

    refreshMeta();

    mountDropzone(container.querySelector("#import-dropzone"), {
      buttonText: draftFiles.length ? "Ajouter d'autres fichiers" : "Parcourir des fichiers",
      onExtracted: async (res) => {
        draftFiles = [...draftFiles, ...(res.files || [])];
        const existingText = structCtrl.getMarkdown().trim();
        const nextMd = existingText
          ? `${existingText}\n\n${res.combined_text}`
          : res.combined_text;
        if (!titleInput.value.trim() && res.files?.[0]?.filename) {
          titleInput.value = res.files[0].filename.replace(/\.[^.]+$/, "");
        }
        if (existingText) {
          await structCtrl.setContent(nextMd);
        } else {
          await structCtrl.setContent(nextMd, res.structure || null, res.structure_summary || null);
        }
        refreshMeta();
      },
    });

    container.querySelector("#clear-draft-text")?.addEventListener("click", async () => {
      draftFiles = [];
      await structCtrl.setContent("", [], { headings: 0, paragraphs: 0, lists: 0, tables: 0 });
      refreshMeta();
    });

    container.querySelector("#import-back-btn")?.addEventListener("click", () => {
      showImportMode = false;
      render();
    });

    async function saveCourse(goToGenerate) {
      const title = titleInput.value.trim();
      const content = structCtrl.getMarkdown().trim();
      if (!title) {
        showToast("Veuillez indiquer un titre pour ce cours.", "warning");
        titleInput.focus();
        return;
      }
      if (!content) {
        showToast("Le texte du cours est vide.", "warning");
        return;
      }
      const folderVal = folderSelect.value ? Number(folderSelect.value) : null;
      const sourceFilesMeta = draftFiles.map((f) => ({
        filename: f.filename,
        file_type: f.file_type,
        char_count: f.char_count,
        pages: f.pages || 1,
        ocr_used: Boolean(f.ocr_used),
      }));

      try {
        const created = await api.createCourse({
          title,
          content,
          folder_id: folderVal,
          source_files: sourceFilesMeta,
        });
        showToast("Cours vérifié et enregistré en base locale.", "success");
        showImportMode = false;
        selectedCourseId = created.id;
        await render({ autoScrollGenerate: goToGenerate });
      } catch (err) {
        showToast(err.message, "error");
      }
    }

    container.querySelector("#save-course-only-btn")?.addEventListener("click", () => saveCourse(false));
    container.querySelector("#save-and-generate-btn")?.addEventListener("click", () => saveCourse(true));
  }

  async function renderCourseDetail(courseId, folders, settingsBundle, opts = {}) {
    cleanup();
    const course = await api.getCourse(courseId);
    const settings = settingsBundle.settings || {};
    const ollama = settingsBundle.ollama || {};
    const installedModels = ollama.models || [];

    const defaultCount = settings.default_card_count || 12;
    const defaultDiff = settings.default_difficulty || "moyen";

    let selectedTypes = ["flashcard", "qcm", "true_false"];
    let selectedDiff = defaultDiff;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
            <button class="btn btn-ghost btn-sm" id="detail-back-btn">
              ${icon("arrowLeft", 13)}
              <span>Mes cours</span>
            </button>
            ${
              course.folder_name
                ? `<span class="badge"><span class="folder-dot" style="background:${esc(course.folder_color || "#4F46E5")};"></span>${esc(course.folder_name)}</span>`
                : `<span class="badge">Sans dossier</span>`
            }
          </div>
          <h1 class="page-title" id="detail-course-title">${esc(course.title)}</h1>
          <p class="page-subtitle tabular">
            ${course.word_count} mots · ${course.char_count.toLocaleString("fr-FR")} caractères · Mis à jour le ${formatDate(course.updated_at)}
          </p>
        </div>
        <div class="actions-row">
          <button class="btn btn-secondary btn-sm" id="detail-rename-btn">
            ${icon("pencil", 13)}
            <span>Renommer</span>
          </button>
          <select id="detail-folder-select" class="select" style="width:auto;height:30px;padding:0 10px;font-size:12.5px;" title="Déplacer dans un dossier">
            <option value="">Sans dossier</option>
            ${folders
              .map(
                (f) =>
                  `<option value="${f.id}" ${course.folder_id === f.id ? "selected" : ""}>${esc(f.name)}</option>`
              )
              .join("")}
          </select>
          <button class="btn btn-danger-soft btn-sm" id="detail-delete-btn">
            ${icon("trash", 13)}
            <span>Supprimer</span>
          </button>
        </div>
      </div>

      <!-- Panneau Génération IA -->
      <section class="card card-highlight" id="generator-panel" style="margin-bottom:20px;">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;margin-bottom:16px;">
          <div>
            <h2 class="section-title" style="margin:0;">
              <span style="color:var(--accent);display:inline-flex;">${icon("sparkles", 15)}</span>
              <span>Générer un deck d'exercices par IA locale</span>
            </h2>
            <div style="font-size:12.5px;color:var(--text-secondary);margin-top:3px;">
              Analyse l'intégralité du document (début, milieu et fin) sans inventer d'informations externes.
            </div>
          </div>
          <span class="badge ${ollama.model_available ? "badge-success" : "badge-danger"}">
            ${ollama.model_available ? `Modèle : ${esc(ollama.effective_model)}` : "Ollama / modèle indisponible"}
          </span>
        </div>

        ${
          !ollama.model_available
            ? `<div class="alert alert-warning" style="margin-bottom:14px;">
                <span>${esc(ollama.status_message)}</span>
                <button class="btn btn-secondary btn-sm" id="gen-goto-settings">Configurer Ollama</button>
              </div>`
            : ""
        }

        <div class="form-group">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <label class="form-label">Types d'exercices</label>
            <button type="button" class="btn btn-ghost btn-sm" id="gen-select-all-types">Tout sélectionner</button>
          </div>
          <div class="chip-group" id="gen-types-group">
            ${Object.entries(EXERCISE_LABELS)
              .map(
                ([key, label]) => `
              <button type="button" class="chip-btn ${selectedTypes.includes(key) ? "selected" : ""}" data-ex-type="${key}">
                ${esc(label)}
              </button>
            `
              )
              .join("")}
          </div>
        </div>

        <div class="grid-3">
          <div class="form-group">
            <label class="form-label" for="gen-num-questions">Nombre de questions</label>
            <div style="display:flex;gap:6px;align-items:center;">
              <input id="gen-num-questions" class="input tabular" type="number" min="1" max="60" value="${defaultCount}" style="max-width:76px;" />
              <div class="chip-group">
                ${[5, 10, 15, 20]
                  .map(
                    (n) =>
                      `<button type="button" class="chip-btn" data-preset-count="${n}">${n}</button>`
                  )
                  .join("")}
              </div>
            </div>
          </div>

          <div class="form-group">
            <label class="form-label">Difficulté</label>
            <div class="chip-group" id="gen-diff-group">
              ${Object.entries(DIFFICULTY_LABELS)
                .map(
                  ([key, label]) => `
                <button type="button" class="chip-btn ${selectedDiff === key ? "selected" : ""}" data-diff="${key}">
                  ${esc(label)}
                </button>
              `
                )
                .join("")}
            </div>
          </div>

          <div class="form-group">
            <label class="form-label" for="gen-model-select">Modèle Ollama</label>
            <select id="gen-model-select" class="select">
              ${
                installedModels.length
                  ? installedModels
                      .map(
                        (m) =>
                          `<option value="${esc(m.name)}" ${m.name === ollama.effective_model ? "selected" : ""}>${esc(m.name)} (${m.size_gb} Go)</option>`
                      )
                      .join("")
                  : `<option value="">Aucun modèle détecté</option>`
              }
            </select>
          </div>
        </div>

        <div class="grid-2" style="align-items:end;">
          <div class="form-group" style="margin-bottom:0;">
            <label class="form-label" for="gen-deck-title">Nom du deck (optionnel)</label>
            <input id="gen-deck-title" class="input" type="text" placeholder="Ex. : Révision complète — ${esc(course.title)}" />
          </div>
          <div style="display:flex;justify-content:flex-end;">
            <button type="button" class="btn btn-primary" id="gen-start-btn" ${!ollama.model_available ? "disabled" : ""}>
              ${icon("sparkles", 15)}
              <span>Générer les exercices avec l'IA</span>
            </button>
          </div>
        </div>

        <div id="gen-progress-box" class="hidden" style="margin-top:16px;padding:14px;border-radius:var(--radius-md);background:var(--bg-subtle);border:1px solid var(--accent-border);">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <span id="gen-progress-msg" style="font-size:13px;font-weight:600;color:var(--accent-text);">Analyse du cours en cours...</span>
            <span id="gen-progress-pct" class="tabular" style="font-size:12.5px;color:var(--text-secondary);">0 %</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill" id="gen-progress-bar" style="width:8%"></div>
          </div>
        </div>
      </section>

      <!-- Decks générés pour ce cours -->
      <section style="margin-bottom:22px;">
        <h2 class="section-title">Decks générés (${course.decks.length})</h2>
        ${
          course.decks.length
            ? `<div class="grid-courses">
                ${course.decks
                  .map((d) => {
                    const errCount = d.to_review_cards || d.error_history_cards || 0;
                    const covPct = d.coverage_info?.coverage_percent;
                    return `
                    <div class="card" style="display:flex;flex-direction:column;justify-content:space-between;gap:12px;">
                      <div>
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
                          <span class="badge">${esc(DIFFICULTY_LABELS[d.difficulty] || d.difficulty)}</span>
                          <span class="badge tabular">${d.total_cards} cartes</span>
                        </div>
                        <div style="font-weight:600;font-size:15.5px;margin-bottom:8px;color:var(--text-primary);">${esc(d.title)}</div>
                        <div class="chip-group" style="margin-bottom:10px;">
                          ${(d.exercise_types || [])
                            .map((t) => `<span class="badge badge-blue">${esc(EXERCISE_LABELS[t] || t)}</span>`)
                            .join("")}
                          ${covPct ? `<span class="badge badge-success">Couverture ${covPct} %</span>` : ""}
                        </div>
                        <div style="font-size:12px;color:var(--text-muted);margin-bottom:10px;">
                          Modèle : ${esc(d.model_used || "—")} · ${formatDate(d.created_at)}
                        </div>
                        <div style="display:flex;justify-content:space-between;font-size:12px;color:var(--text-secondary);margin-bottom:6px;">
                          <span>Maîtrisées : ${d.mastered_cards}/${d.total_cards}</span>
                          <span class="tabular">${d.progress_percent} %</span>
                        </div>
                        <div class="progress-track">
                          <div class="progress-fill ${d.progress_percent >= 100 ? "success" : ""}" style="width:${d.progress_percent}%"></div>
                        </div>
                      </div>
                      <div class="actions-row">
                        ${
                          d.active_session_id
                            ? `<button class="btn btn-primary btn-sm" data-deck-resume="${d.id}">${icon("play", 13)}<span>Reprendre (M${d.active_session_round || 1})</span></button>`
                            : ""
                        }
                        <button class="btn ${d.active_session_id ? "btn-secondary" : "btn-primary"} btn-sm" data-deck-full="${d.id}">
                          ${icon("play", 13)}
                          <span>${d.active_session_id ? "Recommencer" : "Réviser"}</span>
                        </button>
                        ${
                          errCount > 0
                            ? `<button class="btn btn-warning-soft btn-sm" data-deck-errors="${d.id}">${icon("rotateCcw", 12)}<span>Erreurs (${errCount})</span></button>`
                            : ""
                        }
                        <button class="btn btn-secondary btn-sm" data-deck-cards="${d.id}">Cartes</button>
                        <button class="icon-btn" title="Renommer le deck" data-deck-rename="${d.id}">${icon("pencil", 14)}</button>
                        <button class="icon-btn" title="Supprimer le deck" data-deck-delete="${d.id}" style="color:var(--danger-text);">${icon("trash", 14)}</button>
                      </div>
                    </div>
                  `;
                  })
                  .join("")}
              </div>`
            : `<div class="alert alert-info">Aucun deck généré pour ce cours. Configurez vos options ci-dessus pour créer votre premier deck.</div>`
        }
      </section>

      <!-- Texte et structure du cours -->
      <section class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
          <div>
            <h2 class="section-title" style="margin:0;">Structure et contenu du cours</h2>
            <div style="font-size:12.5px;color:var(--text-muted);margin-top:2px;">
              Vérifiez les titres, listes et tableaux détectés ou modifiez une section avant de générer un nouveau deck.
            </div>
          </div>
          <div class="actions-row">
            <button class="btn btn-secondary btn-sm" id="toggle-add-files-btn">
              ${icon("upload", 13)}
              <span>Ajouter des fichiers</span>
            </button>
            <button class="btn btn-primary btn-sm hidden" id="save-course-edit-btn">
              ${icon("check", 13)}
              <span>Enregistrer les modifications</span>
            </button>
          </div>
        </div>
        <div id="detail-add-files-wrap" class="hidden" style="margin-bottom:14px;"></div>
        <div id="detail-structure-container"></div>
      </section>
    `;

    if (opts.autoScrollGenerate) {
      container.querySelector("#generator-panel")?.scrollIntoView({ behavior: "smooth" });
    }

    container.querySelector("#detail-back-btn")?.addEventListener("click", () => {
      cleanup();
      selectedCourseId = null;
      render();
    });

    container.querySelector("#gen-goto-settings")?.addEventListener("click", () => {
      ctx.navigate("settings");
    });

    container.querySelector("#detail-rename-btn")?.addEventListener("click", async () => {
      const next = await promptModal({
        title: "Renommer le cours",
        label: "Nouveau titre du cours",
        initialValue: course.title,
      });
      if (!next) return;
      await api.updateCourse(course.id, { title: next });
      showToast("Cours renommé.", "success");
      await render();
    });

    container.querySelector("#detail-folder-select")?.addEventListener("change", async (e) => {
      const val = e.target.value;
      if (val === "") {
        await api.updateCourse(course.id, { clear_folder: true });
      } else {
        await api.updateCourse(course.id, { folder_id: Number(val) });
      }
      showToast("Dossier mis à jour.", "success");
      await render();
    });

    container.querySelector("#detail-delete-btn")?.addEventListener("click", async () => {
      const ok = await confirmModal({
        title: "Supprimer ce cours ?",
        message: `Le cours « ${course.title} » et ses ${course.decks.length} deck(s) associés seront définitivement supprimés.`,
        confirmLabel: "Supprimer définitivement",
        danger: true,
      });
      if (!ok) return;
      await api.deleteCourse(course.id);
      showToast("Cours supprimé.", "success");
      selectedCourseId = null;
      await render();
    });

    const typeButtons = container.querySelectorAll("[data-ex-type]");
    typeButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const t = btn.dataset.exType;
        if (selectedTypes.includes(t)) {
          if (selectedTypes.length === 1) {
            showToast("Sélectionnez au moins un type d'exercice.", "warning");
            return;
          }
          selectedTypes = selectedTypes.filter((x) => x !== t);
          btn.classList.remove("selected");
        } else {
          selectedTypes.push(t);
          btn.classList.add("selected");
        }
      });
    });

    container.querySelector("#gen-select-all-types")?.addEventListener("click", () => {
      const all = Object.keys(EXERCISE_LABELS);
      if (selectedTypes.length === all.length) {
        selectedTypes = ["flashcard"];
      } else {
        selectedTypes = all;
      }
      typeButtons.forEach((btn) => {
        btn.classList.toggle("selected", selectedTypes.includes(btn.dataset.exType));
      });
    });

    const numInput = container.querySelector("#gen-num-questions");
    container.querySelectorAll("[data-preset-count]").forEach((btn) => {
      btn.addEventListener("click", () => {
        numInput.value = btn.dataset.presetCount;
      });
    });

    container.querySelectorAll("[data-diff]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedDiff = btn.dataset.diff;
        container.querySelectorAll("[data-diff]").forEach((b) => b.classList.remove("selected"));
        btn.classList.add("selected");
      });
    });

    const genBtn = container.querySelector("#gen-start-btn");
    const progressBox = container.querySelector("#gen-progress-box");
    const progressMsg = container.querySelector("#gen-progress-msg");
    const progressPct = container.querySelector("#gen-progress-pct");
    const progressBar = container.querySelector("#gen-progress-bar");

    genBtn?.addEventListener("click", async () => {
      const numQuestions = Math.min(60, Math.max(1, Number(numInput.value) || 10));
      const model = container.querySelector("#gen-model-select")?.value || null;
      const customTitle = container.querySelector("#gen-deck-title")?.value?.trim() || null;

      genBtn.disabled = true;
      progressBox.classList.remove("hidden");
      progressMsg.textContent = "Démarrage de l'analyse locale du cours...";
      progressPct.textContent = "5 %";
      progressBar.style.width = "8%";

      try {
        const jobInit = await api.generateDeck({
          course_id: course.id,
          title: customTitle,
          exercise_types: selectedTypes,
          num_questions: numQuestions,
          difficulty: selectedDiff,
          model,
        });

        activePollTimer = setInterval(async () => {
          try {
            const job = await api.getJobStatus(jobInit.job_id);
            const totalSeg = Math.max(1, job.total_segments || 1);
            const segRatio = Math.min(1, (job.completed_segments || 0) / totalSeg);
            const pct = job.status === "completed" ? 100 : Math.max(8, Math.round(segRatio * 92));
            progressMsg.textContent = job.message || "Génération en cours...";
            progressPct.textContent = `${pct} %`;
            progressBar.style.width = `${pct}%`;

            if (job.status === "completed") {
              cleanup();
              showToast(`Deck généré (${job.cards_generated} exercices) !`, "success");
              await render();
            } else if (job.status === "failed") {
              cleanup();
              genBtn.disabled = false;
              progressBox.classList.add("hidden");
              showToast(job.error || "Échec de la génération IA.", "error", 6500);
            }
          } catch (pollErr) {
            cleanup();
            genBtn.disabled = false;
            showToast(pollErr.message, "error");
          }
        }, 550);
      } catch (err) {
        genBtn.disabled = false;
        progressBox.classList.add("hidden");
        showToast(err.message, "error", 6000);
      }
    });

    container.querySelectorAll("[data-deck-resume]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.deckResume), "resume")
      );
    });
    container.querySelectorAll("[data-deck-full]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.deckFull), "full")
      );
    });
    container.querySelectorAll("[data-deck-errors]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.deckErrors), "errors_only")
      );
    });
    container.querySelectorAll("[data-deck-cards]").forEach((btn) => {
      btn.addEventListener("click", () =>
        openCardsInspectorModal(Number(btn.dataset.deckCards))
      );
    });
    container.querySelectorAll("[data-deck-rename]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const did = Number(btn.dataset.deckRename);
        const target = course.decks.find((x) => x.id === did);
        const newName = await promptModal({
          title: "Renommer le deck",
          label: "Nouveau nom du deck",
          initialValue: target?.title || "",
        });
        if (!newName) return;
        await api.updateDeck(did, { title: newName });
        showToast("Deck renommé.", "success");
        await render();
      });
    });
    container.querySelectorAll("[data-deck-delete]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const did = Number(btn.dataset.deckDelete);
        const target = course.decks.find((x) => x.id === did);
        const ok = await confirmModal({
          title: "Supprimer ce deck ?",
          message: `Le deck « ${target?.title || ""} » et son historique de cartes seront supprimés.`,
          confirmLabel: "Supprimer",
          danger: true,
        });
        if (!ok) return;
        await api.deleteDeck(did);
        showToast("Deck supprimé.", "success");
        await render();
      });
    });

    const saveEditBtn = container.querySelector("#save-course-edit-btn");
    const addFilesWrap = container.querySelector("#detail-add-files-wrap");
    let dropzoneMounted = false;

    const detailStructCtrl = mountStructureVerification(
      container.querySelector("#detail-structure-container"),
      {
        initialMarkdown: course.content,
        initialBlocks: course.structure || null,
        initialSummary: course.structure_summary || null,
        editable: true,
        onChange: (nextMd) => {
          const dirty = nextMd.trim() !== (course.content || "").trim();
          saveEditBtn?.classList.toggle("hidden", !dirty);
        },
      }
    );

    container.querySelector("#toggle-add-files-btn")?.addEventListener("click", () => {
      const hidden = addFilesWrap.classList.toggle("hidden");
      if (!hidden && !dropzoneMounted) {
        dropzoneMounted = true;
        mountDropzone(addFilesWrap, {
          buttonText: "Ajouter des fichiers à ce cours",
          onExtracted: async (res) => {
            const cur = detailStructCtrl.getMarkdown().trim();
            const merged = cur ? `${cur}\n\n${res.combined_text}` : res.combined_text;
            await detailStructCtrl.setContent(merged);
            saveEditBtn?.classList.remove("hidden");
          },
        });
      }
    });

    saveEditBtn?.addEventListener("click", async () => {
      const updated = detailStructCtrl.getMarkdown().trim();
      if (!updated) {
        showToast("Le contenu du cours ne peut pas être vide.", "warning");
        return;
      }
      await api.updateCourse(course.id, { content: updated });
      showToast("Structure et contenu enregistrés.", "success");
      await render();
    });
  }

  async function render() {
    cleanup();
    container.innerHTML = `<div class="loading-screen"><div class="spinner"></div><p>Chargement des cours...</p></div>`;

    try {
      const [foldersRes, coursesRes, settingsRes] = await Promise.all([
        api.listFolders(),
        api.listCourses(),
        api.getSettings(),
      ]);

      const folders = foldersRes.folders || [];
      const allCourses = coursesRes.courses || [];

      if (showImportMode) {
        await renderImportPanel(folders);
        return;
      }

      if (selectedCourseId) {
        try {
          await renderCourseDetail(selectedCourseId, folders, settingsRes, params);
          params = {};
          return;
        } catch {
          selectedCourseId = null;
        }
      }

      let filteredCourses = allCourses;
      if (selectedFolderId === -1) {
        filteredCourses = allCourses.filter((c) => c.folder_id === null);
      } else if (selectedFolderId !== null) {
        filteredCourses = allCourses.filter((c) => c.folder_id === selectedFolderId);
      }

      const activeFolder =
        selectedFolderId && selectedFolderId > 0
          ? folders.find((f) => f.id === selectedFolderId)
          : null;

      container.innerHTML = `
        <div class="page-header">
          <div>
            <h1 class="page-title">Mes cours</h1>
            <p class="page-subtitle">Organisez vos matières, importez vos supports et générez vos decks de révision.</p>
          </div>
          <div class="actions-row">
            <button class="btn btn-secondary" id="new-folder-btn">
              ${icon("folderPlus", 15)}
              <span>Nouveau dossier</span>
            </button>
            <button class="btn btn-primary" id="new-course-btn">
              ${icon("plus", 15)}
              <span>Importer un cours</span>
            </button>
          </div>
        </div>

        <div class="folder-bar">
          <button class="folder-pill ${selectedFolderId === null ? "active" : ""}" data-folder-filter="all">
            Tous les cours (${allCourses.length})
          </button>
          <button class="folder-pill ${selectedFolderId === -1 ? "active" : ""}" data-folder-filter="none">
            Sans dossier (${allCourses.filter((c) => c.folder_id === null).length})
          </button>
          ${folders
            .map(
              (f) => `
            <button class="folder-pill ${selectedFolderId === f.id ? "active" : ""}" data-folder-filter="${f.id}">
              <span class="folder-dot" style="background:${esc(f.color)};"></span>
              <span>${esc(f.name)} (${f.course_count})</span>
            </button>
          `
            )
            .join("")}
        </div>

        ${
          activeFolder
            ? `<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:16px;padding:10px 14px;border-radius:var(--radius-md);background:var(--bg-surface);border:1px solid var(--border-subtle);">
                <div style="display:flex;align-items:center;gap:8px;font-size:13.5px;">
                  <span class="folder-dot" style="background:${esc(activeFolder.color)};"></span>
                  <strong>${esc(activeFolder.name)}</strong>
                </div>
                <div class="actions-row">
                  <button class="btn btn-secondary btn-sm" id="edit-active-folder-btn">${icon("pencil", 12)}<span>Modifier</span></button>
                  <button class="btn btn-danger-soft btn-sm" id="delete-active-folder-btn">${icon("trash", 12)}<span>Supprimer</span></button>
                </div>
              </div>`
            : ""
        }

        ${
          filteredCourses.length
            ? `<div class="grid-courses">
                ${filteredCourses
                  .map((c) => {
                    const total = c.total_cards || 0;
                    const mastered = c.mastered_cards || 0;
                    const pct = total ? Math.round((mastered / total) * 100) : 0;
                    return `
                      <div class="card card-interactive" data-open-course="${c.id}" style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;">
                        <div>
                          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;">
                            ${
                              c.folder_name
                                ? `<span class="badge"><span class="folder-dot" style="background:${esc(c.folder_color || "#4F46E5")};"></span>${esc(c.folder_name)}</span>`
                                : `<span class="badge">Sans dossier</span>`
                            }
                            <span class="badge badge-blue tabular">${c.deck_count || 0} deck(s)</span>
                          </div>
                          <h3 style="margin:0 0 6px;font-size:15.5px;font-weight:600;color:var(--text-primary);">${esc(c.title)}</h3>
                          <p style="margin:0;color:var(--text-secondary);font-size:13px;line-height:1.5;">${esc(c.preview || "")}</p>
                        </div>

                        <div>
                          <div style="display:flex;justify-content:space-between;font-size:12px;color:var(--text-muted);margin-bottom:6px;">
                            <span>${c.word_count} mots</span>
                            <span class="tabular">${total ? `${mastered}/${total} maîtrisées (${pct} %)` : "Aucun deck"}</span>
                          </div>
                          <div class="progress-track">
                            <div class="progress-fill ${pct >= 100 && total > 0 ? "success" : ""}" style="width:${pct}%"></div>
                          </div>
                        </div>
                      </div>
                    `;
                  })
                  .join("")}
              </div>`
            : `<div class="empty-state">
                <div class="empty-state-icon">${icon("bookOpen", 20)}</div>
                <h3>${allCourses.length ? "Aucun cours dans ce dossier" : "Votre bibliothèque est vide"}</h3>
                <p>
                  ${
                    allCourses.length
                      ? "Déplacez un cours dans ce dossier ou importez un nouveau support."
                      : "Importez un cours en PDF, image (JPG/PNG/WEBP), DOCX ou TXT pour commencer à réviser."
                  }
                </p>
                <button class="btn btn-primary" id="empty-import-btn">
                  ${icon("plus", 15)}
                  <span>Importer un cours</span>
                </button>
              </div>`
        }
      `;

      container.querySelector("#new-folder-btn")?.addEventListener("click", () => openFolderModal());
      container.querySelector("#new-course-btn")?.addEventListener("click", () => {
        showImportMode = true;
        render();
      });
      container.querySelector("#empty-import-btn")?.addEventListener("click", () => {
        showImportMode = true;
        render();
      });

      container.querySelectorAll("[data-folder-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const val = btn.dataset.folderFilter;
          selectedFolderId = val === "all" ? null : val === "none" ? -1 : Number(val);
          render();
        });
      });

      container.querySelector("#edit-active-folder-btn")?.addEventListener("click", () => {
        if (activeFolder) openFolderModal(activeFolder);
      });

      container.querySelector("#delete-active-folder-btn")?.addEventListener("click", async () => {
        if (!activeFolder) return;
        const ok = await confirmModal({
          title: "Supprimer ce dossier ?",
          message: `Le dossier « ${activeFolder.name} » sera supprimé. Les cours qu'il contient seront conservés dans « Sans dossier ».`,
          confirmLabel: "Supprimer le dossier",
          danger: true,
        });
        if (!ok) return;
        await api.deleteFolder(activeFolder.id);
        selectedFolderId = null;
        showToast("Dossier supprimé.", "success");
        await render();
      });

      container.querySelectorAll("[data-open-course]").forEach((card) => {
        card.addEventListener("click", () => {
          selectedCourseId = Number(card.dataset.openCourse);
          render();
        });
      });
    } catch (err) {
      showToast(err.message, "error");
      container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  await render();
}
