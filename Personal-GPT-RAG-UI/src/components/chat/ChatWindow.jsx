import React, { useRef, useEffect } from "react";
import { FiMessageSquare } from "react-icons/fi";
import ChatMessage, { StreamingMessage } from "./ChatMessage";
import useChatStore from "../../store/chatStore";

const SUGGESTIONS = [
  "Ask me anything about your Knowledge base",
  "What are the key topics covered in the books?",
  "Can you summarize the main points of the texts?",
];

export default function ChatWindow() {
  const conversations = useChatStore((s) => s.conversations);
  const activeConversationId = useChatStore((s) => s.activeConversationId);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const streamingText = useChatStore((s) => s.streamingText);
  const reasoningText = useChatStore((s) => s.reasoningText);
  const truncateFromMessage = useChatStore((s) => s.truncateFromMessage);

  const activeConvo = conversations.find(
    (c) => c.id === activeConversationId
  );
  const messages = activeConvo?.messages || [];
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, streamingText]);

  /** Resend: remove from this message onward and re-submit the same text */
  const handleResend = (msg) => {
    truncateFromMessage(msg.id);
    // Dispatch the text to ChatInput for re-sending
    window.dispatchEvent(
      new CustomEvent("resend-message", { detail: msg.content })
    );
  };

  /** Edit: remove from this message onward and re-submit the edited text */
  const handleEdit = (msg, newText) => {
    truncateFromMessage(msg.id);
    window.dispatchEvent(
      new CustomEvent("resend-message", { detail: newText })
    );
  };

  if (messages.length === 0 && !isStreaming) {
    return <EmptyState />;
  }

  return (
    <div className="flex-1 overflow-y-auto" role="log" aria-label="Chat messages">
      <div className="max-w-3xl mx-auto">
        {messages.map((msg, idx) => (
          <ChatMessage
            key={msg.id || idx}
            message={msg}
            isLast={idx === messages.length - 1}
            onResend={handleResend}
            onEdit={handleEdit}
          />
        ))}
        {isStreaming && (
          <StreamingMessage text={streamingText} reasoning={reasoningText} />
        )}
        <div ref={bottomRef} className="h-4" />
      </div>
    </div>
  );
}

function EmptyState() {
  // We dispatch a custom event so ChatInput can pick it up
  const handleSuggestion = (text) => {
    window.dispatchEvent(
      new CustomEvent("suggestion-click", { detail: text })
    );
  };

  return (
    <div className="flex-1 flex items-center justify-center p-8">
      <div className="text-center max-w-lg space-y-6">
        {/* Logo / Icon */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-gradient-to-br from-accent to-emerald-500 flex items-center justify-center text-white text-2xl font-bold shadow-lg shadow-accent/20">
          M
        </div>

        <div className="space-y-2">
          <h1 className="text-2xl font-bold text-surface-100">
            Personal-GPT
          </h1>
          <p className="text-surface-400 text-sm leading-relaxed">
            Ask questions about  knowledge base texts. Your queries are answered
            with citations from the source books with high accuracy verification.
          </p>
        </div>

        {/* Suggestion chips */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              onClick={() => handleSuggestion(s)}
              className="flex items-start gap-2 p-3 text-left text-sm text-surface-300 bg-surface-800/50 hover:bg-surface-800 border border-surface-700 hover:border-surface-600 rounded-xl transition-colors"
            >
              <FiMessageSquare
                size={14}
                className="shrink-0 mt-0.5 text-accent-light"
              />
              <span>{s}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
