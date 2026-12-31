/** Client HTTP local vers l'API StudyAI. */

async function request(path, options = {}) {
  const config = { ...options };
  if (config.body && !(config.body instanceof FormData) && typeof config.body !== "string") {
    config.headers = {
      "Content-Type": "application/json",
      ...(config.headers || {}),
    };
    config.body = JSON.stringify(config.body);
  }

  const response = await fetch(path, config);
  const contentType = response.headers.get("content-type") || "";
  let data = null;

  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    const text = await response.text();
    data = { detail: text };
  }

  if (!response.ok) {
    const message =
      (data && (data.detail || data.message || data.error)) ||
      `Erreur serveur (${response.status})`;
    const err = new Error(message);
    err.status = response.status;
    err.data = data;
    throw err;
  }

  return data;
}

export const api = {
  health: () => request("/api/health"),

  // Dossiers
  listFolders: () => request("/api/folders"),
  createFolder: (payload) => request("/api/folders", { method: "POST", body: payload }),
  updateFolder: (id, payload) => request(`/api/folders/${id}`, { method: "PATCH", body: payload }),
  deleteFolder: (id) => request(`/api/folders/${id}`, { method: "DELETE" }),

  // Cours & extraction
  extractFiles: (fileList) => {
    const fd = new FormData();
    for (const file of fileList) {
      fd.append("files", file);
    }
    return request("/api/courses/extract", { method: "POST", body: fd });
  },
  parseStructure: (content) =>
    request("/api/courses/parse-structure", { method: "POST", body: { content } }),
  listCourses: (folderId = null) =>
    request(folderId !== null ? `/api/courses?folder_id=${folderId}` : "/api/courses"),
  getCourse: (id) => request(`/api/courses/${id}`),
  createCourse: (payload) => request("/api/courses", { method: "POST", body: payload }),
  updateCourse: (id, payload) => request(`/api/courses/${id}`, { method: "PATCH", body: payload }),
  deleteCourse: (id) => request(`/api/courses/${id}`, { method: "DELETE" }),

  // Decks & génération IA
  listDecks: () => request("/api/decks"),
  getDeck: (id) => request(`/api/decks/${id}`),
  generateDeck: (payload) => request("/api/decks/generate", { method: "POST", body: payload }),
  getJobStatus: (jobId) => request(`/api/decks/jobs/${jobId}`),
  updateDeck: (id, payload) => request(`/api/decks/${id}`, { method: "PATCH", body: payload }),
  deleteDeck: (id) => request(`/api/decks/${id}`, { method: "DELETE" }),
  updateCard: (id, payload) => request(`/api/decks/cards/${id}`, { method: "PATCH", body: payload }),
  deleteCard: (id) => request(`/api/decks/cards/${id}`, { method: "DELETE" }),

  // Révisions (boucle jusqu'à 100 %)
  getActiveSessions: () => request("/api/study/active"),
  startSession: (payload) => request("/api/study/sessions", { method: "POST", body: payload }),
  getSession: (id) => request(`/api/study/sessions/${id}`),
  answerCard: (sessionId, payload) =>
    request(`/api/study/sessions/${sessionId}/answer`, { method: "POST", body: payload }),
  heartbeatSession: (sessionId, elapsedSeconds) =>
    request(`/api/study/sessions/${sessionId}/heartbeat`, {
      method: "POST",
      body: { elapsed_seconds: elapsedSeconds },
    }),

  // Statistiques
  getStats: () => request("/api/stats"),

  // Paramètres & Ollama
  getSettings: () => request("/api/settings"),
  updateSettings: (payload) => request("/api/settings", { method: "PATCH", body: payload }),
  checkOllama: () => request("/api/settings/ollama"),
  startOllama: () => request("/api/settings/ollama/start", { method: "POST" }),
  resetStats: () => request("/api/settings/reset-stats", { method: "POST" }),
  resetAll: () => request("/api/settings/reset-all", { method: "POST" }),
};
