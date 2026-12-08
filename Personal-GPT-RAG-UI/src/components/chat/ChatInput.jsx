import React, { useState, useRef, useCallback, useEffect } from "react";
import TextareaAutosize from "react-textarea-autosize";
import { FiSend, FiPaperclip, FiStopCircle, FiX } from "react-icons/fi";
import clsx from "clsx";
import useChatStore from "../../store/chatStore";
import WebSocketService from "../../services/websocket";
import { sendQuery, uploadDocument } from "../../services/api";

export default function ChatInput() {
  const [text, setText] = useState("");
  const [, setFile] = useState(null);
  const fileRef = useRef(null);
  const wsRef = useRef(null);
  const textareaRef = useRef(null);

  const {
    activeConversationId,
    isStreaming,
    settings,
    addUserMessage,
    addAssistantMessage,
    startStreaming,
    appendStreamToken,
    appendReasoning,
    finishStreaming,
    replaceStreamingText,
    setUploadProgress,
  } = useChatStore();

  // Listen for suggestion clicks from the empty state
  useEffect(() => {
    const handler = (e) => {
      setText(e.detail || "");
      textareaRef.current?.focus();
    };
    window.addEventListener("suggestion-click", handler);
    return () => window.removeEventListener("suggestion-click", handler);
  }, []);

  // Keyboard shortcuts
  useEffect(() => {
    const handleGlobal = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        textareaRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleGlobal);
    return () => window.removeEventListener("keydown", handleGlobal);
  }, []);

  /** Send via WebSocket (streaming) */
  const sendStreaming = useCallback(
    (question) => {
      addUserMessage(question);
      startStreaming();

      if (!wsRef.current) {
        wsRef.current = new WebSocketService();
        wsRef.current
          .on("token", (token) => appendStreamToken(token))
          .on("reasoning", (r) => appendReasoning(r))
          .on("correction", (text) => replaceStreamingText(text))
          .on("citations", (cites) => {
            // stored, will be used on "done"
            wsRef.current._latestCitations = cites;
          })
          .on("done", ({ confidence }) => {
            finishStreaming({
              citations: wsRef.current._latestCitations || [],
              confidence,
            });
            wsRef.current._latestCitations = null;
          })
          .on("error", (err) => {
            const currentText = useChatStore.getState().streamingText;
            if (currentText.trim()) {
              // Had partial content Ã¢â‚¬â€ save what we got
              finishStreaming({ citations: [], confidence: 0 });
            } else {
              // No content received Ã¢â‚¬â€ reset without adding empty message
              useChatStore.setState({
                isStreaming: false,
                streamingText: "",
                reasoningText: "",
              });
            }
          });
      }

      if (!wsRef.current._ws || wsRef.current._ws.readyState !== WebSocket.OPEN) {
        wsRef.current.connect();
        // Wait for connection then send (one-shot handler)
        const onConnected = () => {
          wsRef.current.off("connected", onConnected);
          wsRef.current.sendQuery(question, activeConversationId);
        };
        wsRef.current.on("connected", onConnected);
      } else {
        wsRef.current.sendQuery(question, activeConversationId);
      }
    },
    [
      activeConversationId,
      addUserMessage,
      startStreaming,
      appendStreamToken,
      appendReasoning,
      replaceStreamingText,
      finishStreaming,
    ]
  );

  /** Send via REST (non-streaming fallback) */
  const sendRest = useCallback(
    async (question) => {
      addUserMessage(question);
      startStreaming(); // show typing indicator

      try {
        const data = await sendQuery({
          question,
          conversationId: activeConversationId,
        });
        addAssistantMessage({
          content: data.answer,
          citations: data.citations || [],
          confidence: data.confidence,
          subQuestions: data.sub_questions || [],
          reasoning: data.reasoning_trace || "",
        });
      } catch (err) {
        addAssistantMessage({
          content: "Sorry, something went wrong. Please try again.",
          citations: [],
          confidence: 0,
        });
      }
    },
    [activeConversationId, addUserMessage, addAssistantMessage, startStreaming]
  );

  // Listen for resend events (auto-submit)
  useEffect(() => {
    const handler = (e) => {
      const question = e.detail;
      if (!question || isStreaming) return;
      if (settings.streamingEnabled) {
        sendStreaming(question);
      } else {
        sendRest(question);
      }
    };
    window.addEventListener("resend-message", handler);
    return () => window.removeEventListener("resend-message", handler);
  }, [isStreaming, settings.streamingEnabled, sendStreaming, sendRest]);

  const handleSubmit = (e) => {
    e?.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || isStreaming) return;
    setText("");

    if (settings.streamingEnabled) {
      sendStreaming(trimmed);
    } else {
      sendRest(trimmed);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleStop = () => {
    if (wsRef.current) wsRef.current.stop();
    finishStreaming({ citations: [], confidence: 0 });
  };

  const handleFileChange = async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setFile(f);

    try {
      setUploadProgress({ filename: f.name, progress: 0, status: "uploading" });
      await uploadDocument(f, {
        onProgress: (pe) => {
          const pct = Math.round((pe.loaded / pe.total) * 100);
          setUploadProgress({ filename: f.name, progress: pct, status: "uploading" });
        },
      });
      setUploadProgress({ filename: f.name, progress: 100, status: "processing" });
      // In a real app you'd poll ingest-status here
      setTimeout(() => setUploadProgress(null), 3000);
    } catch {
      setUploadProgress({ filename: f.name, progress: 0, status: "error" });
      setTimeout(() => setUploadProgress(null), 3000);
    }
    setFile(null);
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <div className="border-t border-surface-800 bg-surface-950/80 backdrop-blur-sm">
      {/* Upload progress bar */}
      <UploadProgressBar />

      <form
        onSubmit={handleSubmit}
        className="max-w-3xl mx-auto p-4"
      >
        <div className="relative flex items-end gap-2 bg-surface-900 border border-surface-700 rounded-2xl px-4 py-3 focus-within:border-accent transition-colors">
          {/* File attach */}
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="shrink-0 p-1.5 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
            title="Attach file"
          >
            <FiPaperclip size={18} />
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.txt"
            className="hidden"
            onChange={handleFileChange}
          />

          {/* Text input */}
          <TextareaAutosize
            ref={textareaRef}
            id="chat-input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about anything in your books..."
            minRows={1}
            maxRows={8}
            className="flex-1 bg-transparent text-surface-100 placeholder-surface-500 resize-none focus:outline-none text-sm leading-relaxed"
            disabled={isStreaming}
          />

          {/* Send / Stop */}
          {isStreaming ? (
            <button
              type="button"
              onClick={handleStop}
              className="shrink-0 p-2 text-red-400 hover:text-red-300 hover:bg-red-400/10 rounded-xl transition-colors"
              title="Stop generating"
            >
              <FiStopCircle size={20} />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!text.trim()}
              className={clsx(
                "shrink-0 p-2 rounded-xl transition-colors",
                text.trim()
                  ? "text-white bg-accent hover:bg-accent-hover"
                  : "text-surface-600 bg-surface-800 cursor-not-allowed"
              )}
              title="Send message"
            >
              <FiSend size={18} />
            </button>
          )}
        </div>

        <p className="text-center text-xs text-surface-600 mt-2">
          Personal-GPT retrieves answers from uploaded books with citation verification.
          <span className="mx-1">Ã‚Â·</span>
          <kbd className="px-1 py-0.5 bg-surface-800 rounded text-surface-500 text-[10px]">
            Ctrl+K
          </kbd>{" "}
          to focus
        </p>
      </form>
    </div>
  );
}

function UploadProgressBar() {
  const uploadProgress = useChatStore((s) => s.uploadProgress);
  const setUploadProgress = useChatStore((s) => s.setUploadProgress);

  if (!uploadProgress) return null;

  const color =
    uploadProgress.status === "error"
      ? "bg-red-500"
      : uploadProgress.status === "processing"
      ? "bg-amber-500"
      : "bg-accent";

  return (
    <div className="max-w-3xl mx-auto px-4 pt-3">
      <div className="flex items-center gap-3 px-3 py-2 bg-surface-900 border border-surface-700 rounded-xl text-sm">
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between mb-1">
            <span className="text-surface-300 truncate text-xs">
              {uploadProgress.filename}
            </span>
            <span className="text-surface-500 text-xs capitalize">
              {uploadProgress.status}
            </span>
          </div>
          <div className="confidence-meter">
            <div
              className={clsx("confidence-meter-fill", color)}
              style={{ width: `${uploadProgress.progress}%` }}
            />
          </div>
        </div>
        <button
          onClick={() => setUploadProgress(null)}
          className="text-surface-500 hover:text-surface-200 p-1"
        >
          <FiX size={14} />
        </button>
      </div>
    </div>
  );
}
