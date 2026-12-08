import "@testing-library/jest-dom";

// Mock axios
jest.mock("axios", () => {
  const mockAxios = {
    create: jest.fn(() => mockAxios),
    interceptors: {
      request: { use: jest.fn() },
      response: { use: jest.fn() },
    },
    get: jest.fn(),
    post: jest.fn(),
    put: jest.fn(),
    delete: jest.fn(),
  };
  return { __esModule: true, default: mockAxios };
});

jest.mock("../../config", () => ({
  API_BASE: "http://test:8000",
  ENDPOINTS: { WS_CHAT: "ws://test:8000/api/v1/ws/chat" },
}));

describe("API service", () => {
  let api;

  beforeEach(() => {
    jest.resetModules();
  });

  test("exports expected auth functions", () => {
    const apiModule = require("../../services/api");
    expect(typeof apiModule.login).toBe("function");
    expect(typeof apiModule.logout).toBe("function");
    expect(typeof apiModule.register).toBe("function");
    expect(typeof apiModule.getCurrentUser).toBe("function");
    expect(typeof apiModule.refreshToken).toBe("function");
  });

  test("exports expected data functions", () => {
    const apiModule = require("../../services/api");
    expect(typeof apiModule.sendQuery).toBe("function");
    expect(typeof apiModule.uploadDocument).toBe("function");
    expect(typeof apiModule.getHealth).toBe("function");
    expect(typeof apiModule.listConversations).toBe("function");
    expect(typeof apiModule.deleteConversation).toBe("function");
  });

  test("exports expected KB functions", () => {
    const apiModule = require("../../services/api");
    expect(typeof apiModule.getKnowledgeBaseStats).toBe("function");
    expect(typeof apiModule.deleteDocument).toBe("function");
    expect(typeof apiModule.exportKnowledgeBase).toBe("function");
  });
});
