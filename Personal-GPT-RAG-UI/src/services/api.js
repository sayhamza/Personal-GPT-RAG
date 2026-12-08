import axios from "axios";
import config from "../config";

const api = axios.create({
  baseURL: config.API_BASE,
  timeout: 120_000,
  headers: { "Content-Type": "application/json" },
  withCredentials: true, // Send cookies with every request
});

// ━━━ Axios Interceptors for Auth ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

// Request interceptor: add CSRF token from cookie
api.interceptors.request.use((config) => {
  const csrfToken = getCookie("csrf_token");
  if (csrfToken && !["GET", "HEAD", "OPTIONS"].includes(config.method?.toUpperCase())) {
    config.headers["X-CSRF-Token"] = csrfToken;
  }
  return config;
});

// Response interceptor: auto-refresh on 401
let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach((prom) => {
    if (error) prom.reject(error);
    else prom.resolve(token);
  });
  failedQueue = [];
};

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    if (error.response?.status === 401 && !originalRequest._retry) {
      // Don't retry auth endpoints themselves
      if (
        originalRequest.url?.includes("/auth/login") ||
        originalRequest.url?.includes("/auth/refresh") ||
        originalRequest.url?.includes("/auth/logout")
      ) {
        return Promise.reject(error);
      }

      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        }).then(() => api(originalRequest));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        await api.post("/api/v1/auth/refresh");
        processQueue(null);
        return api(originalRequest);
      } catch (refreshError) {
        processQueue(refreshError);
        // Clear local auth state - redirect to login
        window.dispatchEvent(new CustomEvent("auth:logout"));
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }
    return Promise.reject(error);
  }
);

function getCookie(name) {
  const match = document.cookie.match(new RegExp("(^| )" + name + "=([^;]+)"));
  return match ? decodeURIComponent(match[2]) : null;
}

// ━━━ Auth API ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

/** POST /api/v1/auth/register */
export async function register({ email, username, password, fullName }) {
  const { data } = await api.post("/api/v1/auth/register", {
    email,
    username,
    password,
    full_name: fullName || "",
  });
  return data;
}

/** POST /api/v1/auth/login */
export async function login({ login: loginStr, password }) {
  const { data } = await api.post("/api/v1/auth/login", {
    login: loginStr,
    password,
  });
  return data;
}

/** POST /api/v1/auth/logout */
export async function logout() {
  const { data } = await api.post("/api/v1/auth/logout");
  return data;
}

/** POST /api/v1/auth/refresh */
export async function refreshToken() {
  const { data } = await api.post("/api/v1/auth/refresh");
  return data;
}

/** GET /api/v1/auth/me */
export async function getCurrentUser() {
  const { data } = await api.get("/api/v1/auth/me");
  return data;
}

/** POST /api/v1/auth/change-password */
export async function changePassword({ currentPassword, newPassword }) {
  const { data } = await api.post("/api/v1/auth/change-password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
  return data;
}

/** POST /api/v1/auth/verify-otp */
export async function verifyOtp({ email, otp }) {
  const { data } = await api.post("/api/v1/auth/verify-otp", { email, otp });
  return data;
}

/** POST /api/v1/auth/resend-otp */
export async function resendOtp({ email }) {
  const { data } = await api.post("/api/v1/auth/resend-otp", { email });
  return data;
}

/** POST /api/v1/auth/google */
export async function googleAuth({ credential }) {
  const { data } = await api.post("/api/v1/auth/google", { credential });
  return data;
}

/** POST /api/v1/auth/forgot-password */
export async function forgotPassword({ email }) {
  const { data } = await api.post("/api/v1/auth/forgot-password", { email });
  return data;
}

/** POST /api/v1/auth/verify-reset-otp */
export async function verifyResetOtp({ email, otp }) {
  const { data } = await api.post("/api/v1/auth/verify-reset-otp", { email, otp });
  return data;
}

/** POST /api/v1/auth/reset-password */
export async function resetPassword({ email, otp, newPassword }) {
  const { data } = await api.post("/api/v1/auth/reset-password", {
    email,
    otp,
    new_password: newPassword,
  });
  return data;
}

/** GET /api/v1/users/me/preferences */
export async function getUserPreferences() {
  const { data } = await api.get("/api/v1/users/me/preferences");
  return data;
}

/** PUT /api/v1/users/me/preferences */
export async function updateUserPreferences(prefs) {
  const { data } = await api.put("/api/v1/users/me/preferences", prefs);
  return data;
}

/** GET /api/v1/users/me/stats */
export async function getUserStats() {
  const { data } = await api.get("/api/v1/users/me/stats");
  return data;
}

/** GET /api/v1/users/me/audit-log */
export async function getUserAuditLog({ page = 1, pageSize = 20 } = {}) {
  const { data } = await api.get(`/api/v1/users/me/audit-log?page=${page}&page_size=${pageSize}`);
  return data;
}

/** POST /api/v1/auth/api-keys */
export async function createApiKey({ name, expiresDays }) {
  const { data } = await api.post("/api/v1/auth/api-keys", {
    name,
    expires_days: expiresDays || null,
  });
  return data;
}

/** GET /api/v1/auth/api-keys */
export async function listApiKeys() {
  const { data } = await api.get("/api/v1/auth/api-keys");
  return data;
}

/** DELETE /api/v1/auth/api-keys/:keyId */
export async function revokeApiKey(keyId) {
  const { data } = await api.delete(`/api/v1/auth/api-keys/${keyId}`);
  return data;
}

// ━━━ Existing App API ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

/** POST /api/v1/query — non-streaming RAG query */
export async function sendQuery({ question, conversationId, signal }) {
  const { data } = await api.post(
    "/api/v1/query",
    { question, conversation_id: conversationId },
    { signal }
  );
  return data;
}

/** POST /api/v1/upload — upload a document */
export async function uploadDocument(file, { bookTitle, author, language, onProgress, signal } = {}) {
  const form = new FormData();
  form.append("file", file);
  if (bookTitle) form.append("book_title", bookTitle);
  if (author) form.append("author", author);
  if (language) form.append("language", language);

  const { data } = await api.post("/api/v1/upload", form, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress: onProgress,
    signal,
  });
  return data;
}

