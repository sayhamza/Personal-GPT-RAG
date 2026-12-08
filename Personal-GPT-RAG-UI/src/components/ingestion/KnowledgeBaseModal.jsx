import React, { useState, useEffect, useMemo, useCallback } from "react";
import {
  FiX,
  FiDatabase,
  FiBook,
  FiGlobe,
  FiLayers,
  FiSearch,
  FiRefreshCw,
  FiChevronDown,
  FiChevronUp,
  FiChevronLeft,
  FiChevronRight,
  FiFileText,
  FiDownload,
  FiTrash2,
  FiEye,
  FiRotateCw,
  FiAlertTriangle,
} from "react-icons/fi";
import clsx from "clsx";
import {
  getKnowledgeBaseStats,
  getDocumentPreview,
  deleteDocument,
  exportKnowledgeBase,
} from "../../services/api";

const LANGUAGE_LABELS = {
  en: "English",
  ur: "Urdu",
  ar: "Arabic",
  ar_ur: "Arabic-Urdu",
  fa: "Farsi",
  fa_ur: "Farsi-Urdu",
  roman_ur: "Roman Urdu",
  hi: "Hindi",
  ta: "Tamil",
  gu: "Gujarati",
  unknown: "Unknown",
};

const LANGUAGE_COLORS = {
  en: "bg-blue-500/20 text-blue-400 border-blue-500/30",
  ur: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  ar: "bg-amber-500/20 text-amber-400 border-amber-500/30",
  ar_ur: "bg-orange-500/20 text-orange-400 border-orange-500/30",
  fa: "bg-purple-500/20 text-purple-400 border-purple-500/30",
  fa_ur: "bg-violet-500/20 text-violet-400 border-violet-500/30",
  roman_ur: "bg-teal-500/20 text-teal-400 border-teal-500/30",
  hi: "bg-rose-500/20 text-rose-400 border-rose-500/30",
  ta: "bg-cyan-500/20 text-cyan-400 border-cyan-500/30",
  gu: "bg-lime-500/20 text-lime-400 border-lime-500/30",
  unknown: "bg-surface-700/50 text-surface-400 border-surface-600/50",
};

