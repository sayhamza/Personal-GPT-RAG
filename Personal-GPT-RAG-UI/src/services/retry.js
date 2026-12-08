/**
 * Retry wrapper for async API calls with exponential backoff.
 * Does NOT retry on 4xx (client errors) — only on network errors and 5xx.
 *
 * Usage:
 *   const data = await withRetry(() => getHealth(), { maxRetries: 3 });
 */

const DEFAULT_OPTIONS = {
  maxRetries: 2,
  baseDelay: 1000,
  maxDelay: 10000,
};

export async function withRetry(fn, options = {}) {
  const { maxRetries, baseDelay, maxDelay } = { ...DEFAULT_OPTIONS, ...options };

  let lastError;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err) {
      lastError = err;

      // Don't retry client errors (4xx) — they won't magically succeed
      const status = err.response?.status;
      if (status && status >= 400 && status < 500) {
        throw err;
      }

      // Don't retry if request was aborted
      if (err.code === "ERR_CANCELED") {
        throw err;
      }

      // Last attempt — throw
      if (attempt === maxRetries) {
        throw err;
      }

      // Exponential backoff with jitter
      const delay = Math.min(baseDelay * Math.pow(2, attempt), maxDelay);
      const jitter = delay * (0.5 + Math.random() * 0.5);
      await new Promise((resolve) => setTimeout(resolve, jitter));
    }
  }
  throw lastError;
}