/** GET /api/v1/ingest-status/:taskId */
export async function getIngestStatus(taskId) {
  const { data } = await api.get(`/api/v1/ingest-status/${taskId}`);
  return data;
}

/** GET /api/v1/health */
export async function getHealth() {
  const { data } = await api.get("/api/v1/health");
  return data;
}

/** POST /api/v1/gdrive/sync — trigger Google Drive sync */
export async function triggerDriveSync({ forceReingest = false } = {}) {
  const { data } = await api.post("/api/v1/gdrive/sync", {
    force_reingest: forceReingest,
  });
  return data;
}

/** GET /api/v1/batch-status/:taskId — get batch ingestion stats */
export async function getBatchStatus(taskId) {
  const { data } = await api.get(`/api/v1/batch-status/${taskId}`);
  return data;
}

/** GET /api/v1/gdrive/status — get ingestion registry */
export async function getDriveRegistry() {
  const { data } = await api.get("/api/v1/gdrive/status");
  return data;
}

/** GET /api/v1/knowledge-base/stats — paginated KB stats */
export async function getKnowledgeBaseStats({ page = 1, pageSize = 50, language, search } = {}) {
  const params = new URLSearchParams({ page, page_size: pageSize });
  if (language) params.set("language", language);
  if (search) params.set("search", search);
  const { data } = await api.get(`/api/v1/knowledge-base/stats?${params.toString()}`);
  return data;
}

/** GET /api/v1/knowledge-base/preview/:sourceFile — document chunk preview */
export async function getDocumentPreview(sourceFile, { limit = 10, offset } = {}) {
  const params = new URLSearchParams({ limit });
  if (offset) params.set("offset", offset);
  const { data } = await api.get(
    `/api/v1/knowledge-base/preview/${encodeURIComponent(sourceFile)}?${params.toString()}`
  );
  return data;
}

/** DELETE /api/v1/knowledge-base/document — delete/reingest a document */
export async function deleteDocument(sourceFile, { reingest = false } = {}) {
  const { data } = await api.delete("/api/v1/knowledge-base/document", {
    data: { source_file: sourceFile, reingest },
  });
  return data;
}

/** GET /api/v1/knowledge-base/export — download CSV export */
export async function exportKnowledgeBase() {
  const response = await api.get("/api/v1/knowledge-base/export", {
    responseType: "blob",
  });
  // Trigger browser download
  const url = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", "knowledge_base_export.csv");
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

// ━━━ Conversations API ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

/** GET /api/v1/conversations — list all conversations */
export async function listConversations() {
  const { data } = await api.get("/api/v1/conversations");
  return data;
}

/** GET /api/v1/conversations/:id — get full conversation with messages */
export async function getConversation(conversationId) {
  const { data } = await api.get(`/api/v1/conversations/${conversationId}`);
  return data;
}

/** DELETE /api/v1/conversations/:id — delete a conversation */
export async function deleteConversation(conversationId) {
  const { data } = await api.delete(`/api/v1/conversations/${conversationId}`);
  return data;
}

export default api;
