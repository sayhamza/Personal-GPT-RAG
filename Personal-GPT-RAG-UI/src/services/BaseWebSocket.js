/**
 * Base WebSocket class with shared connection management, event handling,
 * and exponential-backoff reconnect logic.
 *
 * Subclasses override:
 *   _getUrl()       → return the WS URL to connect to
 *   _onMessage(msg) → handle parsed JSON messages
 *   _shouldReconnect(event) → optional, return false to skip reconnect
 */
export default class BaseWebSocket {
  constructor({ maxReconnect = 5, baseDelay = 1000 } = {}) {
    this._ws = null;
    this._handlers = {};
    this._reconnectAttempts = 0;
    this._maxReconnect = maxReconnect;
    this._baseDelay = baseDelay;
    this._closed = false;
  }

  /** Register an event handler */
  on(event, handler) {
    this._handlers[event] = handler;
    return this;
  }

  /** Unregister an event handler */
  off(event) {
    delete this._handlers[event];
    return this;
  }

  /** Open the WebSocket connection */
  connect() {
    if (this._closed) return;
    if (this._ws && this._ws.readyState === WebSocket.OPEN) return;

    const url = this._getUrl();
    this._ws = new WebSocket(url);

    this._ws.onopen = () => {
      this._reconnectAttempts = 0;
      this._emit("connected");
    };

    this._ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        this._onMessage(msg);
      } catch {
        /* ignore malformed messages */
      }
    };

    this._ws.onerror = () => {
      this._emit("error", "WebSocket connection error");
    };

    this._ws.onclose = (event) => {
      this._emit("disconnected");
      if (this._closed || event.wasClean) return;
      this._attemptReconnect();
    };
  }

  /** Close the connection and prevent reconnects */
  disconnect() {
    this._closed = true;
    this._maxReconnect = 0;
    if (this._ws) {
      this._ws.close();
      this._ws = null;
    }
  }

  /** Send JSON payload (safe — no-op if not connected) */
  _send(payload) {
    if (!this._ws || this._ws.readyState !== WebSocket.OPEN) {
      this._emit("error", "Not connected");
      return false;
    }
    this._ws.send(JSON.stringify(payload));
    return true;
  }

  /** Emit an event to registered handler */
  _emit(event, data) {
    const handler = this._handlers[event];
    if (handler) handler(data);
  }

  /** Exponential backoff reconnect (override _beforeReconnect for token refresh) */
  _attemptReconnect() {
    if (this._reconnectAttempts >= this._maxReconnect) {
      this._emit("error", "Connection lost. Please refresh the page.");
      return;
    }
    this._reconnectAttempts++;
    const delay = Math.min(
      this._baseDelay * Math.pow(2, this._reconnectAttempts - 1),
      30000
    );
    this._beforeReconnect()
      .then(() => setTimeout(() => this.connect(), delay))
      .catch(() => {
        this._emit("error", "Session expired. Please log in again.");
        window.dispatchEvent(new CustomEvent("auth:logout"));
      });
  }

  /** Override to perform pre-reconnect logic (e.g. token refresh). Resolves on success. */
  async _beforeReconnect() {
    // Default: no-op, just reconnect directly
  }

  // ── Must be overridden by subclasses ──

  /** Return the WebSocket URL */
  _getUrl() {
    throw new Error("Subclass must implement _getUrl()");
  }

  /** Handle a parsed JSON message */
  _onMessage(_msg) {
    throw new Error("Subclass must implement _onMessage()");
  }
}
