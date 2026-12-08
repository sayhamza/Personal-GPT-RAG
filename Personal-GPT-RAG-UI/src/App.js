import React, { useState, useEffect } from "react";
import { Routes, Route, useLocation, useNavigate } from "react-router-dom";
import Sidebar from "./components/layout/Sidebar";
import TopBar from "./components/layout/TopBar";
import OfflineBanner from "./components/layout/OfflineBanner";
import ChatWindow from "./components/chat/ChatWindow";
import ChatInput from "./components/chat/ChatInput";
import CitationPanel from "./components/chat/CitationPanel";
import SettingsModal from "./components/layout/SettingsModal";
import UploadModal from "./components/ingestion/UploadModal";
import DriveSyncModal from "./components/ingestion/DriveSyncModal";
import KnowledgeBaseModal from "./components/ingestion/KnowledgeBaseModal";
import LoginPage from "./components/auth/LoginPage";
import useChatStore from "./store/chatStore";
import useAuthStore from "./store/authStore";

export default function App() {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [driveSyncOpen, setDriveSyncOpen] = useState(false);
  const [kbOpen, setKbOpen] = useState(false);

  const newChat = useChatStore((s) => s.newChat);
  const toggleSidebar = useChatStore((s) => s.toggleSidebar);
  const setCurrentUserId = useChatStore((s) => s.setCurrentUserId);
  const clearForLogout = useChatStore((s) => s.clearForLogout);

  const { isAuthenticated, isLoading, user, checkAuth } = useAuthStore();
  const [initialCheckDone, setInitialCheckDone] = useState(false);

  // Check authentication on mount
  useEffect(() => {
    checkAuth().finally(() => setInitialCheckDone(true));
  }, [checkAuth]);

  // Scope chat store to the current user (only act after loading finishes)
  useEffect(() => {
    if (isLoading) return; // wait for auth check to finish
    if (isAuthenticated && user?.id) {
      setCurrentUserId(String(user.id));
    } else {
      clearForLogout();
    }
  }, [isAuthenticated, isLoading, user, setCurrentUserId, clearForLogout]);

  // Global keyboard shortcuts
  useEffect(() => {
    if (!isAuthenticated) return;
    const handle = (e) => {
      // Ctrl+Shift+N → New chat
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        newChat();
      }
      // Ctrl+B → Toggle sidebar
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggleSidebar();
      }
      // Ctrl+U → Upload
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "u") {
        e.preventDefault();
        setUploadOpen(true);
      }
      // Ctrl+, → Settings
      if ((e.ctrlKey || e.metaKey) && e.key === ",") {
        e.preventDefault();
        setSettingsOpen(true);
      }
      // Ctrl+K → Knowledge Base
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setKbOpen(true);
      }
      // Escape → Close modals
      if (e.key === "Escape") {
        setSettingsOpen(false);
        setUploadOpen(false);
        setDriveSyncOpen(false);
        setKbOpen(false);
      }
    };
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, [newChat, toggleSidebar, isAuthenticated]);

  // Loading state – only for the initial auth check
  if (!initialCheckDone) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-gray-900">
        <div className="flex flex-col items-center gap-3">
          <svg className="animate-spin h-8 w-8 text-emerald-400" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
          </svg>
          <span className="text-gray-400 text-sm">Loading...</span>
        </div>
      </div>
    );
  }

  // Auth routes (unauthenticated users) – single LoginPage to preserve state across steps
  if (!isAuthenticated) {
    return (
      <Routes>
        <Route path="/register" element={<LoginPage key="auth" initialView="register" />} />
        <Route path="*" element={<LoginPage key="auth" />} />
      </Routes>
    );
  }

  // Authenticated app
  return <AuthenticatedApp
    settingsOpen={settingsOpen} setSettingsOpen={setSettingsOpen}
    uploadOpen={uploadOpen} setUploadOpen={setUploadOpen}
    driveSyncOpen={driveSyncOpen} setDriveSyncOpen={setDriveSyncOpen}
    kbOpen={kbOpen} setKbOpen={setKbOpen}
  />;
}

function AuthenticatedApp({ settingsOpen, setSettingsOpen, uploadOpen, setUploadOpen, driveSyncOpen, setDriveSyncOpen, kbOpen, setKbOpen }) {
  const location = useLocation();
  const navigate = useNavigate();
  const activeConversationId = useChatStore((s) => s.activeConversationId);
  const selectConversation = useChatStore((s) => s.selectConversation);
  const conversations = useChatStore((s) => s.conversations);

  // Sync URL → store: on mount, if URL has a chat ID, select it
  useEffect(() => {
    const match = location.pathname.match(/^\/chat\/(.+)/);
    if (match) {
      const urlId = match[1];
      if (urlId !== activeConversationId && conversations.some((c) => c.id === urlId)) {
        selectConversation(urlId);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Sync store → URL: when active chat changes, update URL
  useEffect(() => {
    if (!activeConversationId) return;
    const expected = `/chat/${activeConversationId}`;
    if (!location.pathname.startsWith("/settings") && !location.pathname.startsWith("/upload") &&
        !location.pathname.startsWith("/drive-sync") && !location.pathname.startsWith("/knowledge-base") &&
        location.pathname !== expected) {
      navigate(expected, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeConversationId]);

  // Sync URL path to modal state
  useEffect(() => {
    const path = location.pathname;
    if (path === "/settings") setSettingsOpen(true);
    else if (path === "/upload") setUploadOpen(true);
    else if (path === "/drive-sync") setDriveSyncOpen(true);
    else if (path === "/knowledge-base") setKbOpen(true);
  }, [location.pathname, setSettingsOpen, setUploadOpen, setDriveSyncOpen, setKbOpen]);

  const closeModal = (setter) => () => {
    setter(false);
    navigate(`/chat/${activeConversationId}`, { replace: true });
  };

  return (
    <Routes>
      <Route path="*" element={
        <div className="flex h-screen w-screen bg-surface-950 text-surface-200 overflow-hidden">
          <OfflineBanner />
          <Sidebar
            onOpenSettings={() => { setSettingsOpen(true); navigate("/settings"); }}
            onOpenUpload={() => { setUploadOpen(true); navigate("/upload"); }}
            onOpenDriveSync={() => { setDriveSyncOpen(true); navigate("/drive-sync"); }}
            onOpenKnowledgeBase={() => { setKbOpen(true); navigate("/knowledge-base"); }}
          />

          <main className="flex-1 flex flex-col min-w-0">
            <TopBar />
            <ChatWindow />
            <ChatInput />
          </main>

          <CitationPanel />

          <SettingsModal open={settingsOpen} onClose={closeModal(setSettingsOpen)} />
          <UploadModal open={uploadOpen} onClose={closeModal(setUploadOpen)} />
          <DriveSyncModal open={driveSyncOpen} onClose={closeModal(setDriveSyncOpen)} />
          <KnowledgeBaseModal open={kbOpen} onClose={closeModal(setKbOpen)} />
        </div>
      } />
    </Routes>
  );
}
