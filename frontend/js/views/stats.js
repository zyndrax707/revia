/** Vue Statistiques — Progression globale, par cours, erreurs fréquentes et historique. */

import { api } from "../api.js";
import { icon } from "../components/icons.js";
import {
  esc,
  EXERCISE_LABELS,
  formatDate,
  formatDuration,
  showToast,
} from "../components/ui.js";

export async function renderStatsView(container, ctx) {
  container.innerHTML = `<div class="loading-screen"><div class="spinner"></div><p>Calcul des statistiques...</p></div>`;

  try {
    const data = await api.getStats();
    const s = data.summary || {};
    const courses = data.course_progress || [];
    const sessions = data.sessions_history || [];
    const errors = data.frequent_errors || [];

    const coursesHtml = courses.length
      ? courses
          .map(
            (c) => `
          <div style="padding:14px 0;border-bottom:1px solid #F1F2F4;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
              <div style="display:flex;align-items:center;gap:8px;">
                ${
                  c.folder_name
                    ? `<span class="badge"><span class="folder-dot" style="background:${esc(c.folder_color || "#4F46E5")};"></span>${esc(c.folder_name)}</span>`
                    : ""
                }
                <strong style="font-size:14.5px;font-weight:600;color:var(--text-primary);">${esc(c.title)}</strong>
              </div>
              <div style="display:flex;align-items:center;gap:12px;font-size:12.5px;color:var(--text-secondary);">
                <span class="tabular">${c.mastered_cards}/${c.total_cards} maîtrisées</span>
                <span class="tabular">${formatDuration(c.study_seconds)}</span>
                <button class="btn btn-secondary btn-sm" data-stats-course="${c.course_id}">Ouvrir</button>
              </div>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${c.progress_percent >= 100 && c.total_cards > 0 ? "success" : ""}" style="width:${c.progress_percent}%"></div>
            </div>
          </div>
        `
          )
          .join("")
      : `<p style="color:var(--text-muted);margin:0;font-size:13.5px;">Aucun cours enregistré pour l'instant.</p>`;

    const errorsHtml = errors.length
      ? `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Question</th>
                <th>Cours / Deck</th>
                <th>Erreurs</th>
                <th>Statut</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${errors
                .map(
                  (e) => `
                <tr>
                  <td style="max-width:340px;">
                    <div style="font-weight:500;color:var(--text-primary);">${esc(e.question)}</div>
                    <div class="hidden" id="err-ans-${e.id}" style="margin-top:8px;padding:8px 10px;border-radius:7px;background:var(--bg-subtle);border:1px solid var(--border-subtle);color:var(--text-secondary);font-size:13px;">
                      ${esc(e.answer)}
                    </div>
                  </td>
                  <td>
                    <div style="font-size:13px;font-weight:500;color:var(--text-primary);">${esc(e.course_title)}</div>
                    <div style="font-size:12px;color:var(--text-muted);">${esc(e.deck_title)} · ${esc(EXERCISE_LABELS[e.card_type] || e.card_type)}</div>
                  </td>
                  <td><span class="badge badge-danger tabular">${e.error_count}×</span></td>
                  <td>
                    <span class="badge ${e.status === "mastered" ? "badge-success" : "badge-warning"}">
                      ${e.status === "mastered" ? "Maîtrisée" : "À revoir"}
                    </span>
                  </td>
                  <td>
                    <div class="actions-row" style="flex-wrap:nowrap;">
                      <button class="btn btn-ghost btn-sm" data-toggle-ans="${e.id}">
                        ${icon("eye", 13)}
                        <span>Réponse</span>
                      </button>
                      <button class="btn btn-warning-soft btn-sm" data-errors-deck="${e.deck_id}">
                        ${icon("rotateCcw", 12)}
                        <span>Revoir</span>
                      </button>
                    </div>
                  </td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `
      : `<p style="color:var(--text-muted);margin:0;font-size:13.5px;">Aucune erreur enregistrée jusqu'ici.</p>`;

    const historyHtml = sessions.length
      ? `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Deck & Cours</th>
                <th>Mode</th>
                <th>Manche</th>
                <th>Réussite</th>
                <th>Durée</th>
                <th>État</th>
              </tr>
            </thead>
            <tbody>
              ${sessions
                .map((sess) => {
                  const statusBadge =
                    sess.status === "completed"
                      ? `<span class="badge badge-success">100 % Terminée</span>`
                      : sess.status === "in_progress"
                      ? `<button class="btn btn-primary btn-sm" data-resume-deck="${sess.deck_id}">${icon("play", 12)}<span>Reprendre (${sess.mastered_count}/${sess.total_cards})</span></button>`
                      : `<span class="badge">Interrompue</span>`;
                  return `
                    <tr>
                      <td class="tabular" style="white-space:nowrap;font-size:12.5px;color:var(--text-muted);">
                        ${formatDate(sess.updated_at || sess.started_at)}
                      </td>
                      <td>
                        <div style="font-weight:500;color:var(--text-primary);">${esc(sess.deck_title)}</div>
                        <div style="font-size:12px;color:var(--text-muted);">${esc(sess.course_title)}</div>
                      </td>
                      <td><span class="badge">${sess.mode === "errors_only" ? "Erreurs" : "Complet"}</span></td>
                      <td class="tabular">M${sess.round_number}</td>
                      <td class="tabular">${sess.accuracy_percent} % (${sess.correct_attempts}/${sess.attempts_count})</td>
                      <td class="tabular">${formatDuration(sess.elapsed_seconds)}</td>
                      <td>${statusBadge}</td>
                    </tr>
                  `;
                })
                .join("")}
            </tbody>
          </table>
        </div>
      `
      : `<p style="color:var(--text-muted);margin:0;font-size:13.5px;">Aucune session de révision enregistrée pour le moment.</p>`;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Statistiques et progression</h1>
          <p class="page-subtitle">Toutes vos performances sont sauvegardées durablement dans SQLite sur cet appareil.</p>
        </div>
      </div>

      <section class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Cartes maîtrisées</span>
            <span style="color:var(--success);">${icon("checkCircle", 15)}</span>
          </div>
          <div class="kpi-value tabular">${s.mastered_cards || 0}</div>
          <div class="kpi-hint">${s.mastery_rate_percent || 0} % du total (${s.total_cards || 0})</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Cartes à revoir</span>
            <span style="color:var(--warning);">${icon("rotateCcw", 15)}</span>
          </div>
          <div class="kpi-value tabular">${s.to_review_cards || 0}</div>
          <div class="kpi-hint">${s.unseen_cards || 0} non encore révisée(s)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Pourcentage de réussite</span>
            <span style="color:var(--accent);">${icon("award", 15)}</span>
          </div>
          <div class="kpi-value tabular">${s.success_rate_percent || 0} %</div>
          <div class="kpi-hint">${s.total_correct || 0} bonnes / ${s.total_attempts || 0} réponses</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">
            <span>Temps passé à réviser</span>
            <span style="color:var(--text-muted);">${icon("clock", 15)}</span>
          </div>
          <div class="kpi-value tabular">${formatDuration(s.total_study_seconds || 0)}</div>
          <div class="kpi-hint">${s.completed_sessions || 0} / ${s.total_sessions || 0} sessions terminées</div>
        </div>
      </section>

      <section class="card" style="margin-bottom:18px;">
        <h2 class="section-title">Progression par cours</h2>
        ${coursesHtml}
      </section>

      <section class="card" style="margin-bottom:18px;">
        <h2 class="section-title">Erreurs fréquentes</h2>
        ${errorsHtml}
      </section>

      <section class="card">
        <h2 class="section-title">Historique des sessions</h2>
        ${historyHtml}
      </section>
    `;

    container.querySelectorAll("[data-stats-course]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.navigate("courses", { courseId: Number(btn.dataset.statsCourse) })
      );
    });
    container.querySelectorAll("[data-toggle-ans]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const el = container.querySelector(`#err-ans-${btn.dataset.toggleAns}`);
        if (!el) return;
        const hidden = el.classList.toggle("hidden");
        const span = btn.querySelector("span");
        if (span) span.textContent = hidden ? "Réponse" : "Masquer";
      });
    });
    container.querySelectorAll("[data-errors-deck]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.errorsDeck), "errors_only")
      );
    });
    container.querySelectorAll("[data-resume-deck]").forEach((btn) => {
      btn.addEventListener("click", () =>
        ctx.startStudy(Number(btn.dataset.resumeDeck), "resume")
      );
    });
  } catch (err) {
    showToast(err.message, "error");
    container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
  }
}
