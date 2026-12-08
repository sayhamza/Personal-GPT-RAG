import config from "../config";
import BaseWebSocket from "./BaseWebSocket";

/**
 * WebSocket client for real-time ingestion progress.
 * Connects to /ws/ingestion-progress/{taskId} and emits progress events.
 */
export default class IngestionSocketService extends BaseWebSocket {
  constructor(taskId) {
    super({ maxReconnect: 5, baseDelay: 2000 });
    this._taskId = taskId;
  }

  _getUrl() {
    return config.ENDPOINTS.WS_INGESTION_PROGRESS(this._taskId);
  }

  _onMessage(msg) {
    this._emit("progress", msg);

    if (msg.status === "completed") {
      this._emit("completed", msg);
      this._closed = true;
    } else if (msg.status === "failed") {
      this._emit("failed", msg);
      this._closed = true;
    }
  }
}
