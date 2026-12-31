/** Vue Révisions — Flashcards recto-verso avec animation 3D et répétition jusqu'à 100 %. */

import { api } from "../api.js";
import { icon } from "../components/icons.js";
import {
  DIFFICULTY_LABELS,
  esc,
  EXERCISE_LABELS,
  formatClock,
  formatDuration,
  showToast,
} from "../components/ui.js";

const LETTERS = ["A", "B", "C", "D"];

const ANGLE_LABELS = {
  definition: "Définition",
  comprehension: "Compréhension",
  date: "Date",
  evenement: "Événement",
  personnage: "Personnage",
  relation: "Relation",
  tableau: "Tableau",
  chronology: "Chronologie",
};

export async function renderStudyView(container, ctx, params = {}) {
  let session = params.session || null;
  let revealed = false;
  let showingBack = false;
  let selectedChoiceIdx = null;
  let selectedTfBool = null;
  let roundTransition = null;
  let elapsedSeconds = session ? session.elapsed_seconds || 0 : 0;
  let timerInterval = null;
  let lastHeartbeatSent = elapsedSeconds;
  let submitting = false;

  const stopTimer = () => {
    if (timerInterval) {
      clearInterval(timerInterval);
      timerInterval = null;
    }
  };

  const syncTimerNow = async () => {
    if (session && session.status === "in_progress" && elapsedSeconds > lastHeartbeatSent) {
      lastHeartbeatSent = elapsedSeconds;
      try {
        await api.heartbeatSession(session.session_id, elapsedSeconds);
      } catch {
        // Silencieux en sortie de vue
      }
    }
  };

  const onKeyDown = (e) => {
    if (!session || session.status !== "in_progress") return;
    if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;

    if (roundTransition) {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        roundTransition = null;
        renderActiveSession();
      }
      return;
    }

    if (!revealed) {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        revealAndFlip();
      }
    } else if (!submitting) {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        toggleFlipSide();
      } else if (e.key === "1" || e.key === "ArrowRight") {
        e.preventDefault();
        handleAnswer(true);
      } else if (e.key === "2" || e.key === "ArrowLeft") {
        e.preventDefault();
        handleAnswer(false);
      }
    }
  };

  ctx.setViewCleanup(() => {
    stopTimer();
    window.removeEventListener("keydown", onKeyDown);
    syncTimerNow();
  });

  window.addEventListener("keydown", onKeyDown);

  function startTimer() {
    stopTimer();
    if (!session || session.status !== "in_progress") return;
    timerInterval = setInterval(() => {
      elapsedSeconds += 1;
      const clockEl = container.querySelector("#study-clock");
      if (clockEl) clockEl.textContent = formatClock(elapsedSeconds);
      if (elapsedSeconds - lastHeartbeatSent >= 10) {
        lastHeartbeatSent = elapsedSeconds;
        api.heartbeatSession(session.session_id, elapsedSeconds).catch(() => {});
      }
    }, 1000);
  }

  function buildVersoHtml(card) {
    let userChoiceFeedback = "";
    if (card.card_type === "qcm" && selectedChoiceIdx !== null) {
      const ok = selectedChoiceIdx === card.correct_choice_index;
      userChoiceFeedback = `
        <div class="feedback-pill ${ok ? "feedback-ok" : "feedback-ko"}">
          ${
            ok
              ? `${icon("check", 14)}<span>Bonne proposition choisie</span>`
              : `${icon("x", 14)}<span>Vous aviez choisi ${LETTERS[selectedChoiceIdx]}</span>`
          }
        </div>
      `;
    } else if (card.card_type === "true_false" && selectedTfBool !== null) {
      const ok = selectedTfBool === card.is_true;
      userChoiceFeedback = `
        <div class="feedback-pill ${ok ? "feedback-ok" : "feedback-ko"}">
          ${
            ok
              ? `${icon("check", 14)}<span>Bonne intuition</span>`
              : `${icon("x", 14)}<span>Vous aviez choisi ${selectedTfBool ? "Vrai" : "Faux"}</span>`
          }
        </div>
      `;
    }

    return `
      <header class="flashcard-header">
        <div class="chip-group" style="align-items:center;">
          <span class="card-index-label">Verso · Réponse</span>
          ${card.is_reversed_presentation ? `<span class="badge badge-violet">${icon("repeat", 11)}<span>Angle inversé</span></span>` : ""}
          ${card.section_label ? `<span class="badge">${esc(card.section_label)}</span>` : ""}
        </div>
        <button type="button" class="btn btn-ghost btn-sm" id="flip-to-front-btn" title="Revoir la question (Espace)">
          ${icon("repeat", 13)}
          <span>Recto</span>
        </button>
      </header>

      <div class="flashcard-body">
        <div class="verso-question-recap">${esc(card.question)}</div>
        ${userChoiceFeedback}
        <div class="answer-panel">
          <div class="answer-label">Réponse attendue</div>
          <div class="answer-text">${esc(card.answer)}</div>
          ${
            card.explanation
              ? `<div class="answer-explanation">${esc(card.explanation)}</div>`
              : ""
          }
          ${
            card.source_excerpt
              ? `<div class="source-quote">Extrait du cours : « ${esc(card.source_excerpt)} »</div>`
              : ""
          }
        </div>
      </div>

      <footer class="flashcard-footer">
        <div class="flashcard-actions">
          <button type="button" class="btn btn-validate-review" id="mark-review-btn">
            ${icon("rotateCcw", 15)}
            <span>À revoir</span>
          </button>
          <button type="button" class="btn btn-validate-know" id="mark-knew-btn">
            ${icon("check", 15)}
            <span>Je savais</span>
          </button>
        </div>
        <div class="study-shortcuts-hint">
          <span><span class="kbd">1</span> ou <span class="kbd">→</span> Je savais</span>
          <span>·</span>
          <span><span class="kbd">2</span> ou <span class="kbd">←</span> À revoir</span>
          <span>·</span>
          <span><span class="kbd">Espace</span> Retourner</span>
        </div>
      </footer>
    `;
  }

  function wireVersoEvents(backFace) {
    backFace.querySelector("#flip-to-front-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleFlipSide();
    });
    backFace.querySelector("#mark-knew-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      handleAnswer(true);
    });
    backFace.querySelector("#mark-review-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      handleAnswer(false);
    });
  }

  function updateFrontQcmHighlights(card) {
    const frontFace = container.querySelector(".flashcard-face--front");
    if (!frontFace || card.card_type !== "qcm") return;
    frontFace.querySelectorAll("[data-qcm-idx]").forEach((btn) => {
      const idx = Number(btn.dataset.qcmIdx);
      btn.disabled = true;
      btn.classList.remove("selected");
      if (idx === card.correct_choice_index) btn.classList.add("correct");
      else if (idx === selectedChoiceIdx) btn.classList.add("wrong");
    });
  }

  function revealAndFlip() {
    if (!session || !session.current_card || revealed) return;
    const card = session.current_card;
    revealed = true;
    showingBack = true;

    const flipper = container.querySelector("#flashcard-flipper");
    const backFace = container.querySelector(".flashcard-face--back");
    if (!flipper || !backFace) {
      renderActiveSession();
      return;
    }

    updateFrontQcmHighlights(card);
    backFace.innerHTML = buildVersoHtml(card);
    wireVersoEvents(backFace);

    // Remplacer le bouton "Révéler" du recto par un bouton "Voir le verso" pour les allers-retours
    const frontFooter = container.querySelector("#front-footer-actions");
    if (frontFooter) {
      frontFooter.innerHTML = `
        <div class="flashcard-actions">
          <button type="button" class="btn btn-reveal" id="flip-to-back-btn">
            ${icon("repeat", 15)}
            <span>Voir la réponse (Verso)</span>
          </button>
        </div>
        <div class="study-shortcuts-hint">
          <span>Cliquez sur la carte ou appuyez sur <span class="kbd">Espace</span> pour retourner</span>
        </div>
      `;
      frontFooter.querySelector("#flip-to-back-btn")?.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleFlipSide();
      });
    }

    requestAnimationFrame(() => {
      flipper.classList.add("is-flipped");
    });
  }

  function toggleFlipSide() {
    if (!revealed) {
      revealAndFlip();
      return;
    }
    const flipper = container.querySelector("#flashcard-flipper");
    if (!flipper) return;
    showingBack = !showingBack;
    flipper.classList.toggle("is-flipped", showingBack);
  }

  async function handleAnswer(knewIt) {
    if (!session || !session.current_card || submitting) return;
    submitting = true;

    const sceneEl = container.querySelector(".flashcard-scene");
    if (sceneEl) {
      sceneEl.classList.add(knewIt ? "exit-success" : "exit-error");
    }

    try {
      const [updated] = await Promise.all([
        api.answerCard(session.session_id, {
          card_id: session.current_card.id,
          knew_it: knewIt,
          elapsed_seconds: elapsedSeconds,
        }),
        new Promise((r) => setTimeout(r, 210)),
      ]);
      session = updated;
      ctx.refreshSidebarBadges?.();
      revealed = false;
      showingBack = false;
      selectedChoiceIdx = null;
      selectedTfBool = null;
      roundTransition = updated.round_transition || null;
      if (session.status === "completed") {
        stopTimer();
      }
      renderActiveSession();
    } catch (err) {
      if (sceneEl) {
        sceneEl.classList.remove("exit-success", "exit-error");
      }
      showToast(err.message || "Erreur lors de la sauvegarde.", "error");
    } finally {
      submitting = false;
    }
  }

  function renderVictoryScreen() {
    const firstTryTotal =
      (session.first_try_correct_count || 0) + (session.first_try_wrong_count || 0);
    const firstTryPct = firstTryTotal
      ? Math.round((session.first_try_correct_count / firstTryTotal) * 100)
      : 100;

    container.innerHTML = `
      <div class="study-stage">
        <div class="victory-card">
          <div class="victory-icon" aria-hidden="true">${icon("award", 26)}</div>
          <span class="badge badge-success" style="margin-bottom:10px;">Objectif atteint : 100 %</span>
          <h1 style="margin:6px 0 8px;font-size:24px;font-weight:650;letter-spacing:-0.02em;color:var(--text-primary);">
            Session maîtrisée à 100 % !
          </h1>
          <p style="margin:0 auto;max-width:460px;color:var(--text-secondary);font-size:13.5px;">
            Toutes les cartes du deck <strong>${esc(session.deck_title)}</strong> (${esc(session.course_title)}) ont été validées.
          </p>

          <div class="victory-metrics">
            <div class="victory-metric">
              <div class="kpi-label" style="justify-content:center;">Cartes validées</div>
              <div class="kpi-value tabular" style="font-size:20px;color:var(--success-text);">${session.mastered_count}/${session.total_cards}</div>
            </div>
            <div class="victory-metric">
              <div class="kpi-label" style="justify-content:center;">Manches</div>
              <div class="kpi-value tabular" style="font-size:20px;color:var(--accent);">${session.round_number}</div>
            </div>
            <div class="victory-metric">
              <div class="kpi-label" style="justify-content:center;">Réussite 1er tour</div>
              <div class="kpi-value tabular" style="font-size:20px;">${firstTryPct} %</div>
            </div>
            <div class="victory-metric">
              <div class="kpi-label" style="justify-content:center;">Temps total</div>
              <div class="kpi-value tabular" style="font-size:20px;">${formatDuration(session.elapsed_seconds)}</div>
            </div>
          </div>

          <div class="actions-row" style="justify-content:center;">
            <button class="btn btn-primary" id="victory-restart-btn">
              ${icon("rotateCcw", 14)}
              <span>Recommencer le deck</span>
            </button>
            <button class="btn btn-secondary" id="victory-stats-btn">
              ${icon("barChart", 14)}
              <span>Statistiques</span>
            </button>
            <button class="btn btn-ghost" id="victory-courses-btn">
              <span>Retour au cours</span>
            </button>
          </div>
        </div>
      </div>
    `;

    container.querySelector("#victory-restart-btn")?.addEventListener("click", () => {
      ctx.startStudy(session.deck_id, "full");
    });
    container.querySelector("#victory-stats-btn")?.addEventListener("click", () => {
      ctx.navigate("stats");
    });
    container.querySelector("#victory-courses-btn")?.addEventListener("click", () => {
      ctx.navigate("courses", { courseId: session.course_id });
    });
  }

  function renderRoundTransition() {
    container.innerHTML = `
      <div class="study-stage">
        <div class="study-topbar">
          <button class="btn btn-ghost btn-sm" id="study-exit-btn">
            ${icon("arrowLeft", 13)}
            <span>Quitter (sauvegardé)</span>
          </button>
          <div class="study-meta-row">
            <span class="badge badge-blue">Manche ${roundTransition.next_round}</span>
            <span class="badge tabular">${icon("clock", 12)}<span id="study-clock">${formatClock(elapsedSeconds)}</span></span>
          </div>
        </div>

        <div class="flashcard-static-card">
          <span class="badge badge-warning">Fin de la manche ${roundTransition.finished_round}</span>
          <h2 style="margin:6px 0 4px;font-size:21px;font-weight:650;color:var(--text-primary);">
            Passage aux cartes à revoir
          </h2>
          <p style="margin:0;max-width:420px;color:var(--text-secondary);font-size:13.5px;">
            Vous avez validé <strong style="color:var(--success-text);">${session.mastered_count}</strong> carte(s) sur ${session.total_cards}.
            Seules les <strong style="color:var(--warning-text);">${roundTransition.cards_to_repeat}</strong> carte(s) restantes reviennent dans la manche ${roundTransition.next_round} (avec inversion recto-verso lorsque pertinent).
          </p>
          <button class="btn btn-primary btn-lg" id="continue-next-round-btn" style="margin-top:10px;">
            <span>Commencer la manche ${roundTransition.next_round} (${roundTransition.cards_to_repeat})</span>
            ${icon("arrowRight", 15)}
          </button>
        </div>
      </div>
    `;

    container.querySelector("#study-exit-btn")?.addEventListener("click", async () => {
      await syncTimerNow();
      stopTimer();
      session = null;
      await renderSelector();
    });
    container.querySelector("#continue-next-round-btn")?.addEventListener("click", () => {
      roundTransition = null;
      renderActiveSession();
    });
  }

  function renderActiveSession() {
    if (!session) return;
    if (session.status === "completed") {
      renderVictoryScreen();
      return;
    }
    if (roundTransition) {
      renderRoundTransition();
      return;
    }

    const card = session.current_card;
    if (!card) {
      renderVictoryScreen();
      return;
    }

    const roundLabel =
      session.round_number === 1
        ? "Manche 1"
        : `Manche ${session.round_number} · Rattrapage`;

    const cardNumberInRound = (session.round_done || 0) + 1;
    const roundTotalCards = Math.max(cardNumberInRound, session.round_total || session.remaining_in_round);
    const angleLabel = card.angle_tag ? (ANGLE_LABELS[card.angle_tag] || "") : "";

    let interactiveBodyHtml = "";
    if (card.card_type === "qcm" && card.choices?.length) {
      interactiveBodyHtml = `
        <div class="qcm-options">
          ${card.choices
            .map(
              (choice, idx) => `
              <button type="button" class="qcm-option" data-qcm-idx="${idx}">
                <span class="qcm-letter">${LETTERS[idx] || idx + 1}</span>
                <span>${esc(choice)}</span>
              </button>
            `
            )
            .join("")}
        </div>
      `;
    } else if (card.card_type === "true_false") {
      interactiveBodyHtml = `
        <div class="tf-buttons">
          <button type="button" class="btn btn-secondary btn-lg" data-tf-val="true">Vrai</button>
          <button type="button" class="btn btn-secondary btn-lg" data-tf-val="false">Faux</button>
        </div>
      `;
    } else if (card.card_type === "open") {
      interactiveBodyHtml = `
        <div class="open-note-wrap">
          <textarea class="textarea" style="min-height:80px;" placeholder="Formulez votre réponse mentalement ou prenez une note rapide (optionnel)..."></textarea>
        </div>
      `;
    }

    container.innerHTML = `
      <div class="study-stage">
        <div class="study-topbar">
          <div class="study-deck-info">
            <button class="btn btn-ghost btn-sm" id="study-exit-btn">
              ${icon("arrowLeft", 14)}
              <span>Mes decks</span>
            </button>
            <div style="min-width:0;">
              <div class="study-deck-course">${esc(session.course_title)}</div>
              <div class="study-deck-title">${esc(session.deck_title)}</div>
            </div>
          </div>
          <div class="study-meta-row">
            <span class="badge badge-blue">${roundLabel}</span>
            <span class="badge tabular">
              ${icon("clock", 12)}
              <span id="study-clock">${formatClock(elapsedSeconds)}</span>
            </span>
          </div>
        </div>

        <div class="study-progress-wrap">
          <div class="study-progress-meta">
            <span>
              <strong>${session.mastered_count} / ${session.total_cards}</strong> maîtrisées
              <span class="tabular" style="color:var(--text-muted);">(${session.progress_percent} %)</span>
            </span>
            <span class="tabular">
              <strong>${session.remaining_in_round}</strong> restante(s) dans la manche
              ${session.error_pile_count > 0 ? ` · <strong style="color:var(--warning-text);">${session.error_pile_count}</strong> à revoir` : ""}
            </span>
          </div>
          <div class="progress-track">
            <div class="progress-fill ${session.progress_percent >= 100 ? "success" : ""}" style="width:${session.progress_percent}%"></div>
          </div>
        </div>

        <div class="flashcard-scene">
          <div id="flashcard-flipper" class="flashcard-flipper">
            <!-- RECTO (Question uniquement — aucune réponse présente dans le DOM avant révélation) -->
            <article class="flashcard-face flashcard-face--front" title="Cliquez pour retourner la carte">
              <header class="flashcard-header">
                <div class="chip-group" style="align-items:center;">
                  <span class="card-index-label tabular">Carte ${cardNumberInRound} / ${roundTotalCards}</span>
                  <span class="badge badge-blue">${esc(EXERCISE_LABELS[card.card_type] || card.card_type)}</span>
                  ${angleLabel && angleLabel !== EXERCISE_LABELS[card.card_type] ? `<span class="badge">${esc(angleLabel)}</span>` : ""}
                  <span class="badge">${esc(DIFFICULTY_LABELS[card.difficulty] || card.difficulty)}</span>
                </div>
                <div class="chip-group" style="align-items:center;">
                  ${card.is_reversed_presentation ? `<span class="badge badge-violet">${icon("repeat", 11)}<span>Angle inversé</span></span>` : ""}
                  ${card.section_label ? `<span class="badge">${esc(card.section_label)}</span>` : ""}
                  ${
                    card.error_count > 0
                      ? `<span class="badge badge-warning">Revue (${card.error_count}×)</span>`
                      : ""
                  }
                </div>
              </header>

              <div class="flashcard-body">
                <span class="face-side-pill">Recto · Question</span>
                <h2 class="flashcard-question">${esc(card.question)}</h2>
                ${interactiveBodyHtml}
              </div>

              <footer class="flashcard-footer" id="front-footer-actions">
                <div class="flashcard-actions">
                  <button type="button" class="btn btn-reveal" id="reveal-answer-btn">
                    ${icon("eye", 15)}
                    <span>Révéler la réponse</span>
                  </button>
                </div>
                <div class="study-shortcuts-hint">
                  <span>Cliquez sur la carte ou appuyez sur</span>
                  <span class="kbd">Espace</span>
                </div>
              </footer>
            </article>

            <!-- VERSO (Injecté uniquement lorsque l'utilisateur révèle la réponse) -->
            <article class="flashcard-face flashcard-face--back" aria-live="polite"></article>
          </div>
        </div>
      </div>
    `;

    container.querySelector("#study-exit-btn")?.addEventListener("click", async () => {
      await syncTimerNow();
      stopTimer();
      session = null;
      await renderSelector();
    });

    const frontFace = container.querySelector(".flashcard-face--front");
    const backFace = container.querySelector(".flashcard-face--back");

    frontFace?.addEventListener("click", (e) => {
      if (e.target.closest("button, textarea, input, select, a")) return;
      toggleFlipSide();
    });

    backFace?.addEventListener("click", (e) => {
      if (e.target.closest("button, textarea, input, select, a")) return;
      toggleFlipSide();
    });

    container.querySelector("#reveal-answer-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      revealAndFlip();
    });

    container.querySelectorAll("[data-qcm-idx]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        selectedChoiceIdx = Number(btn.dataset.qcmIdx);
        revealAndFlip();
      });
    });

    container.querySelectorAll("[data-tf-val]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        selectedTfBool = btn.dataset.tfVal === "true";
        revealAndFlip();
      });
    });
  }

  async function renderSelector() {
    stopTimer();
    container.innerHTML = `<div class="loading-screen"><div class="spinner"></div><p>Chargement des révisions...</p></div>`;
    try {
      const [activeRes, decksRes] = await Promise.all([
        api.getActiveSessions(),
        api.listDecks(),
      ]);
      const activeSessions = activeRes.sessions || [];
      const decks = decksRes.decks || [];

      container.innerHTML = `
        <div class="page-header">
          <div>
            <h1 class="page-title">Révisions</h1>
            <p class="page-subtitle">Flashcards recto-verso interactives et répétition ciblée jusqu'à 100 % de maîtrise.</p>
          </div>
          <button class="btn btn-secondary" id="study-goto-courses">
            ${icon("bookOpen", 14)}
            <span>Gérer mes cours</span>
          </button>
        </div>

        ${
          activeSessions.length
            ? `<section style="margin-bottom:26px;">
                <h2 class="section-title">Sessions en cours à reprendre</h2>
                <div class="grid-2">
                  ${activeSessions
                    .map(
                      (s) => `
                    <div class="card card-highlight">
                      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin-bottom:8px;">
                        <div>
                          <div style="font-size:12px;color:var(--text-muted);font-weight:500;">${esc(s.course_title)}</div>
                          <div style="font-weight:600;font-size:15.5px;color:var(--text-primary);">${esc(s.deck_title)}</div>
                        </div>
                        <span class="badge badge-blue">Manche ${s.round_number}</span>
                      </div>
                      <div style="display:flex;justify-content:space-between;font-size:12.5px;color:var(--text-secondary);margin-bottom:8px;">
                        <span>${s.mastered_count}/${s.total_cards} maîtrisées · ${s.remaining_in_round} restante(s)</span>
                        <span class="tabular">${formatDuration(s.elapsed_seconds)}</span>
                      </div>
                      <div class="progress-track" style="margin-bottom:14px;">
                        <div class="progress-fill" style="width:${s.progress_percent}%"></div>
                      </div>
                      <button class="btn btn-primary btn-sm" data-sel-resume="${s.deck_id}">
                        ${icon("play", 13)}
                        <span>Reprendre</span>
                      </button>
                    </div>
                  `
                    )
                    .join("")}
                </div>
              </section>`
            : ""
        }

        <section>
          <h2 class="section-title">Tous vos decks</h2>
          ${
            decks.length
              ? `<div class="grid-courses">
                  ${decks
                    .map((d) => {
                      const errCount = d.to_review_cards || d.error_history_cards || 0;
                      return `
                        <div class="card" style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;">
                          <div>
                            <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:8px;">
                              <span class="badge badge-blue">${esc(d.course_title)}</span>
                              <span class="badge tabular">${d.total_cards} cartes</span>
                            </div>
                            <div style="font-weight:600;font-size:15.5px;margin-bottom:8px;color:var(--text-primary);">${esc(d.title)}</div>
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
                                ? `<button class="btn btn-primary btn-sm" data-sel-resume="${d.id}">${icon("play", 13)}<span>Reprendre (M${d.active_session_round || 1})</span></button>`
                                : ""
                            }
                            <button class="btn ${d.active_session_id ? "btn-secondary" : "btn-primary"} btn-sm" data-sel-full="${d.id}">
                              ${icon("play", 13)}
                              <span>${d.active_session_id ? "Recommencer" : "Réviser le deck"}</span>
                            </button>
                            ${
                              errCount > 0
                                ? `<button class="btn btn-warning-soft btn-sm" data-sel-errors="${d.id}">${icon("rotateCcw", 12)}<span>Erreurs (${errCount})</span></button>`
                                : ""
                            }
                          </div>
                        </div>
                      `;
                    })
                    .join("")}
                </div>`
              : `<div class="empty-state">
                  <div class="empty-state-icon">${icon("layers", 20)}</div>
                  <h3>Aucun deck disponible</h3>
                  <p>Importez un cours et générez un premier deck d'exercices pour lancer une session de révision.</p>
                  <button class="btn btn-primary" id="study-empty-import">
                    ${icon("plus", 15)}
                    <span>Importer un cours</span>
                  </button>
                </div>`
          }
        </section>
      `;

      container.querySelector("#study-goto-courses")?.addEventListener("click", () => {
        ctx.navigate("courses");
      });
      container.querySelector("#study-empty-import")?.addEventListener("click", () => {
        ctx.navigate("courses", { openImport: true });
      });
      container.querySelectorAll("[data-sel-resume]").forEach((btn) => {
        btn.addEventListener("click", () =>
          ctx.startStudy(Number(btn.dataset.selResume), "resume")
        );
      });
      container.querySelectorAll("[data-sel-full]").forEach((btn) => {
        btn.addEventListener("click", () =>
          ctx.startStudy(Number(btn.dataset.selFull), "full")
        );
      });
      container.querySelectorAll("[data-sel-errors]").forEach((btn) => {
        btn.addEventListener("click", () =>
          ctx.startStudy(Number(btn.dataset.selErrors), "errors_only")
        );
      });
    } catch (err) {
      showToast(err.message, "error");
      container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  if (session) {
    startTimer();
    renderActiveSession();
  } else {
    await renderSelector();
  }
}
