import { create } from "zustand";
import { v4 as uuidv4 } from "uuid";
import { listConversations, getConversation, deleteConversation as deleteConversationApi } from "../services/api";
import { withRetry } from "../services/retry";

const STORAGE_KEY_PREFIX = "personal_gpt_store_";
const MAX_CONVERSATIONS = 50;

/** Current user ID — set on login, used to scope storage */
let _currentUserId = null;

function getStorageKey() {
  return _currentUserId ? `${STORAGE_KEY_PREFIX}${_currentUserId}` : null;
}

/** Helpers */
function titleFromMessage(text) {
  const words = text.trim().split(/\s+/).slice(0, 6);
  return words.join(" ") + (text.trim().split(/\s+/).length > 6 ? "…" : "");
}

function loadFromStorage() {
  try {
    const key = getStorageKey();
    if (!key) return null;
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function saveToStorage(state) {
  try {
    const key = getStorageKey();
    if (!key) return;
    const slim = {
      conversations: state.conversations.map((c) => ({
        ...c,
        messages: c.messages.slice(-200), // keep last 200 messages per convo
      })),
      activeConversationId: state.activeConversationId,
      settings: state.settings,
    };
    localStorage.setItem(key, JSON.stringify(slim));
  } catch {
    /* quota exceeded – ignore */
  }
}

function createEmptyConversation() {
  return {
    id: uuidv4(),
    title: "New Chat",
    messages: [],
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  };
}

const persisted = loadFromStorage();
const initialConvo = createEmptyConversation();

const useChatStore = create((set, get) => ({
  /* ─── Conversations ─── */
  conversations: persisted?.conversations?.length
    ? persisted.conversations
    : [initialConvo],
  activeConversationId:
    persisted?.activeConversationId || initialConvo.id,

  /* ─── UI State ─── */
  sidebarOpen: true,
  citationPanelOpen: false,
  activeCitations: [],
  activeConfidence: null,
  isStreaming: false,
  streamingText: "",
  reasoningText: "",
  uploadProgress: null, // { filename, progress: 0-100, status }
  searchQuery: "",

  /* ─── Settings ─── */
  settings: persisted?.settings || {
    theme: "dark",
    fontSize: "base",
    showReasoning: false,
    language: "auto",
    streamingEnabled: true,
  },

  /* ─── Derived ─── */
  get activeConversation() {
    const s = get();
    return s.conversations.find((c) => c.id === s.activeConversationId);
  },

  /* ─── Actions ─── */
  newChat: () => {
    const convo = createEmptyConversation();
    set((s) => {
      const convos = [convo, ...s.conversations].slice(0, MAX_CONVERSATIONS);
      const next = {
        conversations: convos,
        activeConversationId: convo.id,
        activeCitations: [],
        activeConfidence: null,
        streamingText: "",
        reasoningText: "",
        citationPanelOpen: false,
      };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  selectConversation: (id) => {
    set((s) => {
      const next = {
        activeConversationId: id,
        activeCitations: [],
        activeConfidence: null,
        citationPanelOpen: false,
        streamingText: "",
        reasoningText: "",
      };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  deleteConversation: (id) => {
    set((s) => {
      let convos = s.conversations.filter((c) => c.id !== id);
      if (convos.length === 0) convos = [createEmptyConversation()];
      const activeId =
        s.activeConversationId === id ? convos[0].id : s.activeConversationId;
      const next = { conversations: convos, activeConversationId: activeId };
      saveToStorage({ ...s, ...next });
      return next;
    });
    // Delete from server with retry (fire-and-forget, no UI revert on failure)
    withRetry(() => deleteConversationApi(id), { maxRetries: 2 }).catch(() => {});
  },

  renameConversation: (id, title) => {
    set((s) => {
      const convos = s.conversations.map((c) =>
        c.id === id ? { ...c, title, updatedAt: new Date().toISOString() } : c
      );
      const next = { conversations: convos };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  clearAllConversations: () => {
    const convo = createEmptyConversation();
    set((s) => {
      const next = {
        conversations: [convo],
        activeConversationId: convo.id,
        activeCitations: [],
        activeConfidence: null,
      };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  /** Add a user message */
  addUserMessage: (text) => {
    const msg = {
      id: uuidv4(),
      role: "user",
      content: text,
      timestamp: new Date().toISOString(),
    };
    set((s) => {
      const convos = s.conversations.map((c) => {
        if (c.id !== s.activeConversationId) return c;
        const isFirst = c.messages.length === 0;
        return {
          ...c,
          messages: [...c.messages, msg],
          title: isFirst ? titleFromMessage(text) : c.title,
          updatedAt: new Date().toISOString(),
        };
      });
      const next = { conversations: convos };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  /** Add a complete assistant message (non-streaming) */
  addAssistantMessage: ({ content, citations, confidence, subQuestions, reasoning }) => {
    const msg = {
      id: uuidv4(),
      role: "assistant",
      content,
      citations: citations || [],
      confidence: confidence ?? null,
      subQuestions: subQuestions || [],
      reasoning: reasoning || "",
      timestamp: new Date().toISOString(),
    };
    set((s) => {
      const convos = s.conversations.map((c) => {
        if (c.id !== s.activeConversationId) return c;
        return {
          ...c,
          messages: [...c.messages, msg],
          updatedAt: new Date().toISOString(),
        };
      });
      const next = {
        conversations: convos,
        isStreaming: false,
        streamingText: "",
        reasoningText: "",
      };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  /** Streaming helpers */
  startStreaming: () =>
    set({ isStreaming: true, streamingText: "", reasoningText: "" }),

  appendStreamToken: (token) =>
    set((s) => ({ streamingText: s.streamingText + token })),

  appendReasoning: (text) =>
    set((s) => ({ reasoningText: s.reasoningText + text + "\n" })),

  finishStreaming: ({ citations, confidence }) => {
    set((s) => {
      const msg = {
        id: uuidv4(),
        role: "assistant",
        content: s.streamingText,
        citations: citations || [],
        confidence: confidence ?? null,
        reasoning: s.reasoningText,
        timestamp: new Date().toISOString(),
      };
      const convos = s.conversations.map((c) => {
        if (c.id !== s.activeConversationId) return c;
        return {
          ...c,
          messages: [...c.messages, msg],
          updatedAt: new Date().toISOString(),
        };
      });
      const next = {
        conversations: convos,
        isStreaming: false,
        streamingText: "",
        reasoningText: "",
        activeCitations: citations || [],
        activeConfidence: confidence ?? null,
      };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  replaceStreamingText: (text) => set({ streamingText: text }),

  /** Delete messages from a given message index onward (for edit/resend) */
  truncateFromMessage: (messageId) => {
    set((s) => {
      const convos = s.conversations.map((c) => {
        if (c.id !== s.activeConversationId) return c;
        const idx = c.messages.findIndex((m) => m.id === messageId);
        if (idx === -1) return c;
        return {
          ...c,
          messages: c.messages.slice(0, idx),
          updatedAt: new Date().toISOString(),
        };
      });
      const next = { conversations: convos };
      saveToStorage({ ...s, ...next });
      return next;
    });
  },

  /* ─── UI toggles ─── */
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
  setSidebarOpen: (v) => set({ sidebarOpen: v }),
  toggleCitationPanel: () =>
    set((s) => ({ citationPanelOpen: !s.citationPanelOpen })),
  setCitationPanel: (v) => set({ citationPanelOpen: v }),
  setActiveCitations: (c) => set({ activeCitations: c, citationPanelOpen: true }),
  setSearchQuery: (q) => set({ searchQuery: q }),
  setUploadProgress: (p) => set({ uploadProgress: p }),

  /* ─── Settings ─── */
  updateSettings: (patch) =>
    set((s) => {
      const next = { settings: { ...s.settings, ...patch } };
      saveToStorage({ ...s, ...next });
      return next;
    }),

  /* ─── User scoping ─── */
  /** Call on login to load that user's conversation history */
  setCurrentUserId: (userId) => {
    _currentUserId = userId;
    const persisted = loadFromStorage();
    const convo = createEmptyConversation();
    set({
      conversations: persisted?.conversations?.length
        ? persisted.conversations
        : [convo],
      activeConversationId:
        persisted?.activeConversationId || convo.id,
      settings: persisted?.settings || {
        theme: "dark",
        fontSize: "base",
        showReasoning: false,
        language: "auto",
        streamingEnabled: true,
      },
      activeCitations: [],
      activeConfidence: null,
      streamingText: "",
      reasoningText: "",
      citationPanelOpen: false,
    });

    // Fetch server-side conversations and merge with local
    get().loadServerConversations();
  },

  /** Load conversations from the server and merge with local state */
  loadServerConversations: async () => {
    try {
      const serverConvos = await listConversations();
      if (!serverConvos || serverConvos.length === 0) return;

      // Load full messages for each server conversation
      const fullConvos = await Promise.all(
        serverConvos.slice(0, 30).map(async (item) => {
          try {
            const full = await getConversation(item.id);
            return {
              id: full.id,
              title: full.title,
              messages: (full.messages || []).map((m) => ({
                id: uuidv4(),
                role: m.role,
                content: m.content,
                citations: m.citations || [],
                confidence: m.confidence,
                timestamp: m.timestamp,
              })),
              createdAt: full.created_at,
              updatedAt: full.updated_at,
            };
          } catch {
            return null;
          }
        })
      );

      const validConvos = fullConvos.filter(Boolean);
      if (validConvos.length === 0) return;

      set((s) => {
        // Merge: server convos take precedence by ID
        const localMap = new Map(s.conversations.map((c) => [c.id, c]));
        for (const sc of validConvos) {
          // Only add if not already in local or local version has no messages
          const local = localMap.get(sc.id);
          if (!local || local.messages.length === 0) {
            localMap.set(sc.id, sc);
          }
        }
        const merged = Array.from(localMap.values())
          .filter((c) => c.messages.length > 0 || c.id === s.activeConversationId)
          .sort((a, b) => new Date(b.updatedAt || b.createdAt) - new Date(a.updatedAt || a.createdAt));

        // Ensure at least one conversation exists
        const conversations = merged.length > 0 ? merged : [createEmptyConversation()];
        const activeId = conversations.find((c) => c.id === s.activeConversationId)
          ? s.activeConversationId
          : conversations[0].id;

        const next = { conversations, activeConversationId: activeId };
        saveToStorage({ ...s, ...next });
        return next;
      });
    } catch (err) {
      // Server unreachable — continue with local data only
    }
  },

  /** Call on logout to clear in-memory state */
  clearForLogout: () => {
    _currentUserId = null;
    const convo = createEmptyConversation();
    set({
      conversations: [convo],
      activeConversationId: convo.id,
      activeCitations: [],
      activeConfidence: null,
      streamingText: "",
      reasoningText: "",
      citationPanelOpen: false,
    });
  },
}));

export default useChatStore;
