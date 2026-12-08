import config from "../config";
import { refreshToken } from "./api";
import BaseWebSocket from "./BaseWebSocket";

/**
 * WebSocket manager for streaming chat.
 * Connects to the backend /ws/chat endpoint (authenticated via cookie).
 * Refreshes auth token before reconnecting if needed.
 */
export default class WebSocketService extends BaseWebSocket {
  constructor() {
    super({ maxReconnect: 5, baseDelay: 1000 });
  }

  _getUrl() {
    return config.ENDPOINTS.WS_CHAT;
  }

  async _beforeReconnect() {
    await refreshToken();
  }

  _onMessage(msg) {
    switch (msg.type) {
      case "token":
        this._emit("token", msg.content);
        break;
      case "citations":
        this._emit("citations", msg.citations);
        break;
      case "reasoning":
        this._emit("reasoning", msg.content);
        break;
      case "correction":
        this._emit("correction", msg.content);
        break;
      case "done":
        this._emit("done", {
          confidence: msg.confidence,
          conversationId: msg.conversation_id,
        });
        break;
      case "error":
        this._emit("error", msg.content);
        break;
      default:
        break;
    }
  }

  /** Send a query through the WebSocket */
  sendQuery(question, conversationId) {
    this._send({
      type: "query",
      question,
      conversation_id: conversationId,
    });
  }

  /** Send stop signal */
  stop() {
    this._send({ type: "stop" });
  }
}
