import React from "react";
import { FiX, FiMoon, FiZap, FiEye } from "react-icons/fi";
import clsx from "clsx";
import useChatStore from "../../store/chatStore";
export default function SettingsModal({ open, onClose }) {
  const settings = useChatStore((s) => s.settings);
  const updateSettings = useChatStore((s) => s.updateSettings);
  const clearAllConversations = useChatStore((s) => s.clearAllConversations);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="bg-surface-900 border border-surface-700 rounded-2xl w-full max-w-md mx-4 shadow-2xl animate-fade-in">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-surface-800">
          <h2 className="text-lg font-semibold text-surface-100">Settings</h2>
          <button
            onClick={onClose}
            className="p-1.5 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
          >
            <FiX size={18} />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 space-y-6">
          {/* Theme */}
          <SettingRow
            icon={<FiMoon size={16} />}
            label="Dark Mode"
            description="Toggle dark/light appearance"
          >
            <Toggle
              checked={settings.theme === "dark"}
              onChange={(v) => updateSettings({ theme: v ? "dark" : "light" })}
            />
          </SettingRow>

          {/* Streaming */}
          <SettingRow
            icon={<FiZap size={16} />}
            label="Streaming Responses"
            description="Show tokens as they arrive via WebSocket"
          >
            <Toggle
              checked={settings.streamingEnabled}
              onChange={(v) => updateSettings({ streamingEnabled: v })}
            />
          </SettingRow>

          {/* Show Reasoning */}
          <SettingRow
            icon={<FiEye size={16} />}
            label="Show Reasoning"
            description="Display the RAG pipeline's reasoning trace"
          >
            <Toggle
              checked={settings.showReasoning}
              onChange={(v) => updateSettings({ showReasoning: v })}
            />
          </SettingRow>

          {/* Font Size */}
          <SettingRow
            icon={<span className="text-sm font-bold">A</span>}
            label="Font Size"
            description="Adjust chat text size"
          >
            <select
              value={settings.fontSize}
              onChange={(e) => updateSettings({ fontSize: e.target.value })}
              className="bg-surface-800 border border-surface-700 rounded-lg px-3 py-1.5 text-sm text-surface-200 focus:outline-none focus:border-accent"
            >
              <option value="sm">Small</option>
              <option value="base">Medium</option>
              <option value="lg">Large</option>
            </select>
          </SettingRow>

          {/* Language preference */}
          <SettingRow
            icon={<span className="text-sm font-bold">🌐</span>}
            label="Response Language"
            description="Preferred language for answers"
          >
            <select
              value={settings.language}
              onChange={(e) => updateSettings({ language: e.target.value })}
              className="bg-surface-800 border border-surface-700 rounded-lg px-3 py-1.5 text-sm text-surface-200 focus:outline-none focus:border-accent"
            >
              <option value="auto">Auto-detect</option>
              <option value="en">English</option>
              <option value="ur">Urdu</option>
              <option value="hi">Hindi</option>
              <option value="roman_ur">Roman Urdu</option>
            </select>
          </SettingRow>

          {/* Danger zone */}
          <div className="pt-4 border-t border-surface-800">
            <button
              onClick={() => {
                if (window.confirm("Delete all conversations? This cannot be undone.")) {
                  clearAllConversations();
                  onClose();
                }
              }}
              className="w-full py-2.5 text-sm font-medium text-red-400 border border-red-400/30 hover:bg-red-400/10 rounded-xl transition-colors"
            >
              Clear All Conversations
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function SettingRow({ icon, label, description, children }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 min-w-0">
        <span className="shrink-0 text-surface-400">{icon}</span>
        <div className="min-w-0">
          <p className="text-sm font-medium text-surface-200">{label}</p>
          <p className="text-xs text-surface-500">{description}</p>
        </div>
      </div>
      {children}
    </div>
  );
}

function Toggle({ checked, onChange }) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={clsx(
        "relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors duration-200 cursor-pointer",
        checked ? "bg-accent" : "bg-surface-700"
      )}
    >
      <span
        className={clsx(
          "pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-lg transition-transform duration-200",
          checked ? "translate-x-5" : "translate-x-0"
        )}
      />
    </button>
  );
}
