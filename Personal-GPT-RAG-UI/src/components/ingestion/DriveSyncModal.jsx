import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  FiX,
  FiCloud,
  FiRefreshCw,
  FiCheck,
  FiAlertCircle,
  FiLoader,
  FiFile,
  FiDatabase,
} from "react-icons/fi";
import clsx from "clsx";
import { triggerDriveSync, getBatchStatus, getDriveRegistry } from "../../services/api";
import IngestionSocketService from "../../services/ingestionSocket";

export default function DriveSyncModal({ open, onClose }) {
  const [syncState, setSyncState] = useState("idle"); // idle | scanning | syncing | completed | error
  const [stats, setStats] = useState(null);
  const [batchStatus, setBatchStatus] = useState(null);
  const [registry, setRegistry] = useState(null);
  const [error, setError] = useState(null);
  const [forceReingest, setForceReingest] = useState(false);
  const wsRef = useRef(null);
  const pollRef = useRef(null);

  // Load registry on open
  useEffect(() => {
    if (open) {
      loadRegistry();
    }
    return () => {
      if (wsRef.current) wsRef.current.disconnect();
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [open]);

  const loadRegistry = async () => {
    try {
      const data = await getDriveRegistry();
      setRegistry(data);
    } catch {
      // Registry might not have data yet
    }
  };

  const startSync = async () => {
    setSyncState("scanning");
    setError(null);
    setBatchStatus(null);
    setStats(null);

    try {
      const result = await triggerDriveSync({ forceReingest });
      setStats(result);

      if (result.files_to_process === 0) {
        setSyncState("completed");
        setBatchStatus({
          status: "completed",
          progress: 100,
          processed: 0,
          failed: 0,
          total: 0,
          skipped: result.files_already_ingested,
        });
        return;
      }

      // Start WebSocket connection for real-time progress
      setSyncState("syncing");
      connectWebSocket(result.task_id);
    } catch (err) {
      setSyncState("error");
      setError(err.response?.data?.detail || err.message || "Failed to start sync");
    }
  };

  const connectWebSocket = useCallback((taskId) => {
    // Disconnect any existing connection
    if (wsRef.current) wsRef.current.disconnect();

    const ws = new IngestionSocketService(taskId);

    ws.on("progress", (msg) => {
      setBatchStatus(msg);
    });

    ws.on("completed", (msg) => {
      setBatchStatus(msg);
      setSyncState("completed");
      loadRegistry();
    });

    ws.on("failed", (msg) => {
      setSyncState("error");
      setError(msg.error || "Batch ingestion failed");
    });

    ws.on("error", () => {
      // Fallback to polling if WebSocket fails
      fallbackToPoll(taskId);
    });

    ws.connect();
    wsRef.current = ws;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const fallbackToPoll = useCallback((taskId) => {
    // Clear any existing poll
    if (pollRef.current) clearInterval(pollRef.current);

    const poll = async () => {
      try {
        const status = await getBatchStatus(taskId);
        setBatchStatus(status);

        if (status.status === "completed") {
          setSyncState("completed");
          clearInterval(pollRef.current);
          loadRegistry();
        } else if (status.status === "failed") {
          setSyncState("error");
          setError(status.error || "Batch ingestion failed");
          clearInterval(pollRef.current);
        }
      } catch {
        // Retry on network errors
      }
    };

    poll();
    pollRef.current = setInterval(poll, 10000);
  }, []);

  const reset = () => {
    setSyncState("idle");
    setStats(null);
    setBatchStatus(null);
    setError(null);
    if (wsRef.current) wsRef.current.disconnect();
    if (pollRef.current) clearInterval(pollRef.current);
  };

  if (!open) return null;

  const progressPct = batchStatus?.progress || 0;
  const processed = batchStatus?.processed || 0;
  const failed = batchStatus?.failed || 0;
  const eligible = batchStatus?.total || stats?.eligible_files || stats?.files_to_process || 0;
  const totalInDrive = stats?.total_files_found || 0;
  const currentFile = batchStatus?.current_file || "";
  const currentStep = batchStatus?.step || "";
  const skipped = batchStatus?.skipped || stats?.files_already_ingested || 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="bg-surface-900 border border-surface-700 rounded-2xl w-full max-w-xl mx-4 shadow-2xl animate-fade-in max-h-[85vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-surface-800 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-blue-500/20 flex items-center justify-center">
              <FiCloud className="text-blue-400" size={18} />
            </div>
            <h2 className="text-lg font-semibold text-surface-100">Google Drive Sync</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
          >
            <FiX size={18} />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 space-y-5 flex-1 overflow-y-auto">
          {/* Registry Stats */}
          {registry && (
            <div className="flex items-center gap-3 p-3 bg-surface-800/50 rounded-xl border border-surface-700/50">
              <FiDatabase className="text-emerald-400" size={18} />
              <span className="text-sm text-surface-300">
                <span className="font-semibold text-surface-100">{registry.total_ingested}</span>{" "}
                documents already in knowledge base
              </span>
            </div>
          )}

          {/* Idle State */}
          {syncState === "idle" && (
            <div className="space-y-4">
              <p className="text-sm text-surface-400">
                Scan your Google Drive knowledge base folder for new documents. Already-ingested
                files will be skipped automatically.
              </p>

              <label className="flex items-center gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={forceReingest}
                  onChange={(e) => setForceReingest(e.target.checked)}
                  className="w-4 h-4 rounded border-surface-600 text-accent focus:ring-accent bg-surface-800"
                />
                <span className="text-sm text-surface-300">
                  Force re-ingest (re-process all files, even already done)
                </span>
              </label>

              <button
                onClick={startSync}
                className="flex items-center justify-center gap-2 w-full px-4 py-3 bg-accent hover:bg-accent-hover text-white font-medium rounded-xl transition-colors"
              >
                <FiRefreshCw size={16} />
                Sync from Google Drive
              </button>
            </div>
          )}

          {/* Scanning State */}
          {syncState === "scanning" && (
            <div className="flex flex-col items-center py-6 gap-3">
              <FiLoader className="animate-spin text-accent" size={32} />
              <p className="text-sm text-surface-300">Scanning Google Drive folder...</p>
            </div>
          )}

          {/* Syncing State */}
          {syncState === "syncing" && (
            <div className="space-y-4">
              {/* Progress Bar */}
              <div className="space-y-2">
                <div className="flex justify-between text-sm">
                  <span className="text-surface-300">Progress</span>
                  <span className="text-surface-100 font-semibold">{Math.round(progressPct)}%</span>
                </div>
                <div className="w-full h-3 bg-surface-800 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-accent to-emerald-500 rounded-full transition-all duration-500 ease-out"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>

              {/* Stats Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                <StatCard label="Processed" value={processed} color="text-emerald-400" />
                <StatCard label="Failed" value={failed} color="text-red-400" />
                <StatCard label="Skipped" value={skipped} color="text-yellow-400" />
                <StatCard label="Eligible" value={eligible} color="text-sky-400" />
                <StatCard label="Total in Drive" value={totalInDrive || eligible + skipped} color="text-surface-200" />
              </div>

              {/* Current File */}
              {currentFile && (
                <div className="flex items-center gap-2 p-3 bg-surface-800/50 rounded-lg border border-surface-700/50">
                  <FiFile className="text-accent shrink-0" size={14} />
                  <div className="min-w-0 flex-1">
                    <span className="text-xs text-surface-200 block truncate">{currentFile}</span>
                    {currentStep && (
                      <span className="text-xs text-surface-500 capitalize">{currentStep}...</span>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Completed State */}
          {syncState === "completed" && (
            <div className="space-y-4">
              <div className="flex flex-col items-center py-4 gap-2">
                <div className="w-12 h-12 rounded-full bg-emerald-500/20 flex items-center justify-center">
                  <FiCheck className="text-emerald-400" size={24} />
                </div>
                <p className="text-sm font-medium text-surface-100">Sync Complete!</p>
              </div>

              {/* Final Stats */}
              <div className="grid grid-cols-2 gap-3">
                <StatCard label="Processed" value={processed} color="text-emerald-400" />
                <StatCard label="Failed" value={failed} color="text-red-400" />
                <StatCard label="Skipped (already done)" value={skipped} color="text-yellow-400" />
                <StatCard label="Eligible" value={eligible} color="text-sky-400" />
                <StatCard label="Total in Drive" value={totalInDrive || eligible + skipped} color="text-surface-200" />
              </div>

              {/* Failed files list */}
              {batchStatus?.results && batchStatus.results.filter((r) => r.status === "failed").length > 0 && (
                <div className="space-y-2">
                  <h4 className="text-sm font-medium text-red-400">Failed Files:</h4>
                  <div className="max-h-32 overflow-y-auto space-y-1">
                    {batchStatus.results
                      .filter((r) => r.status === "failed")
                      .map((r, i) => (
                        <div
                          key={i}
                          className="flex items-start gap-2 text-xs p-2 bg-red-500/10 rounded-lg border border-red-500/20"
                        >
                          <FiAlertCircle className="text-red-400 shrink-0 mt-0.5" size={12} />
                          <div className="min-w-0">
                            <span className="text-surface-200 block truncate">{r.file}</span>
                            <span className="text-red-300/70">{r.error}</span>
                          </div>
                        </div>
                      ))}
                  </div>
                </div>
              )}

              <button
                onClick={reset}
                className="flex items-center justify-center gap-2 w-full px-4 py-3 bg-surface-800 hover:bg-surface-700 text-surface-200 font-medium rounded-xl transition-colors"
              >
                <FiRefreshCw size={16} />
                Sync Again
              </button>
            </div>
          )}

          {/* Error State */}
          {syncState === "error" && (
            <div className="space-y-4">
              <div className="flex flex-col items-center py-4 gap-2">
                <div className="w-12 h-12 rounded-full bg-red-500/20 flex items-center justify-center">
                  <FiAlertCircle className="text-red-400" size={24} />
                </div>
                <p className="text-sm font-medium text-red-400">Sync Failed</p>
                <p className="text-xs text-surface-400 text-center max-w-sm">{error}</p>
              </div>

              <button
                onClick={reset}
                className="flex items-center justify-center gap-2 w-full px-4 py-3 bg-surface-800 hover:bg-surface-700 text-surface-200 font-medium rounded-xl transition-colors"
              >
                Try Again
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function StatCard({ label, value, color }) {
  return (
    <div className="p-3 bg-surface-800/50 rounded-xl border border-surface-700/50 text-center">
      <div className={clsx("text-xl font-bold", color)}>{value}</div>
      <div className="text-xs text-surface-500 mt-0.5">{label}</div>
    </div>
  );
}
