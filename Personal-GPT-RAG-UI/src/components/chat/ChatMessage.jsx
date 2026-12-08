import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import clsx from "clsx";
import { FiUser, FiCopy, FiCheck, FiBookOpen, FiChevronRight, FiEdit2, FiRefreshCw, FiSend, FiX } from "react-icons/fi";
import useChatStore from "../../store/chatStore";

/** Single chat message Ã¢â‚¬â€ user or assistant */
export default function ChatMessage({ message, isLast, onResend, onEdit }) {
  const isUser = message.role === "user";
  const [copied, setCopied] = React.useState(false);
  const [isEditing, setIsEditing] = React.useState(false);
  const [editText, setEditText] = React.useState(message.content);
  const setActiveCitations = useChatStore((s) => s.setActiveCitations);
  const showReasoning = useChatStore((s) => s.settings.showReasoning);

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleEditSubmit = () => {
    const trimmed = editText.trim();
    if (!trimmed) return;
    setIsEditing(false);
    onEdit?.(message, trimmed);
  };

  const handleEditKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleEditSubmit();
    }
    if (e.key === "Escape") {
      setIsEditing(false);
      setEditText(message.content);
    }
  };

  return (
    <div
      className={clsx(
        "group flex gap-4 px-4 py-6 animate-fade-in",
        isUser ? "bg-transparent" : "bg-surface-900/40"
      )}
    >
      {/* Avatar */}
      <div
        className={clsx(
          "shrink-0 w-8 h-8 rounded-lg flex items-center justify-center text-sm font-bold",
          isUser
            ? "bg-accent/20 text-accent-light"
            : "bg-emerald-500/20 text-emerald-400"
        )}
      >
        {isUser ? <FiUser size={16} /> : "M"}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0 space-y-2">
        {/* Sender label */}
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-surface-200">
            {isUser ? "You" : "Personal-GPT"}
          </span>
          {message.confidence != null && !isUser && (
            <ConfidenceBadge value={message.confidence} />
          )}
        </div>

        {/* Reasoning trace (collapsible) */}
        {!isUser && message.reasoning && showReasoning && (
          <ReasoningBlock text={message.reasoning} />
        )}

        {/* Message body */}
        {isUser ? (
          isEditing ? (
            <div className="space-y-2">
              <textarea
                value={editText}
                onChange={(e) => setEditText(e.target.value)}
                onKeyDown={handleEditKeyDown}
                autoFocus
                rows={3}
                className="w-full bg-surface-800 border border-surface-600 rounded-lg px-3 py-2 text-surface-200 text-sm leading-relaxed resize-none focus:outline-none focus:border-accent"
              />
              <div className="flex items-center gap-2">
                <button
                  onClick={handleEditSubmit}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white bg-accent hover:bg-accent/80 rounded-md transition-colors"
                >
                  <FiSend size={12} />
                  Submit
                </button>
                <button
                  onClick={() => { setIsEditing(false); setEditText(message.content); }}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-surface-400 hover:text-surface-200 bg-surface-800 hover:bg-surface-700 rounded-md transition-colors"
                >
                  <FiX size={12} />
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <p className="text-surface-200 whitespace-pre-wrap leading-relaxed">
              {message.content}
            </p>
          )
        ) : (
          <div className="prose-chat prose prose-invert max-w-none">
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex, rehypeHighlight]}
              components={markdownComponents}
            >
              {message.content}
            </ReactMarkdown>
          </div>
        )}

        {/* Citations */}
        {!isUser && message.citations?.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1">
            {message.citations.map((cite, i) => (
              <button
                key={i}
                onClick={() => setActiveCitations(message.citations)}
                className="citation-badge"
              >
                <FiBookOpen size={11} className="mr-1" />
                {cite.book_title}
                {cite.page_number ? ` p.${cite.page_number}` : ""}
              </button>
            ))}
          </div>
        )}

        {/* User message actions */}
        {isUser && !isEditing && (
          <div className="flex items-center gap-2 pt-1 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              onClick={handleCopy}
              className="flex items-center gap-1.5 px-2 py-1 text-xs text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-md transition-colors"
            >
              {copied ? <FiCheck size={12} /> : <FiCopy size={12} />}
              {copied ? "Copied" : "Copy"}
            </button>
            <button
              onClick={() => setIsEditing(true)}
              className="flex items-center gap-1.5 px-2 py-1 text-xs text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-md transition-colors"
            >
              <FiEdit2 size={12} />
              Edit
            </button>
            <button
              onClick={() => onResend?.(message)}
              className="flex items-center gap-1.5 px-2 py-1 text-xs text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-md transition-colors"
            >
              <FiRefreshCw size={12} />
              Resend
            </button>
          </div>
        )}

        {/* Assistant message actions */}
        {!isUser && (
          <div className="flex items-center gap-2 pt-1 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              onClick={handleCopy}
              className="flex items-center gap-1.5 px-2 py-1 text-xs text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-md transition-colors"
            >
              {copied ? <FiCheck size={12} /> : <FiCopy size={12} />}
              {copied ? "Copied" : "Copy"}
            </button>
            {message.citations?.length > 0 && (
              <button
                onClick={() => setActiveCitations(message.citations)}
                className="flex items-center gap-1.5 px-2 py-1 text-xs text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-md transition-colors"
              >
                <FiBookOpen size={12} />
                {message.citations.length} source{message.citations.length > 1 ? "s" : ""}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** Streaming message (partial, no metadata yet) */
export function StreamingMessage({ text, reasoning }) {
  const showReasoning = useChatStore((s) => s.settings.showReasoning);

  return (
    <div className="group flex gap-4 px-4 py-6 bg-surface-900/40 animate-fade-in">
      <div className="shrink-0 w-8 h-8 rounded-lg flex items-center justify-center text-sm font-bold bg-emerald-500/20 text-emerald-400">
        M
      </div>
      <div className="flex-1 min-w-0 space-y-2">
        <span className="text-sm font-semibold text-surface-200">Personal-GPT</span>
        {reasoning && showReasoning && <ReasoningBlock text={reasoning} />}
        {text ? (
          <div className="prose-chat prose prose-invert max-w-none">
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex, rehypeHighlight]}
              components={markdownComponents}
            >
              {text}
            </ReactMarkdown>
            <span className="inline-block w-2 h-4 bg-accent animate-pulse-dot ml-0.5 align-middle rounded-sm" />
          </div>
        ) : (
          <TypingIndicator />
        )}
      </div>
    </div>
  );
}

function TypingIndicator() {
  return (
    <div className="flex items-center gap-1.5 py-2">
      <span className="typing-dot" />
      <span className="typing-dot" />
      <span className="typing-dot" />
    </div>
  );
}

function ConfidenceBadge({ value }) {
  const pct = Math.round(value * 100);
  const color =
    pct >= 80 ? "text-emerald-400 bg-emerald-400/10" :
    pct >= 50 ? "text-amber-400 bg-amber-400/10" :
    "text-red-400 bg-red-400/10";

  return (
    <span className={clsx("text-xs px-1.5 py-0.5 rounded font-medium", color)}>
      {pct}% confident
    </span>
  );
}

function ReasoningBlock({ text }) {
  const [open, setOpen] = React.useState(false);
  return (
    <div className="border border-surface-700 rounded-lg overflow-hidden mb-2">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-2 w-full px-3 py-2 text-xs font-medium text-surface-400 hover:text-surface-300 bg-surface-800/50 transition-colors"
      >
        <FiChevronRight
          size={12}
          className={clsx("transition-transform", open && "rotate-90")}
        />
        Reasoning Trace
      </button>
      {open && (
        <div className="px-3 py-2 text-xs text-surface-500 whitespace-pre-wrap font-mono leading-relaxed bg-surface-900/50">
          {text}
        </div>
      )}
    </div>
  );
}

/** Custom markdown components */
const markdownComponents = {
  code({ node, inline, className, children, ...props }) {
    if (inline) {
      return (
        <code
          className="px-1.5 py-0.5 bg-surface-800 border border-surface-700 rounded text-sm text-accent-light font-mono"
          {...props}
        >
          {children}
        </code>
      );
    }
    return (
      <div className="relative group/code my-3">
        <CopyCodeButton code={String(children).replace(/\n$/, "")} />
        <pre className="bg-surface-900 border border-surface-700 rounded-lg p-4 overflow-x-auto">
          <code className={className} {...props}>
            {children}
          </code>
        </pre>
      </div>
    );
  },
  a({ href, children }) {
    return (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="text-accent-light hover:text-accent underline underline-offset-2"
      >
        {children}
      </a>
    );
  },
};

function CopyCodeButton({ code }) {
  const [copied, setCopied] = React.useState(false);
  return (
    <button
      onClick={() => {
        navigator.clipboard.writeText(code);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      }}
      className="absolute top-2 right-2 p-1.5 text-surface-500 hover:text-surface-200 bg-surface-800 hover:bg-surface-700 rounded-md opacity-0 group-hover/code:opacity-100 transition-all text-xs"
    >
      {copied ? <FiCheck size={14} /> : <FiCopy size={14} />}
    </button>
  );
}
