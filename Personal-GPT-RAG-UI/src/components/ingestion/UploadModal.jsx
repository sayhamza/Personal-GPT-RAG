import React, { useCallback, useState } from "react";
import { FiX, FiUploadCloud, FiFile, FiCheck, FiAlertCircle, FiLoader } from "react-icons/fi";
import clsx from "clsx";
import { uploadDocument, getIngestStatus } from "../../services/api";

export default function UploadModal({ open, onClose }) {
  const [files, setFiles] = useState([]); // {file, bookTitle, author, language, status, progress, taskId, error}
  const [dragOver, setDragOver] = useState(false);

  // Reset file list every time the modal opens
  const prevOpen = React.useRef(false);
  React.useEffect(() => {
    if (open && !prevOpen.current) {
      setFiles([]);
    }
    prevOpen.current = open;
  }, [open]);

  const addFiles = useCallback((fileList) => {
    const newFiles = Array.from(fileList).map((f) => ({
      file: f,
      bookTitle: f.name.replace(/\.[^.]+$/, ""),
      author: "",
      language: "",
      status: "pending", // pending | uploading | processing | done | error
      progress: 0,
      taskId: null,
      error: null,
    }));
    setFiles((prev) => [...prev, ...newFiles]);
  }, []);

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    addFiles(e.dataTransfer.files);
  };

  const updateFile = (idx, patch) => {
    setFiles((prev) => prev.map((f, i) => (i === idx ? { ...f, ...patch } : f)));
  };

  const removeFile = (idx) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const uploadAll = async () => {
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      if (f.status !== "pending") continue;

      updateFile(i, { status: "uploading", progress: 0 });

      try {
        const res = await uploadDocument(f.file, {
          bookTitle: f.bookTitle,
          author: f.author,
          language: f.language || undefined,
          onProgress: (pe) => {
            const pct = Math.round((pe.loaded / pe.total) * 100);
            updateFile(i, { progress: pct });
          },
        });

        updateFile(i, {
          status: "processing",
          progress: 100,
          taskId: res.task_id,
        });

        // Poll ingestion status
        pollIngestStatus(i, res.task_id);
      } catch (err) {
        updateFile(i, {
          status: "error",
          error: err.message || "Upload failed",
        });
      }
    }
  };

  const pollIngestStatus = async (idx, taskId) => {
    let delay = 2000;
    const maxDelay = 10000;
    const maxAttempts = 60;
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      await wait(delay);
      try {
        const status = await getIngestStatus(taskId);
        if (status.status === "completed") {
          updateFile(idx, { status: "done", progress: 100 });
          return;
        }
        if (status.status === "failed") {
          updateFile(idx, { status: "error", error: status.error || "Ingestion failed" });
          return;
        }
        updateFile(idx, { progress: Math.round(status.progress * 100) });
        // Reset delay when progress is moving, back off when idle
        delay = status.progress > 0 ? 2000 : Math.min(delay * 1.5, maxDelay);
      } catch {
        delay = Math.min(delay * 1.5, maxDelay);
      }
    }
    updateFile(idx, { status: "error", error: "Ingestion timed out" });
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="bg-surface-900 border border-surface-700 rounded-2xl w-full max-w-lg mx-4 shadow-2xl animate-fade-in max-h-[85vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-surface-800 shrink-0">
          <h2 className="text-lg font-semibold text-surface-100">Upload Documents</h2>
          <button
            onClick={onClose}
            className="p-1.5 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
          >
            <FiX size={18} />
          </button>
        </div>

        {/* Drop Zone */}
        <div className="p-6 space-y-4 flex-1 overflow-y-auto">
          <div
            onDrop={handleDrop}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            className={clsx(
              "border-2 border-dashed rounded-xl p-8 text-center transition-colors cursor-pointer",
              dragOver
                ? "border-accent bg-accent/5"
                : "border-surface-700 hover:border-surface-500"
            )}
            onClick={() => document.getElementById("upload-file-input")?.click()}
          >
            <FiUploadCloud
              size={32}
              className="mx-auto mb-3 text-surface-500"
            />
            <p className="text-sm text-surface-300">
              Drop PDF or TXT files here, or click to browse
            </p>
            <p className="text-xs text-surface-500 mt-1">
              Supports Urdu, Hindi, English, Roman English
            </p>
            <input
              id="upload-file-input"
              type="file"
              accept=".pdf,.txt"
              multiple
              className="hidden"
              onChange={(e) => addFiles(e.target.files)}
            />
          </div>

          {/* File list */}
          {files.length > 0 && (
            <div className="space-y-2">
              {files.map((f, i) => (
                <FileRow
                  key={i}
                  entry={f}
                  onUpdate={(patch) => updateFile(i, patch)}
                  onRemove={() => removeFile(i)}
                />
              ))}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-4 border-t border-surface-800 shrink-0">
          <span className="text-xs text-surface-500">
            {files.length} file{files.length !== 1 ? "s" : ""} selected
          </span>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-4 py-2 text-sm text-surface-300 hover:bg-surface-800 rounded-xl transition-colors"
            >
              Close
            </button>
            <button
              onClick={uploadAll}
              disabled={files.every((f) => f.status !== "pending")}
              className="px-4 py-2 text-sm font-medium text-white bg-accent hover:bg-accent-hover rounded-xl transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              Upload All
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function FileRow({ entry, onUpdate, onRemove }) {
  const statusIcon = {
    pending: <FiFile size={16} className="text-surface-400" />,
    uploading: <FiLoader size={16} className="text-accent animate-spin" />,
    processing: <FiLoader size={16} className="text-amber-400 animate-spin" />,
    done: <FiCheck size={16} className="text-emerald-400" />,
    error: <FiAlertCircle size={16} className="text-red-400" />,
  };

  return (
    <div className="flex items-center gap-3 p-3 bg-surface-800/50 border border-surface-700 rounded-xl">
      <span className="shrink-0">{statusIcon[entry.status]}</span>
      <div className="flex-1 min-w-0 space-y-1">
        <div className="flex items-center gap-2">
          <input
            value={entry.bookTitle}
            onChange={(e) => onUpdate({ bookTitle: e.target.value })}
            placeholder="Book title"
            disabled={entry.status !== "pending"}
            className="flex-1 min-w-0 bg-transparent text-sm text-surface-200 placeholder-surface-500 focus:outline-none truncate"
          />
          <span className="text-xs text-surface-500 shrink-0">
            {(entry.file.size / 1024 / 1024).toFixed(1)}MB
          </span>
        </div>
        {(entry.status === "uploading" || entry.status === "processing") && (
          <div className="confidence-meter">
            <div
              className={clsx(
                "confidence-meter-fill",
                entry.status === "processing" ? "bg-amber-500" : "bg-accent"
              )}
              style={{ width: `${entry.progress}%` }}
            />
          </div>
        )}
        {entry.error && (
          <p className="text-xs text-red-400">{entry.error}</p>
        )}
      </div>
      {(entry.status === "pending" || entry.status === "done" || entry.status === "error") && (
        <button
          onClick={onRemove}
          title={entry.status === "pending" ? "Remove" : "Dismiss"}
          className="shrink-0 p-1 text-surface-500 hover:text-red-400 transition-colors"
        >
          <FiX size={14} />
        </button>
      )}
    </div>
  );
}