export default function KnowledgeBaseModal({ open, onClose }) {
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState(null);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [langFilter, setLangFilter] = useState("all");
  const [sortBy, setSortBy] = useState("chunks");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(1);
  const [pageSize] = useState(50);

  // Preview state
  const [previewDoc, setPreviewDoc] = useState(null);
  const [previewChunks, setPreviewChunks] = useState([]);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewOffset, setPreviewOffset] = useState(null);
  const [previewHasMore, setPreviewHasMore] = useState(false);

  // Delete state
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [deleteResult, setDeleteResult] = useState(null);

  // Export state
  const [exporting, setExporting] = useState(false);

  // Debounce search input
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search), 400);
    return () => clearTimeout(timer);
  }, [search]);

  // Reset page on filter changes
  useEffect(() => {
    setPage(1);
  }, [debouncedSearch, langFilter]);

  const loadStats = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getKnowledgeBaseStats({
        page,
        pageSize,
        language: langFilter !== "all" ? langFilter : undefined,
        search: debouncedSearch || undefined,
      });
      setStats(data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message || "Failed to load stats");
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, langFilter, debouncedSearch]);

  // Load on open and when params change
  useEffect(() => {
    if (open) loadStats();
  }, [open, page, langFilter, debouncedSearch, loadStats]);

  const sortedDocs = useMemo(() => {
    if (!stats?.documents) return [];
    const docs = [...stats.documents];
    docs.sort((a, b) => {
      let cmp = 0;
      if (sortBy === "chunks") cmp = a.chunks - b.chunks;
      else if (sortBy === "name") cmp = (a.book_title || "").localeCompare(b.book_title || "");
      else if (sortBy === "language") cmp = a.language.localeCompare(b.language);
      return sortDir === "desc" ? -cmp : cmp;
    });
    return docs;
  }, [stats, sortBy, sortDir]);

  const toggleSort = (field) => {
    if (sortBy === field) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(field);
      setSortDir("desc");
    }
  };

  // Ã¢â€â‚¬Ã¢â€â‚¬ Preview handlers Ã¢â€â‚¬Ã¢â€â‚¬
  const openPreview = async (doc) => {
    setPreviewDoc(doc);
    setPreviewChunks([]);
    setPreviewOffset(null);
    setPreviewHasMore(false);
    setPreviewLoading(true);
    try {
      const data = await getDocumentPreview(doc.filename, { limit: 10 });
      setPreviewChunks(data.chunks || []);
      setPreviewOffset(data.next_offset);
      setPreviewHasMore(data.has_more);
    } catch (err) {
      setPreviewChunks([{ text: `Error loading preview: ${err.message}`, chunk_index: 0 }]);
    } finally {
      setPreviewLoading(false);
    }
  };

  const loadMoreChunks = async () => {
    if (!previewDoc || !previewOffset) return;
    setPreviewLoading(true);
    try {
      const data = await getDocumentPreview(previewDoc.filename, {
        limit: 10,
        offset: previewOffset,
      });
      setPreviewChunks((prev) => [...prev, ...(data.chunks || [])]);
      setPreviewOffset(data.next_offset);
      setPreviewHasMore(data.has_more);
    } catch {
      setPreviewHasMore(false);
    } finally {
      setPreviewLoading(false);
    }
  };

  const closePreview = () => {
    setPreviewDoc(null);
    setPreviewChunks([]);
  };

  // Ã¢â€â‚¬Ã¢â€â‚¬ Delete handlers Ã¢â€â‚¬Ã¢â€â‚¬
  const openDeleteDialog = (doc) => {
    setDeleteTarget(doc);
    setDeleteConfirm("");
    setDeleteResult(null);
  };

  const confirmDelete = async (reingest = false) => {
    if (!deleteTarget) return;
    setDeleteLoading(true);
    setDeleteResult(null);
    try {
      const result = await deleteDocument(deleteTarget.filename, { reingest });
      setDeleteResult(result);
      // Refresh stats after short delay
      setTimeout(() => loadStats(), 1500);
    } catch (err) {
      setDeleteResult({ status: "error", error: err.response?.data?.detail || err.message });
    } finally {
      setDeleteLoading(false);
    }
  };

  const closeDeleteDialog = () => {
    setDeleteTarget(null);
    setDeleteConfirm("");
    setDeleteResult(null);
  };

  // Ã¢â€â‚¬Ã¢â€â‚¬ Export handler Ã¢â€â‚¬Ã¢â€â‚¬
  const handleExport = async () => {
    setExporting(true);
    try {
      await exportKnowledgeBase();
    } catch {
      // Browser will handle download errors
    } finally {
      setExporting(false);
    }
  };

  if (!open) return null;

  // Ã¢â€â‚¬Ã¢â€â‚¬ Preview View Ã¢â€â‚¬Ã¢â€â‚¬
  if (previewDoc) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-2 sm:p-4">
        <div className="bg-surface-900 border border-surface-700 rounded-2xl w-full max-w-3xl shadow-2xl animate-fade-in flex flex-col max-h-[95vh] sm:max-h-[90vh]">
          {/* Preview Header */}
          <div className="flex items-center justify-between px-4 sm:px-6 py-4 border-b border-surface-800 shrink-0">
            <div className="min-w-0 flex-1">
              <h2 className="text-base sm:text-lg font-semibold text-surface-100 truncate">
                {previewDoc.book_title || previewDoc.filename}
              </h2>
              <p className="text-xs text-surface-500 truncate">
                {previewDoc.filename} Ã‚Â· {previewDoc.chunks} chunks
              </p>
            </div>
            <button
              onClick={closePreview}
              className="p-2 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors ml-2"
            >
              <FiX size={18} />
            </button>
          </div>

          {/* Preview Content */}
          <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-4 space-y-3">
            {previewLoading && previewChunks.length === 0 && (
              <div className="flex items-center justify-center py-12">
                <FiRefreshCw className="animate-spin text-accent" size={24} />
              </div>
            )}

            {previewChunks.map((chunk, idx) => (
              <div
                key={idx}
                className="p-3 bg-surface-800/50 rounded-lg border border-surface-700/50"
              >
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs font-mono text-accent bg-accent/10 px-1.5 py-0.5 rounded">
                    #{chunk.chunk_index}
                  </span>
                  {chunk.page_number && (
                    <span className="text-xs text-surface-500">Page {chunk.page_number}</span>
                  )}
                  {chunk.chapter && (
                    <span className="text-xs text-surface-500">Ã‚Â· {chunk.chapter}</span>
                  )}
                </div>
                <p className="text-sm text-surface-300 whitespace-pre-wrap leading-relaxed">
                  {chunk.text}
                </p>
              </div>
            ))}

            {previewHasMore && (
              <button
                onClick={loadMoreChunks}
                disabled={previewLoading}
                className="w-full py-3 text-sm text-accent hover:text-accent-hover bg-accent/5 hover:bg-accent/10 rounded-lg border border-accent/20 transition-colors disabled:opacity-50"
              >
                {previewLoading ? "Loading..." : "Load More Chunks"}
              </button>
            )}

            {!previewHasMore && previewChunks.length > 0 && (
              <p className="text-center text-xs text-surface-500 py-2">
                All {previewChunks.length} chunks loaded
              </p>
            )}
          </div>
        </div>
      </div>
    );
  }

  // Ã¢â€â‚¬Ã¢â€â‚¬ Delete Confirmation Dialog Ã¢â€â‚¬Ã¢â€â‚¬
  if (deleteTarget) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-2 sm:p-4">
        <div className="bg-surface-900 border border-surface-700 rounded-2xl w-full max-w-md shadow-2xl animate-fade-in p-6 space-y-4">
          {!deleteResult ? (
            <>
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-lg bg-red-500/20 flex items-center justify-center">
                  <FiAlertTriangle className="text-red-400" size={20} />
                </div>
                <div>
                  <h3 className="text-lg font-semibold text-surface-100">Delete Document</h3>
                  <p className="text-xs text-surface-500">This action cannot be undone</p>
                </div>
              </div>

              <div className="p-3 bg-surface-800/50 rounded-lg border border-surface-700/50">
                <p className="text-sm font-medium text-surface-200 truncate">
                  {deleteTarget.book_title || deleteTarget.filename}
                </p>
                <p className="text-xs text-surface-500 mt-1">
                  {deleteTarget.chunks} chunks Ã‚Â·{" "}
                  {LANGUAGE_LABELS[deleteTarget.language] || deleteTarget.language}
                </p>
              </div>

              <div>
                <label className="text-xs text-surface-400 block mb-1">
                  Type <span className="font-mono text-surface-300">{deleteTarget.book_title || deleteTarget.filename}</span> to confirm:
                </label>
                <input
                  type="text"
                  value={deleteConfirm}
                  onChange={(e) => setDeleteConfirm(e.target.value)}
                  placeholder={deleteTarget.book_title || deleteTarget.filename}
                  className="w-full px-3 py-2 text-sm bg-surface-800 border border-surface-700 rounded-lg text-surface-200 placeholder-surface-600 focus:outline-none focus:border-red-500/50"
                />
              </div>

              <div className="flex flex-col sm:flex-row gap-2">
                <button
                  onClick={() => confirmDelete(false)}
                  disabled={
                    (deleteConfirm !== deleteTarget.filename &&
                      deleteConfirm !== (deleteTarget.book_title || deleteTarget.filename)) ||
                    deleteLoading
                  }
                  className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 bg-red-600 hover:bg-red-700 disabled:bg-surface-700 disabled:text-surface-500 text-white font-medium rounded-lg transition-colors text-sm"
                >
                  <FiTrash2 size={14} />
                  {deleteLoading ? "Deleting..." : "Delete Only"}
                </button>
                <button
                  onClick={() => confirmDelete(true)}
                  disabled={
                    (deleteConfirm !== deleteTarget.filename &&
                      deleteConfirm !== (deleteTarget.book_title || deleteTarget.filename)) ||
                    deleteLoading
                  }
                  className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 bg-amber-600 hover:bg-amber-700 disabled:bg-surface-700 disabled:text-surface-500 text-white font-medium rounded-lg transition-colors text-sm"
                >
                  <FiRotateCw size={14} />
                  {deleteLoading ? "Processing..." : "Delete & Re-ingest"}
                </button>
              </div>

              <button
                onClick={closeDeleteDialog}
                className="w-full py-2 text-sm text-surface-400 hover:text-surface-200 transition-colors"
              >
                Cancel
              </button>
            </>
          ) : (
            <>
              <div className="text-center space-y-3 py-4">
                {deleteResult.status === "error" ? (
                  <>
                    <FiAlertTriangle className="mx-auto text-red-400" size={32} />
                    <p className="text-sm text-red-400">{deleteResult.error}</p>
                  </>
                ) : deleteResult.status === "reingest_started" ? (
                  <>
                    <FiRotateCw className="mx-auto text-amber-400" size={32} />
                    <p className="text-sm text-surface-200">
                      Re-ingestion started. Task ID:{" "}
                      <code className="text-xs bg-surface-800 px-1 rounded">
                        {deleteResult.task_id}
                      </code>
                    </p>
                    <p className="text-xs text-surface-500">
                      Monitor progress in the Drive Sync panel.
                    </p>
                  </>
                ) : (
                  <>
                    <FiTrash2 className="mx-auto text-emerald-400" size={32} />
                    <p className="text-sm text-surface-200">
                      Deleted{" "}
                      <span className="font-semibold">{deleteResult.deleted_chunks}</span> chunks
                    </p>
                  </>
                )}
              </div>
              <button
                onClick={closeDeleteDialog}
                className="w-full py-2.5 bg-surface-800 hover:bg-surface-700 text-surface-200 rounded-lg transition-colors text-sm"
              >
                Close
              </button>
            </>
          )}
        </div>
      </div>
    );
  }

  // Ã¢â€â‚¬Ã¢â€â‚¬ Main KB View Ã¢â€â‚¬Ã¢â€â‚¬
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-2 sm:p-4">
      <div className="bg-surface-900 border border-surface-700 rounded-2xl w-full max-w-4xl shadow-2xl animate-fade-in flex flex-col max-h-[95vh] sm:max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-4 sm:px-6 py-4 border-b border-surface-800 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/20 flex items-center justify-center">
              <FiDatabase className="text-emerald-400" size={18} />
            </div>
            <div>
              <h2 className="text-base sm:text-lg font-semibold text-surface-100">
                Knowledge Base
              </h2>
              {stats && (
                <p className="text-xs text-surface-500 hidden sm:block">
                  {stats.total_documents} documents Ã‚Â· {stats.total_chunks.toLocaleString()} chunks
                  {stats.total_pages > 1 && ` Ã‚Â· Page ${stats.page}/${stats.total_pages}`}
                </p>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              onClick={handleExport}
              disabled={exporting || loading}
              className="p-2 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
              title="Export as CSV"
            >
              <FiDownload size={16} className={exporting ? "animate-bounce" : ""} />
            </button>
            <button
              onClick={loadStats}
              disabled={loading}
              className="p-2 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
              title="Refresh"
            >
              <FiRefreshCw size={16} className={loading ? "animate-spin" : ""} />
            </button>
            <button
              onClick={onClose}
              className="p-2 text-surface-400 hover:text-surface-200 hover:bg-surface-800 rounded-lg transition-colors"
            >
              <FiX size={18} />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-hidden flex flex-col">
          {loading && !stats && (
            <div className="flex-1 flex items-center justify-center py-12">
              <div className="flex flex-col items-center gap-3">
                <FiRefreshCw className="animate-spin text-accent" size={28} />
                <p className="text-sm text-surface-400">Loading knowledge base...</p>
              </div>
            </div>
          )}

          {error && !stats && (
            <div className="flex-1 flex items-center justify-center py-12">
              <div className="text-center space-y-3">
                <p className="text-sm text-red-400">{error}</p>
                <button
                  onClick={loadStats}
                  className="px-4 py-2 bg-surface-800 hover:bg-surface-700 rounded-lg text-sm text-surface-200 transition-colors"
                >
                  Retry
                </button>
              </div>
            </div>
          )}

          {stats && (
            <>
              {/* Summary Cards */}
              <div className="px-4 sm:px-6 pt-4 pb-3 space-y-4 shrink-0">
                {stats.ingestion_records_missing_from_index > 0 && (
                  <div className="p-3 bg-amber-500/10 border border-amber-500/30 rounded-xl text-xs text-amber-300">
                    <span className="font-semibold">Note:</span> {stats.ingestion_records_missing_from_index} completed ingestion record(s) are not currently indexed in the knowledge base totals.
                  </div>
                )}

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 sm:gap-3">
                  <SummaryCard
                    icon={FiBook}
                    label="Documents"
                    value={stats.total_documents}
                    color="text-accent"
                  />
                  <SummaryCard
                    icon={FiLayers}
                    label="Chunks"
                    value={stats.total_chunks.toLocaleString()}
                    color="text-emerald-400"
                  />
                  <SummaryCard
                    icon={FiGlobe}
                    label="Languages"
                    value={stats.languages.length}
                    color="text-amber-400"
                  />
                  <SummaryCard
                    icon={FiFileText}
                    label="Avg Chunks/Doc"
                    value={
                      stats.total_documents > 0
                        ? Math.round(stats.total_chunks / stats.total_documents)
                        : 0
                    }
                    color="text-purple-400"
                  />
                </div>

                {/* Language breakdown */}
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold text-surface-500 uppercase tracking-wider">
                    By Language
                  </h3>
                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => setLangFilter("all")}
                      className={clsx(
                        "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-all",
                        langFilter === "all"
                          ? "ring-2 ring-accent/50 bg-surface-700/50 text-surface-200 border-surface-600"
                          : "bg-surface-800/50 text-surface-400 border-surface-700 hover:scale-105"
                      )}
                    >
                      All
                    </button>
                    {stats.languages.map((lang) => (
                      <button
                        key={lang.language}
                        onClick={() =>
                          setLangFilter(langFilter === lang.language ? "all" : lang.language)
                        }
                        className={clsx(
                          "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-all",
                          langFilter === lang.language
                            ? "ring-2 ring-accent/50 scale-105"
                            : "hover:scale-105",
                          LANGUAGE_COLORS[lang.language] || LANGUAGE_COLORS.unknown
                        )}
                      >
                        <span>{LANGUAGE_LABELS[lang.language] || lang.language}</span>
                        <span className="opacity-70">
                          {lang.documents} Ã‚Â· {lang.chunks}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Search */}
                <div className="relative">
                  <FiSearch
                    className="absolute left-3 top-1/2 -translate-y-1/2 text-surface-500"
                    size={14}
                  />
                  <input
                    type="text"
                    placeholder="Search documents..."
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    className="w-full pl-9 pr-3 py-2 text-sm bg-surface-800 border border-surface-700 rounded-lg text-surface-200 placeholder-surface-500 focus:outline-none focus:border-accent transition-colors"
                  />
                </div>
              </div>

              {/* Document List */}
              <div className="flex-1 overflow-y-auto px-4 sm:px-6 pb-4">
                {/* Column Headers */}
                <div className="hidden sm:grid grid-cols-12 gap-2 px-3 py-2 text-xs font-semibold text-surface-500 uppercase tracking-wider sticky top-0 bg-surface-900/95 backdrop-blur-sm border-b border-surface-800 z-10">
                  <button
                    className="col-span-4 flex items-center gap-1 hover:text-surface-300 transition-colors text-left"
                    onClick={() => toggleSort("name")}
                  >
                    Document
                    {sortBy === "name" &&
                      (sortDir === "asc" ? (
                        <FiChevronUp size={12} />
                      ) : (
                        <FiChevronDown size={12} />
                      ))}
                  </button>
                  <button
                    className="col-span-2 flex items-center gap-1 hover:text-surface-300 transition-colors text-left"
                    onClick={() => toggleSort("language")}
                  >
                    Language
                    {sortBy === "language" &&
                      (sortDir === "asc" ? (
                        <FiChevronUp size={12} />
                      ) : (
                        <FiChevronDown size={12} />
                      ))}
                  </button>
                  <button
                    className="col-span-2 flex items-center gap-1 hover:text-surface-300 transition-colors text-left"
                    onClick={() => toggleSort("chunks")}
                  >
                    Chunks
                    {sortBy === "chunks" &&
                      (sortDir === "asc" ? (
                        <FiChevronUp size={12} />
                      ) : (
                        <FiChevronDown size={12} />
                      ))}
                  </button>
                  <div className="col-span-2 text-left">Author</div>
                  <div className="col-span-2 text-right">Actions</div>
                </div>

                {/* Documents */}
                <div className="space-y-1 mt-1">
                  {sortedDocs.length === 0 && !loading && (
                    <div className="text-center py-8 text-sm text-surface-500">
                      {search || langFilter !== "all"
                        ? "No documents match your filters"
                        : "No documents ingested yet"}
                    </div>
                  )}
                  {sortedDocs.map((doc, idx) => (
                    <DocumentRow
                      key={doc.filename + idx}
                      doc={doc}
                      onPreview={() => openPreview(doc)}
                      onDelete={() => openDeleteDialog(doc)}
                    />
                  ))}
                </div>

                {/* Loading overlay for page changes */}
                {loading && stats && (
                  <div className="text-center py-4">
                    <FiRefreshCw className="animate-spin text-accent mx-auto" size={18} />
                  </div>
                )}

                {/* Pagination */}
                {stats.total_pages > 1 && (
                  <div className="flex items-center justify-between pt-4 border-t border-surface-800 mt-4">
                    <button
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      disabled={page <= 1 || loading}
                      className="flex items-center gap-1 px-3 py-1.5 text-sm text-surface-300 hover:text-surface-100 bg-surface-800 hover:bg-surface-700 rounded-lg disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                    >
                      <FiChevronLeft size={14} /> Prev
                    </button>
                    <span className="text-xs text-surface-500">
                      Page {stats.page} of {stats.total_pages} Ã‚Â· {stats.total_documents} docs
                    </span>
                    <button
                      onClick={() => setPage((p) => Math.min(stats.total_pages, p + 1))}
                      disabled={page >= stats.total_pages || loading}
                      className="flex items-center gap-1 px-3 py-1.5 text-sm text-surface-300 hover:text-surface-100 bg-surface-800 hover:bg-surface-700 rounded-lg disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                    >
                      Next <FiChevronRight size={14} />
                    </button>
                  </div>
                )}

                {/* Result count (single page) */}
                {stats.total_pages <= 1 && sortedDocs.length > 0 && (
                  <div className="text-center py-3 text-xs text-surface-500">
                    Showing {sortedDocs.length} of {stats.total_documents} documents
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function SummaryCard({ icon: Icon, label, value, color }) {
  return (
    <div className="p-3 bg-surface-800/50 rounded-xl border border-surface-700/50">
      <div className="flex items-center gap-2 mb-1">
        <Icon size={14} className={color} />
        <span className="text-xs text-surface-500">{label}</span>
      </div>
      <div className={clsx("text-lg sm:text-xl font-bold", color)}>{value}</div>
    </div>
  );
}

function DocumentRow({ doc, onPreview, onDelete }) {
  const langColor = LANGUAGE_COLORS[doc.language] || LANGUAGE_COLORS.unknown;
  const langLabel = LANGUAGE_LABELS[doc.language] || doc.language;
  const title = doc.book_title || doc.filename.replace(/\.[^.]+$/, "");

  return (
    <div className="group grid grid-cols-1 sm:grid-cols-12 gap-1 sm:gap-2 px-3 py-2.5 rounded-lg hover:bg-surface-800/50 transition-colors border border-transparent hover:border-surface-700/50">
      {/* Title + filename */}
      <div className="sm:col-span-4 min-w-0">
        <p className="text-sm text-surface-200 truncate font-medium" title={title}>
          {title}
        </p>
        <p className="text-xs text-surface-500 truncate" title={doc.filename}>
          {doc.filename}
        </p>
      </div>

      {/* Language badge */}
      <div className="sm:col-span-2 flex items-center">
        <span
          className={clsx(
            "inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border",
            langColor
          )}
        >
          {langLabel}
        </span>
      </div>

      {/* Chunks */}
      <div className="sm:col-span-2 flex items-center">
        <span className="text-sm text-surface-300 font-mono">{doc.chunks}</span>
        <span className="text-xs text-surface-500 ml-1 sm:hidden">chunks</span>
      </div>

      {/* Author */}
      <div className="sm:col-span-2 flex items-center">
        <span className="text-xs text-surface-500 truncate">{doc.author || "Ã¢â‚¬â€"}</span>
      </div>

      {/* Actions */}
      <div className="sm:col-span-2 flex items-center justify-end gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
        <button
          onClick={onPreview}
          className="p-1.5 text-surface-400 hover:text-accent hover:bg-accent/10 rounded transition-colors"
          title="Preview chunks"
        >
          <FiEye size={14} />
        </button>
        <button
          onClick={onDelete}
          className="p-1.5 text-surface-400 hover:text-red-400 hover:bg-red-500/10 rounded transition-colors"
          title="Delete document"
        >
          <FiTrash2 size={14} />
        </button>
      </div>
    </div>
  );
}
