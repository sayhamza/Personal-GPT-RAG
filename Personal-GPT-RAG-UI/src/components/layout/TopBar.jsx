import React from "react";
import { FiMenu } from "react-icons/fi";
import useChatStore from "../../store/chatStore";

export default function TopBar() {
  const sidebarOpen = useChatStore((s) => s.sidebarOpen);
  const toggleSidebar = useChatStore((s) => s.toggleSidebar);
  const conversations = useChatStore((s) => s.conversations);
  const activeConversationId = useChatStore((s) => s.activeConversationId);

  const activeConvo = conversations.find(
    (c) => c.id === activeConversationId
  );

  return (
    <header className="flex items-center gap-3 px-4 py-3 border-b border-surface-800 bg-surface-950/80 backdrop-blur-sm shrink-0">
      {!sidebarOpen && (
        <button
          onClick={toggleSidebar}
          className="p-2 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
          title="Open sidebar"
        >
          <FiMenu size={18} />
        </button>
      )}
      <div className="flex items-center gap-2 min-w-0 flex-1">
        <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-accent to-emerald-500 flex items-center justify-center text-white text-xs font-bold shrink-0">
          M
        </div>
        <h1 className="text-sm font-semibold text-surface-200 truncate">
          {activeConvo?.title || "Personal-GPT"}
        </h1>
      </div>
    </header>
  );
}
