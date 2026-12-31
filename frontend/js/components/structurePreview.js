/** Composant d'aperçu et d'édition structurée (titres, paragraphes, listes, tableaux) avant génération. */

import { api } from "../api.js";
import { icon } from "./icons.js";
import { closeModal, esc, openModal, showToast } from "./ui.js";

function rebuildMarkdownFromBlocks(blocks) {
  return blocks
    .map((b) => (b.raw || "").trim())
    .filter(Boolean)
    .join("\n\n");
}

function serializeTableRaw(headers, rows) {
  const clean = (v) => String(v || "").replace(/\|/g, "/").replace(/\s+/g, " ").trim();
  const hLine = "| " + headers.map((h, i) => clean(h) || `Col ${i + 1}`).join(" | ") + " |";
  const sep = "| " + headers.map(() => "---").join(" | ") + " |";
  const rLines = rows.map(
    (r) => "| " + headers.map((_, ci) => clean(r[ci] || "")).join(" | ") + " |"
  );
  return [hLine, sep, ...rLines].join("\n");
}

export function mountStructureVerification(
  container,
  {
    initialMarkdown = "",
    initialBlocks = null,
    initialSummary = null,
    editable = true,
    onChange = null,
  } = {}
) {
  if (!container) return { getMarkdown: () => initialMarkdown };

  let currentMarkdown = initialMarkdown || "";
  let blocks = Array.isArray(initialBlocks) ? initialBlocks : [];
  let summary = initialSummary || { headings: 0, paragraphs: 0, lists: 0, tables: 0 };
  let mode = "structured"; // "structured" | "raw"

  function notifyChange() {
    if (onChange) onChange(currentMarkdown, { blocks, summary });
  }

  async function syncFromMarkdown(md) {
    currentMarkdown = md || "";
    try {
      const res = await api.parseStructure(currentMarkdown);
      blocks = res.structure || [];
      summary = res.structure_summary || { headings: 0, paragraphs: 0, lists: 0, tables: 0 };
    } catch {
      blocks = [];
    }
    notifyChange();
  }

  function openBlockEditor(index) {
    const blk = blocks[index];
    if (!blk) return;

    if (blk.type === "table") {
      const headers = [...(blk.headers || [])];
      const rows = (blk.rows || []).map((r) => [...r]);

      openModal({
        title: "Modifier le tableau extrait",
        wide: true,
        bodyHtml: `
          <p style="margin:0 0 12px;font-size:13px;color:var(--text-secondary);">
            Vérifiez ou corrigez les cellules pour garantir des relations fiables entre colonnes et lignes.
          </p>
          <div class="table-wrap" style="border:1px solid var(--border-subtle);border-radius:var(--radius-md);margin-bottom:14px;">
            <table class="data-table" id="modal-table-editor">
              <thead>
                <tr>
                  ${headers
                    .map(
                      (h, ci) =>
                        `<th><input class="input" data-th-idx="${ci}" value="${esc(h)}" style="font-weight:600;padding:5px 8px;font-size:12.5px;" /></th>`
                    )
                    .join("")}
                </tr>
              </thead>
              <tbody>
                ${rows
                  .map(
                    (row, ri) => `
                  <tr>
                    ${headers
                      .map(
                        (_, ci) =>
                          `<td><input class="input" data-td-r="${ri}" data-td-c="${ci}" value="${esc(row[ci] || "")}" style="padding:5px 8px;font-size:12.5px;" /></td>`
                      )
                      .join("")}
                  </tr>
                `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-secondary" id="tbl-edit-cancel">Annuler</button>
            <button type="button" class="btn btn-primary" id="tbl-edit-save">Appliquer au cours</button>
          </div>
        `,
        onMount: (root) => {
          root.querySelector("#tbl-edit-cancel")?.addEventListener("click", closeModal);
          root.querySelector("#tbl-edit-save")?.addEventListener("click", async () => {
            const newHeaders = headers.map((_, ci) =>
              (root.querySelector(`[data-th-idx="${ci}"]`)?.value || "").trim()
            );
            const newRows = rows.map((_, ri) =>
              headers.map((_, ci) =>
                (root.querySelector(`[data-td-r="${ri}"][data-td-c="${ci}"]`)?.value || "").trim()
              )
            );
            blk.headers = newHeaders;
            blk.rows = newRows;
            blk.raw = serializeTableRaw(newHeaders, newRows);
            currentMarkdown = rebuildMarkdownFromBlocks(blocks);
            closeModal();
            await syncFromMarkdown(currentMarkdown);
            render();
            showToast("Tableau mis à jour.", "success");
          });
        },
      });
      return;
    }

    openModal({
      title: blk.type === "heading" ? "Modifier le titre" : blk.type === "list" ? "Modifier la liste" : "Modifier le paragraphe",
      bodyHtml: `
        <div class="form-group">
          <label class="form-label">Contenu du bloc (syntaxe Markdown acceptée)</label>
          <textarea id="blk-edit-area" class="textarea" style="min-height:140px;">${esc(blk.raw || "")}</textarea>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-secondary" id="blk-edit-cancel">Annuler</button>
          <button type="button" class="btn btn-primary" id="blk-edit-save">Enregistrer</button>
        </div>
      `,
      onMount: (root) => {
        const area = root.querySelector("#blk-edit-area");
        setTimeout(() => area?.focus(), 30);
        root.querySelector("#blk-edit-cancel")?.addEventListener("click", closeModal);
        root.querySelector("#blk-edit-save")?.addEventListener("click", async () => {
          const nextRaw = (area?.value || "").trim();
          if (!nextRaw) {
            blocks.splice(index, 1);
          } else {
            blk.raw = nextRaw;
          }
          currentMarkdown = rebuildMarkdownFromBlocks(blocks);
          closeModal();
          await syncFromMarkdown(currentMarkdown);
          render();
        });
      },
    });
  }

  function renderBlockHtml(blk, idx) {
    if (blk.type === "page_break") {
      return `
        <div class="struct-page-sep">
          <span>Page ${blk.page}</span>
        </div>
      `;
    }

    const actions = editable
      ? `
        <div class="struct-block-actions">
          <button type="button" class="icon-btn" title="Modifier ce bloc" data-blk-edit="${idx}">${icon("pencil", 13)}</button>
          <button type="button" class="icon-btn" title="Supprimer ce bloc" data-blk-del="${idx}" style="color:var(--danger-text);">${icon("trash", 13)}</button>
        </div>
      `
      : "";

    if (blk.type === "heading") {
      const lvl = Math.min(3, Math.max(1, blk.level || 1));
      return `
        <div class="struct-block struct-heading struct-h${lvl}">
          <div class="struct-block-main">
            <span class="struct-type-tag">H${lvl}</span>
            <h${lvl + 1} class="struct-heading-text">${esc(blk.text)}</h${lvl + 1}>
          </div>
          ${actions}
        </div>
      `;
    }

    if (blk.type === "table") {
      const headers = blk.headers || [];
      const rows = blk.rows || [];
      return `
        <div class="struct-block struct-table-block">
          <div class="struct-block-top">
            <span class="badge badge-blue">${icon("table", 12)}<span>Tableau · ${rows.length} ligne(s) × ${headers.length} col.</span></span>
            ${actions}
          </div>
          <div class="table-wrap" style="margin-top:8px;">
            <table class="struct-table">
              <thead>
                <tr>${headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr>
              </thead>
              <tbody>
                ${rows
                  .map(
                    (row) =>
                      `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join("")}</tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    if (blk.type === "list") {
      const tag = blk.ordered ? "ol" : "ul";
      return `
        <div class="struct-block">
          <div class="struct-block-top">
            <span class="badge">${icon("list", 12)}<span>${blk.ordered ? "Liste numérotée" : "Liste"} · ${(blk.items || []).length} élément(s)</span></span>
            ${actions}
          </div>
          <${tag} class="struct-list">
            ${(blk.items || []).map((item) => `<li>${esc(item)}</li>`).join("")}
          </${tag}>
        </div>
      `;
    }

    return `
      <div class="struct-block">
        <div class="struct-block-main" style="align-items:flex-start;">
          <p class="struct-paragraph">${esc(blk.text || "")}</p>
        </div>
        ${actions}
      </div>
    `;
  }

  function render() {
    const words = (currentMarkdown.trim().match(/\S+/g) || []).length;
    container.innerHTML = `
      <div class="struct-toolbar">
        <div class="chip-group">
          <span class="badge">${icon("heading", 12)}<span>${summary.headings || 0} titre(s)</span></span>
          <span class="badge"><span>${summary.paragraphs || 0} paragraphe(s)</span></span>
          <span class="badge">${icon("list", 12)}<span>${summary.lists || 0} liste(s)</span></span>
          <span class="badge ${summary.tables > 0 ? "badge-blue" : ""}">${icon("table", 12)}<span>${summary.tables || 0} tableau(x)</span></span>
          <span class="badge tabular">${words} mots</span>
        </div>

        <div class="segmented-control">
          <button type="button" class="segmented-btn ${mode === "structured" ? "active" : ""}" data-struct-mode="structured">
            Aperçu structuré
          </button>
          <button type="button" class="segmented-btn ${mode === "raw" ? "active" : ""}" data-struct-mode="raw">
            Édition Markdown
          </button>
        </div>
      </div>

      ${
        mode === "structured"
          ? `<div class="struct-canvas">
              ${
                blocks.length
                  ? blocks.map((b, i) => renderBlockHtml(b, i)).join("")
                  : `<div style="padding:24px;text-align:center;color:var(--text-muted);font-size:13px;">
                      Aucun contenu pour le moment. Importez un fichier ou passez en mode « Édition Markdown » pour coller un cours.
                    </div>`
              }
            </div>`
          : `<div>
              <textarea id="struct-raw-textarea" class="textarea" style="min-height:300px;font-family:'Cascadia Mono', Consolas, monospace;font-size:13px;" placeholder="Collez ou modifiez le texte structuré (Markdown : # Titre, - Liste, | Col 1 | Col 2 |)...">${esc(currentMarkdown)}</textarea>
            </div>`
      }
    `;

    container.querySelectorAll("[data-struct-mode]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const nextMode = btn.dataset.structMode;
        if (nextMode === mode) return;
        if (mode === "raw") {
          const area = container.querySelector("#struct-raw-textarea");
          await syncFromMarkdown(area ? area.value : currentMarkdown);
        }
        mode = nextMode;
        render();
      });
    });

    if (mode === "raw") {
      const area = container.querySelector("#struct-raw-textarea");
      area?.addEventListener("input", () => {
        currentMarkdown = area.value;
        notifyChange();
      });
    } else {
      container.querySelectorAll("[data-blk-edit]").forEach((btn) => {
        btn.addEventListener("click", () => openBlockEditor(Number(btn.dataset.blkEdit)));
      });
      container.querySelectorAll("[data-blk-del]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          blocks.splice(Number(btn.dataset.blkDel), 1);
          currentMarkdown = rebuildMarkdownFromBlocks(blocks);
          await syncFromMarkdown(currentMarkdown);
          render();
          showToast("Bloc supprimé de l'aperçu.", "info");
        });
      });
    }
  }

  // Initialiser les blocs si non fournis
  if (!blocks.length && currentMarkdown.trim()) {
    syncFromMarkdown(currentMarkdown).then(render);
  } else {
    render();
  }

  return {
    getMarkdown: () => {
      if (mode === "raw") {
        const area = container.querySelector("#struct-raw-textarea");
        if (area) currentMarkdown = area.value;
      }
      return currentMarkdown;
    },
    setContent: async (md, preParsedBlocks = null, preParsedSummary = null) => {
      currentMarkdown = md || "";
      if (Array.isArray(preParsedBlocks)) {
        blocks = preParsedBlocks;
        summary = preParsedSummary || summary;
        notifyChange();
        render();
      } else {
        await syncFromMarkdown(currentMarkdown);
        render();
      }
    },
  };
}
