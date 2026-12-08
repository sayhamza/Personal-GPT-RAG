import React, { useState, useRef, useEffect } from "react";
import clsx from "clsx";
import {
  FiPlus,
  FiMessageSquare,
  FiTrash2,
  FiEdit3,
  FiCheck,
  FiX,
  FiSearch,
  FiSettings,
  FiUpload,
  FiChevronLeft,
  FiCloud,
  FiDatabase,
  FiUser,
  FiLogOut,
  FiChevronUp,
} from "react-icons/fi";
import useChatStore from "../../store/chatStore";
import useAuthStore from "../../store/authStore";

export default function Sidebar({ onOpenSettings, onOpenUpload, onOpenDriveSync, onOpenKnowledgeBase }) {
  const {
    conversations,
    activeConversationId,
    sidebarOpen,
    searchQuery,
    newChat,
    selectConversation,
    deleteConversation,
    renameConversation,
    toggleSidebar,
    setSearchQuery,
  } = useChatStore();

  const user = useAuthStore((s) => s.user);
  const logoutUser = useAuthStore((s) => s.logoutUser);

  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const [accountOpen, setAccountOpen] = useState(false);
  const accountRef = useRef(null);

  useEffect(() => {
    function handleClickOutside(e) {
      if (accountRef.current && !accountRef.current.contains(e.target)) {
        setAccountOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);
  const editRef = useRef(null);

  useEffect(() => {
    if (editingId && editRef.current) editRef.current.focus();
  }, [editingId]);

  const filtered = conversations.filter((c) =>
    c.title.toLowerCase().includes(searchQuery.toLowerCase())
  );

  // Group by date
  const today = new Date();
  const groups = { Today: [], Yesterday: [], "Previous 7 Days": [], Older: [] };
  filtered.forEach((c) => {
    const d = new Date(c.updatedAt || c.createdAt);
    const diff = Math.floor((today - d) / 86400000);
    if (diff === 0) groups["Today"].push(c);
    else if (diff === 1) groups["Yesterday"].push(c);
    else if (diff <= 7) groups["Previous 7 Days"].push(c);
    else groups["Older"].push(c);
  });

  const handleRename = (id) => {
    if (editTitle.trim()) {
      renameConversation(id, editTitle.trim());
    }
    setEditingId(null);
  };

  const handleDelete = (e, id) => {
    e.stopPropagation();
    deleteConversation(id);
  };

  return (
    <aside
      className={clsx(
        "flex flex-col h-full bg-surface-950 border-r border-surface-800 transition-all duration-300 ease-in-out",
        sidebarOpen ? "w-72" : "w-0 overflow-hidden"
      )}
    >
      {/* Header */}
      <div className="flex items-center justify-between p-3 border-b border-surface-800">
        <button
          onClick={newChat}
          className="flex items-center gap-2 px-3 py-2 text-sm font-medium text-surface-200 bg-surface-800 hover:bg-surface-700 rounded-lg transition-colors flex-1 mr-2"
        >
          <FiPlus size={16} />
          New Chat
        </button>
        <button
          onClick={toggleSidebar}
          className="p-2 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
          title="Close sidebar"
        >
          <FiChevronLeft size={18} />
        </button>
      </div>

      {/* Search */}
      <div className="px-3 pt-3 pb-1">
        <div className="relative">
          <FiSearch
            className="absolute left-3 top-1/2 -translate-y-1/2 text-surface-500"
            size={14}
          />
          <input
            type="text"
            placeholder="Search conversations"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-3 py-2 text-sm bg-surface-900 border border-surface-700 rounded-lg text-surface-200 placeholder-surface-500 focus:outline-none focus:border-accent transition-colors"
          />
        </div>
      </div>

      {/* Conversation List */}
      <nav className="flex-1 overflow-y-auto px-2 py-2 space-y-4">
        {Object.entries(groups).map(
          ([label, items]) =>
            items.length > 0 && (
              <div key={label}>
                <h3 className="px-2 mb-1 text-xs font-semibold text-surface-500 uppercase tracking-wider">
                  {label}
                </h3>
                <div className="space-y-0.5">
                  {items.map((c) => (
                    <ConversationItem
                      key={c.id}
                      convo={c}
                      isActive={c.id === activeConversationId}
                      isEditing={editingId === c.id}
                      editTitle={editTitle}
                      editRef={editRef}
                      onSelect={() => selectConversation(c.id)}
                      onStartEdit={() => {
                        setEditingId(c.id);
                        setEditTitle(c.title);
                      }}
                      onEditChange={setEditTitle}
                      onEditSave={() => handleRename(c.id)}
                      onEditCancel={() => setEditingId(null)}
                      onDelete={(e) => handleDelete(e, c.id)}
                    />
                  ))}
                </div>
              </div>
            )
        )}
        {filtered.length === 0 && (
          <p className="text-center text-sm text-surface-500 py-8">
            No conversations found
          </p>
        )}
      </nav>

      {/* Bottom Actions */}
      <div className="p-3 border-t border-surface-800 space-y-1">
        <button
          onClick={onOpenKnowledgeBase}
          className="flex items-center gap-3 w-full px-3 py-2 text-sm text-surface-300 hover:bg-surface-800 rounded-lg transition-colors"
        >
          <FiDatabase size={16} />
          Knowledge Base
        </button>
        <button
          onClick={onOpenDriveSync}
          className="flex items-center gap-3 w-full px-3 py-2 text-sm text-surface-300 hover:bg-surface-800 rounded-lg transition-colors"
        >
          <FiCloud size={16} />
          Google Drive Sync
        </button>
        <button
          onClick={onOpenUpload}
          className="flex items-center gap-3 w-full px-3 py-2 text-sm text-surface-300 hover:bg-surface-800 rounded-lg transition-colors"
        >
          <FiUpload size={16} />
          Upload Documents
        </button>
        <button
          onClick={onOpenSettings}
          className="flex items-center gap-3 w-full px-3 py-2 text-sm text-surface-300 hover:bg-surface-800 rounded-lg transition-colors"
        >
          <FiSettings size={16} />
          Settings
        </button>

        {/* Account */}
        {user && (
          <div ref={accountRef} className="relative">
            <button
              onClick={() => setAccountOpen((o) => !o)}
              className={clsx(
                "flex items-center gap-3 w-full px-3 py-2 text-sm rounded-lg transition-colors",
                accountOpen
                  ? "bg-surface-800 text-surface-100"
                  : "text-surface-300 hover:bg-surface-800"
              )}
            >
              <span className="flex items-center justify-center w-6 h-6 rounded-full bg-accent/20 text-accent shrink-0">
                <FiUser size={13} />
              </span>
              <span className="flex-1 truncate text-left">{user.username}</span>
              <FiChevronUp
                size={14}
                className={clsx(
                  "shrink-0 transition-transform duration-200 text-surface-500",
                  accountOpen ? "rotate-0" : "rotate-180"
                )}
              />
            </button>

            {accountOpen && (
              <div className="absolute bottom-full left-0 right-0 mb-1 bg-surface-900 border border-surface-700 rounded-xl shadow-xl overflow-hidden">
                {/* User header */}
                <div className="flex items-center gap-3 px-4 py-3 border-b border-surface-800">
                  <div className="w-9 h-9 rounded-full bg-gradient-to-br from-accent to-emerald-500 flex items-center justify-center text-white text-sm font-bold shrink-0">
                    {user.username?.[0]?.toUpperCase() ?? "U"}
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-surface-100 truncate">{user.username}</p>
                    <p className="text-xs text-surface-500 truncate">{user.email ?? "Signed in"}</p>
                  </div>
                </div>
                {/* Actions */}
                <div className="p-1.5 space-y-0.5">
                  <button
                    className="flex items-center gap-3 w-full px-3 py-2 text-sm text-surface-300 hover:bg-surface-800 hover:text-surface-100 rounded-lg transition-colors"
                    onClick={() => setAccountOpen(false)}
                  >
                    <FiUser size={15} className="shrink-0" />
                    Profile
                  </button>
                  <button
                    onClick={() => { setAccountOpen(false); logoutUser(); }}
                    className="flex items-center gap-3 w-full px-3 py-2 text-sm text-red-400 hover:bg-red-400/10 hover:text-red-300 rounded-lg transition-colors"
                  >
                    <FiLogOut size={15} className="shrink-0" />
                    Log out
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}

function ConversationItem({
  convo,
  isActive,
  isEditing,
  editTitle,
  editRef,
  onSelect,
  onStartEdit,
  onEditChange,
  onEditSave,
  onEditCancel,
  onDelete,
}) {
  return (
    <div
      onClick={!isEditing ? onSelect : undefined}
      className={clsx(
        "group flex items-center gap-2 px-3 py-2 rounded-lg cursor-pointer transition-colors text-sm",
        isActive
          ? "bg-surface-800 text-surface-100"
          : "text-surface-400 hover:bg-surface-800/50 hover:text-surface-200"
      )}
    >
      <FiMessageSquare size={14} className="shrink-0 opacity-60" />
      {isEditing ? (
        <div className="flex items-center gap-1 flex-1 min-w-0">
          <input
            ref={editRef}
            value={editTitle}
            onChange={(e) => onEditChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onEditSave();
              if (e.key === "Escape") onEditCancel();
            }}
            className="flex-1 min-w-0 bg-surface-700 border border-surface-600 rounded px-2 py-0.5 text-sm text-surface-100 focus:outline-none focus:border-accent"
          />
          <button onClick={onEditSave} className="text-green-400 hover:text-green-300 p-0.5">
            <FiCheck size={14} />
          </button>
          <button onClick={onEditCancel} className="text-surface-400 hover:text-surface-200 p-0.5">
            <FiX size={14} />
          </button>
        </div>
      ) : (
        <>
          <span className="truncate flex-1">{convo.title}</span>
          <div className="hidden group-hover:flex items-center gap-0.5 shrink-0">
            <button
              onClick={(e) => {
                e.stopPropagation();
                onStartEdit();
              }}
              className="p-1 text-surface-500 hover:text-surface-200 rounded"
              title="Rename"
            >
              <FiEdit3 size={12} />
            </button>
            <button
              onClick={onDelete}
              className="p-1 text-surface-500 hover:text-red-400 rounded"
              title="Delete"
            >
              <FiTrash2 size={12} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}
