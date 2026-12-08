const API_BASE = process.env.REACT_APP_API_BASE_URL || "http://localhost:8000";
const WS_BASE = process.env.REACT_APP_WS_URL || "ws://localhost:8000";

export function setBackendUrl(httpUrl) {
  const trimmed = httpUrl.trim().replace(/\/$/, "");
  const wsUrl = trimmed.replace(/^https:\/\//, "wss://").replace(/^http:\/\//, "ws://");
  localStorage.setItem("pgpt_api_base_url", trimmed);
  localStorage.setItem("pgpt_ws_base_url", wsUrl);
  window.location.reload();
}

export function getStoredBackendUrl() {
  return localStorage.getItem("pgpt_api_base_url") || "";
}

const GOOGLE_CLIENT_ID = process.env.REACT_APP_GOOGLE_CLIENT_ID || "218002782514-7amea7tauut7dhthh2mctsq8p1uh43cr.apps.googleusercontent.com";

const config = {
  API_BASE,
  WS_BASE,
  GOOGLE_CLIENT_ID,
  ENDPOINTS: {
    QUERY: `${API_BASE}/api/v1/query`,
    UPLOAD: `${API_BASE}/api/v1/upload`,
    INGEST_STATUS: (taskId) => `${API_BASE}/api/v1/ingest-status/${taskId}`,
    BATCH_STATUS: (taskId) => `${API_BASE}/api/v1/batch-status/${taskId}`,
    GDRIVE_SYNC: `${API_BASE}/api/v1/gdrive/sync`,
    GDRIVE_REGISTRY: `${API_BASE}/api/v1/gdrive/status`,
    HEALTH: `${API_BASE}/api/v1/health`,
    CONVERSATIONS: `${API_BASE}/api/v1/conversations`,
    WS_CHAT: `${WS_BASE}/api/v1/ws/chat`,
    WS_INGESTION_PROGRESS: (taskId) => `${WS_BASE}/api/v1/ws/ingestion-progress/${taskId}`,
    KB_STATS: `${API_BASE}/api/v1/knowledge-base/stats`,
    KB_PREVIEW: (sourceFile) => `${API_BASE}/api/v1/knowledge-base/preview/${encodeURIComponent(sourceFile)}`,
    KB_DELETE: `${API_BASE}/api/v1/knowledge-base/document`,
    KB_EXPORT: `${API_BASE}/api/v1/knowledge-base/export`,
  },
  MAX_FILE_SIZE: 100 * 1024 * 1024,
  ALLOWED_EXTENSIONS: [".pdf", ".txt", ".epub", ".mobi", ".doc", ".docx"],
};

export default config;
