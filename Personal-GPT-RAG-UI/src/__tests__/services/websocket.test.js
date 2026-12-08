import "@testing-library/jest-dom";

// Mock WebSocket
class MockWebSocket {
  constructor() {
    this.readyState = WebSocket.OPEN;
    this.send = jest.fn();
    this.close = jest.fn();
  }
}
global.WebSocket = MockWebSocket;

// Mock config
jest.mock("../../config", () => ({
  API_BASE: "http://test:8000",
  ENDPOINTS: {
    WS_CHAT: "ws://test:8000/api/v1/ws/chat",
  },
}));

describe("WebSocketService", () => {
  let WebSocketService;

  beforeEach(() => {
    jest.resetModules();
    WebSocketService = require("../../services/websocket").default;
  });

  test("registers and emits events", () => {
    const ws = new WebSocketService();
    const handler = jest.fn();
    ws.on("token", handler);

    // Simulate internal emit
    ws._emit("token", "hello");
    expect(handler).toHaveBeenCalledWith("hello");
  });

  test("off removes event handler", () => {
    const ws = new WebSocketService();
    const handler = jest.fn();
    ws.on("token", handler);
    ws.off("token", handler);

    ws._emit("token", "hello");
    expect(handler).not.toHaveBeenCalled();
  });

  test("sendQuery sends JSON through WebSocket", () => {
    const ws = new WebSocketService();
    ws._ws = { readyState: WebSocket.OPEN, send: jest.fn() };

    ws.sendQuery("What is X?", "conv-1");

    expect(ws._ws.send).toHaveBeenCalledWith(
      JSON.stringify({
        type: "query",
        question: "What is X?",
        conversation_id: "conv-1",
      })
    );
  });

  test("sendQuery emits error when not connected", () => {
    const ws = new WebSocketService();
    const errorHandler = jest.fn();
    ws.on("error", errorHandler);

    ws.sendQuery("test", "conv-1");
    expect(errorHandler).toHaveBeenCalledWith("Not connected");
  });

  test("disconnect closes WebSocket", () => {
    const ws = new WebSocketService();
    const mockClose = jest.fn();
    ws._ws = { close: mockClose };

    ws.disconnect();
    expect(mockClose).toHaveBeenCalled();
    expect(ws._ws).toBeNull();
  });
});
