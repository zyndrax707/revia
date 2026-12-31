/** Vue Accueil — Aperçu rapide, reprise de sessions, import rapide et derniers decks. */

import { api } from "../api.js";
import { mountDropzone } from "../components/dropzone.js";
import { icon } from "../components/icons.js";
import {
  esc,
  EXERCISE_LABELS,
  formatDuration,
  showToast,
} from "../components/ui.js";

export async function renderHomeView(container, ctx) {
  container.innerHTML = `
    <div class="loading-screen"><div class="spinner"></div><p>Chargement de l'accueil...</p></div>
  `;

  try {
    const [stats, activeData, decksData] = await Promise.all([
      api.getStats(),
      api.getActiveSessions(),
      api.listDecks(),
    ]);

    const summary = stats.summary || {};
    const activeSessions = activeData.sessions || [];
    const decks = decksData.decks || [];
    const recentDecks = decks.slice(0, 6);

    const activeHtml = activeSessions.length
      ? `
        <section style="margin-bottom:26px;">
          <h2 class="section-title">
            <span style="color:var(--accent);display:inline-flex;">${icon("play", 15)}</span>
            <span>Session(s) interrompue(s) à reprendre</span>
          </h2>
          <div class="grid-2">
            ${activeSessions
              .map(
                (s) => `
              <div class="card card-highlight">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:10px;">
                  <div style="min-width:0;">
                    <div style="font-size:12px;color:var(--text-muted);font-weight:500;">${esc(s.course_title)}</div>
                    <div style="font-size:15.5px;font-weight:600;margin-top:2px;color:var(--text-primary);">${esc(s.deck_title)}</div>
                  </div>
                  <span class="badge badge-blue">Manche ${s.round_number}</span>
                </div>
                <div style="display:flex;justify-content:space-between;font-size:12.5px;color:var(--text-secondary);margin-bottom:8px;">
                  <span>${s.mastered_count} / ${s.total_cards} maîtrisées</span>
                  <span class="tabular">${s.progress_percent} % · ${formatDuration(s.elapsed_seconds)}</span>
                </div>
                <div class="progress-track" style="margin-bottom:14px;">
                  <div class="progress-fill" style="width:${s.progress_percent}%"></div>
                </div>
                <div class="actions-row">
                  <button class="btn btn-primary btn-sm" data-resume-deck="${s.deck_id}">
                    ${icon("play", 13)}
                    <span>Reprendre</span>
                  </button>
                  <button class="btn btn-secondary btn-sm" data-open-course="${s.course_id}">
                    <span>Voir le cours</span>
                  </button>
                </div>
              </div>
            `
              )
              .join("")}
          </div>
        </section>
      `
      : "";

    const decksHtml = recentDecks.length
      ? `
        <div class="grid-courses">
          ${recentDecks
            .map((d) => {
              const hasErrors = d.to_review_cards > 0 || d.error_history_cards > 0;
              return `
                <div class="card card-interactive" style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;cursor:default;">
                  <div>
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
                      <span class="badge badge-blue">${esc(d.course_title)}</span>
                      <span class="badge tabular">${d.total_cards} cartes</span>
                    </div>
                    <div style="font-weight:600;font-size:15.5px;margin-bottom:8px;color:var(--text-primary);">${esc(d.title)}</div>
                    <div class="chip-group" style="margin-bottom:12px;">
                      ${(d.exercise_types || [])
                        .map((t) => `<span class="badge">${esc(EXERCISE_LABELS[t] || t)}</span>`)
                        .join("")}
                    </div>
                    <div style="display:flex;justify-content:space-between;font-size:12px;color:var(--text-secondary);margin-bottom:6px;">
                      <span>Maîtrise : ${d.mastered_cards}/${d.total_cards}</span>
                      <span class="tabular">${d.progress_percent} %</span>
                    </div>
                    <div class="progress-track">
                      <div class="progress-fill ${d.progress_percent >= 100 ? "success" : ""}" style="width:${d.progress_percent}%"></div>
                    </div>
                  </div>
                  <div class="actions-row">
                    ${
                      d.active_session_id
                        ? `<button class="btn btn-primary btn-sm" data-resume-deck="${d.id}">${icon("play", 13)}<span>Reprendre (M${d.active_session_round || 1})</span></button>`
                        : `<button class="btn btn-primary btn-sm" data-start-deck="${d.id}">${icon("play", 13)}<span>Réviser</span></button>`
                    }
                    ${
                      hasErrors
                        ? `<button class="btn btn-warning-soft btn-sm" data-errors-deck="${d.id}">${icon("rotateCcw", 13)}<span>Erreurs (${d.to_review_cards || d.error_history_cards})</span></button>`
                        : ""
                    }
                  </div>
                </div>
              `;
            })
            .join("")}
        </div>
      `
      : `
        <div class="empty-state">
          <div class="empty-state-icon">${icon("layers", 20)}</div>
          <h3>Aucun deck généré pour le moment</h3>
          <p>
            Importez votre premier cours ci-dessus (PDF, scan, image, DOCX ou TXT) pour extraire son contenu localement et créer vos flashcards.
          </p>
          <button class="btn btn-primary" id="home-goto-import">
            ${icon("plus", 15)}
            <span>Importer mon premier cours</span>
          </button>
        </div>
      `;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Accueil</h1>
          <p class="page-subtitle">Espace de révision local — vos cours, exercices et progrès restent sur cet appareil.</p>
        </div>
        <div class="actions-row">
          <button class="btn btn-secondary" id="home-new-course-btn">
            ${icon("upload", 15)}
            <span>Importer un cours</span>
          </button>
          <button class="btn btn-primary" id="home-study-btn">
            ${icon("layers", 15)}
            <span>Centre de révision</span>
          </button>
        </div>
      </div>

      <section class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Cartes maîtrisées</span>
            <span style="color:var(--success);">${icon("checkCircle", 15)}</span>
          </div>
          <div class="kpi-value tabular">${summary.mastered_cards || 0}</div>
          <div class="kpi-hint">sur ${summary.total_cards || 0} cartes au total</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Cartes à revoir</span>
            <span style="color:var(--warning);">${icon("rotateCcw", 15)}</span>
          </div>
          <div class="kpi-value tabular">${summary.to_review_cards || 0}</div>
          <div class="kpi-hint">en attente de validation</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Taux de réussite</span>
            <span style="color:var(--accent);">${icon("award", 15)}</span>
          </div>
          <div class="kpi-value tabular">${summary.success_rate_percent || 0} %</div>
          <div class="kpi-hint">${summary.total_attempts || 0} réponse(s) enregistrée(s)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Temps passé à réviser</span>
            <span style="color:var(--text-muted);">${icon("clock", 15)}</span>
          </div>
          <div class="kpi-value tabular">${formatDuration(summary.total_study_seconds || 0)}</div>
          <div class="kpi-hint">${summary.completed_sessions || 0} session(s) à 100 %</div>
        </div>
      </section>

      ${activeHtml}

      <section style="margin-bottom:28px;">
        <h2 class="section-title">
          <span style="color:var(--text-muted);display:inline-flex;">${icon("fileText", 15)}</span>
          <span>Importation rapide de cours</span>
        </h2>
        <div id="home-dropzone"></div>
      </section>

      <section>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
          <h2 class="section-title" style="margin:0;">Decks récents</h2>
          ${
            decks.length
              ? `<button class="btn btn-ghost btn-sm" id="home-all-courses"><span>Tous mes cours</span>${icon("arrowRight", 13)}</button>`
              : ""
          }
        </div>
        ${decksHtml}
      </section>
    `;

    mountDropzone(container.querySelector("#home-dropzone"), {
      buttonText: "Choisir des fichiers de cours",
      onExtracted: (result) => {
        ctx.state.pendingImport = result;
        ctx.navigate("courses", { openImport: true });
      },
    });

    container.querySelector("#home-new-course-btn")?.addEventListener("click", () => {
      ctx.navigate("courses", { openImport: true });
    });
    container.querySelector("#home-goto-import")?.addEventListener("click", () => {
      ctx.navigate("courses", { openImport: true });
    });
    container.querySelector("#home-study-btn")?.addEventListener("click", () => {
      ctx.navigate("study");
    });
    container.querySelector("#home-all-courses")?.addEventListener("click", () => {
      ctx.navigate("courses");
    });

    container.querySelectorAll("[data-resume-deck]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.resumeDeck), "resume")
      );
    });
    container.querySelectorAll("[data-start-deck]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.startDeck), "full")
      );
    });
    container.querySelectorAll("[data-errors-deck]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.errorsDeck), "errors_only")
      );
    });
    container.querySelectorAll("[data-open-course]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.navigate("courses", { courseId: Number(btn.dataset.openCourse) })
      );
    });
  } catch (err) {
    showToast(err.message || "Impossible de charger l'accueil.", "error");
    container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
  }
}
