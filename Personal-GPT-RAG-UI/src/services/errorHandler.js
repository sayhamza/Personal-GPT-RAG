/**
 * Structured error handling for API responses.
 * Backend returns: { detail: { code: "ERROR_CODE", message: "Human message" } }
 */

/** Error codes that indicate the user should re-authenticate */
const AUTH_CODES = new Set([
  "AUTH_NOT_AUTHENTICATED",
  "AUTH_TOKEN_EXPIRED",
  "AUTH_TOKEN_INVALID",
  "AUTH_ACCOUNT_DEACTIVATED",
  "AUTH_REFRESH_TOKEN_REUSED",
]);

/** Error codes the UI can show as inline field-level validation */
const FIELD_CODES = new Set([
  "VALIDATION_FAILED",
  "VALIDATION_PASSWORD_WEAK",
  "VALIDATION_DUPLICATE",
  "VALIDATION_FILE_TYPE",
  "VALIDATION_FILE_SIZE",
]);

/**
 * Extract structured error info from an axios error.
 * Returns { code, message, field, isAuth, isRateLimit }
 */
export function parseApiError(err, fallbackMessage = "An error occurred") {
  const detail = err.response?.data?.detail;

  // Structured error from our APIError class
  if (detail && typeof detail === "object" && detail.code) {
    return {
      code: detail.code,
      message: detail.message || fallbackMessage,
      field: detail.field || null,
      isAuth: AUTH_CODES.has(detail.code),
      isRateLimit: detail.code === "RATE_LIMIT_EXCEEDED" || detail.code === "TOO_MANY_ATTEMPTS",
      isValidation: FIELD_CODES.has(detail.code),
      retryAfter: err.response?.headers?.["retry-after"]
        ? parseInt(err.response.headers["retry-after"], 10)
        : null,
    };
  }

  // Legacy string detail
  if (typeof detail === "string") {
    return {
      code: null,
      message: detail,
      field: null,
      isAuth: err.response?.status === 401,
      isRateLimit: err.response?.status === 429,
      isValidation: err.response?.status === 422,
      retryAfter: null,
    };
  }

  // FastAPI validation array
  if (Array.isArray(detail)) {
    const msg = detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    return {
      code: "VALIDATION_FAILED",
      message: msg,
      field: detail[0]?.loc?.slice(-1)[0] || null,
      isAuth: false,
      isRateLimit: false,
      isValidation: true,
      retryAfter: null,
    };
  }

  // Network error / timeout
  if (err.code === "ERR_NETWORK" || err.code === "ECONNABORTED") {
    return {
      code: "NETWORK_ERROR",
      message: "Network error. Please check your connection.",
      field: null,
      isAuth: false,
      isRateLimit: false,
      isValidation: false,
      retryAfter: null,
    };
  }

  return {
    code: null,
    message: fallbackMessage,
    field: null,
    isAuth: false,
    isRateLimit: false,
    isValidation: false,
    retryAfter: null,
  };
}

/**
 * Extract a user-friendly error string (backward-compatible).
 */
export function extractErrorMessage(err, fallback = "An error occurred") {
  return parseApiError(err, fallback).message;
}
