import React from "react";
import { FiX, FiBookOpen, FiChevronRight } from "react-icons/fi";
import clsx from "clsx";
import useChatStore from "../../store/chatStore";

export default function CitationPanel() {
  const citations = useChatStore((s) => s.activeCitations);
  const isOpen = useChatStore((s) => s.citationPanelOpen);
  const setCitationPanel = useChatStore((s) => s.setCitationPanel);

  if (!isOpen || !citations?.length) return null;

  return (
    <aside className="w-80 h-full border-l border-surface-800 bg-surface-950 flex flex-col animate-slide-in">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-surface-800">
        <div className="flex items-center gap-2">
          <FiBookOpen size={16} className="text-accent-light" />
          <h2 className="text-sm font-semibold text-surface-200">
            Sources ({citations.length})
          </h2>
        </div>
        <button
          onClick={() => setCitationPanel(false)}
          className="p-1.5 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
        >
          <FiX size={16} />
        </button>
      </div>

      {/* Citations list */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        {citations.map((cite, i) => (
          <CitationCard key={i} index={i + 1} citation={cite} />
        ))}
      </div>
    </aside>
  );
}

function CitationCard({ index, citation }) {
  const [expanded, setExpanded] = React.useState(false);

  return (
    <div className="bg-surface-900 border border-surface-700 rounded-xl overflow-hidden">
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex items-center gap-3 w-full px-3 py-3 text-left hover:bg-surface-800/50 transition-colors"
      >
        <span className="shrink-0 w-6 h-6 rounded-md bg-accent/20 text-accent-light text-xs font-bold flex items-center justify-center">
          {index}
        </span>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-surface-200 truncate">
            {citation.book_title || "Unknown Source"}
          </p>
          <p className="text-xs text-surface-500">
            {[
              citation.chapter && `Ch. ${citation.chapter}`,
              citation.page_number && `Page ${citation.page_number}`,
            ]
              .filter(Boolean)
              .join(" Ã‚Â· ") || "No location info"}
          </p>
        </div>
        <FiChevronRight
          size={14}
          className={clsx(
            "text-surface-500 transition-transform",
            expanded && "rotate-90"
          )}
        />
      </button>
      {expanded && citation.text_snippet && (
        <div className="px-3 pb-3 pt-0">
          <div className="p-3 bg-surface-800/50 rounded-lg border border-surface-700">
            <p className="text-xs text-surface-300 leading-relaxed whitespace-pre-wrap">
              {citation.text_snippet}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
