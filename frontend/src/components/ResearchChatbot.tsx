import React, { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Bot,
  Check,
  ChevronDown,
  Copy,
  FileSpreadsheet,
  GripHorizontal,
  Loader2,
  MessageSquare,
  Paperclip,
  Send,
  Sparkles,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { AnalysisReport, ChatMessage, Language } from "../types/report";
import { t } from "../i18n/translations";
import {
  deleteRagDocument,
  fetchRagDocuments,
  parseChatFile,
  RagCitation,
  RagDocument,
  sendResearchChat,
  uploadRagDocument,
} from "../lib/api";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { FloatingWindow } from "./FloatingWindow";

interface LocalChatMessage extends ChatMessage {
  images?: string[];
  files?: string[];
  rag_citations?: RagCitation[];
}

interface PendingFile {
  filename: string;
  text: string;
}

async function compressImageToDataUrl(file: File | Blob, maxDim = 1280): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Failed to read image"));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => resolve(String(reader.result));
      img.onload = () => {
        let { width, height } = img;
        if (width > maxDim || height > maxDim) {
          const ratio = Math.min(maxDim / width, maxDim / height);
          width = Math.round(width * ratio);
          height = Math.round(height * ratio);
        }
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          resolve(String(reader.result));
          return;
        }
        ctx.drawImage(img, 0, 0, width, height);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  });
}

interface Props {
  lang: Language;
  activeReport: AnalysisReport | null;
  portfolioSummary: Record<string, unknown>;
  passcode?: string;
}

export const ResearchChatbot: React.FC<Props> = ({
  lang,
  activeReport,
  portfolioSummary,
  passcode,
}) => {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<LocalChatMessage[]>([]);
  const [pendingImages, setPendingImages] = useState<string[]>([]);
  const [pendingFiles, setPendingFiles] = useState<PendingFile[]>([]);
  const [isUploadingFile, setIsUploadingFile] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [showRagPanel, setShowRagPanel] = useState(false);
  const [ragDocs, setRagDocs] = useState<RagDocument[]>([]);
  const [isIndexingRag, setIsIndexingRag] = useState(false);
  const [ragError, setRagError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const ragInputRef = useRef<HTMLInputElement | null>(null);

  const activeTicker = activeReport?.ticker || "";

  useEffect(() => {
    if (!open) return;
    fetchRagDocuments(activeTicker || undefined)
      .then((docs) => setRagDocs(docs))
      .catch(() => {
        // non-blocking
      });
  }, [open, activeTicker]);

  const handleUploadRagFiling = async (file: File) => {
    const targetTicker = activeTicker || "GENERAL";
    setRagError(null);
    setIsIndexingRag(true);
    try {
      const created = await uploadRagDocument(file, targetTicker, "annual_report");
      setRagDocs((prev) => [created, ...prev]);
    } catch (err) {
      setRagError(err instanceof Error ? err.message : "Failed to index filing");
    } finally {
      setIsIndexingRag(false);
    }
  };

  const handleDeleteRagFiling = async (docId: string) => {
    try {
      await deleteRagDocument(docId);
      setRagDocs((prev) => prev.filter((d) => d.id !== docId));
    } catch (err) {
      setRagError(err instanceof Error ? err.message : "Failed to delete filing");
    }
  };

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, open]);

  const handleFilesSelected = async (fileList: FileList | File[]) => {
    const arr = Array.from(fileList);
    if (!arr.length) return;
    setUploadError(null);
    for (const file of arr) {
      if (file.type.startsWith("image/")) {
        if (pendingImages.length >= 4) break;
        try {
          const dataUrl = await compressImageToDataUrl(file);
          setPendingImages((prev) => (prev.length < 4 ? [...prev, dataUrl] : prev));
        } catch {
          setUploadError(lang === "zh" ? "图片读取失败" : "Failed to read image");
        }
      } else {
        setIsUploadingFile(true);
        try {
          const parsed = await parseChatFile(file);
          setPendingFiles((prev) =>
            prev.length < 4 ? [...prev, { filename: parsed.filename, text: parsed.text }] : prev
          );
        } catch (err) {
          setUploadError(err instanceof Error ? err.message : "File upload failed");
        } finally {
          setIsUploadingFile(false);
        }
      }
    }
  };

  const handlePaste = async (e: React.ClipboardEvent<HTMLInputElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const imgFiles: File[] = [];
    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      if (it.kind === "file" && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) imgFiles.push(f);
      }
    }
    if (imgFiles.length > 0) {
      e.preventDefault();
      await handleFilesSelected(imgFiles);
    }
  };

  const ask = async (text: string) => {
    const trimmed = text.trim();
    const imgs = [...pendingImages];
    const files = [...pendingFiles];
    if ((!trimmed && imgs.length === 0 && files.length === 0) || isSending) return;

    const displayLabel =
      trimmed ||
      (imgs.length > 0
        ? lang === "zh"
          ? "请帮我分析这张截图并直接给出结论"
          : "Analyze this screenshot and give a direct verdict"
        : lang === "zh"
        ? "请帮我分析上传的文件并给出结论"
        : "Analyze the uploaded file and give a direct verdict");

    const userMsg: LocalChatMessage = {
      role: "user",
      content: displayLabel,
      images: imgs.length > 0 ? imgs : undefined,
      files: files.length > 0 ? files.map((f) => f.filename) : undefined,
    };
    const nextHistory = [...messages, userMsg];
    setMessages(nextHistory);
    setInput("");
    setPendingImages([]);
    setPendingFiles([]);
    setUploadError(null);
    setIsSending(true);

    try {
      const res = await sendResearchChat({
        message: trimmed,
        history: messages,
        language: lang,
        activeReport,
        portfolioSummary,
        images: imgs,
        fileContexts: files,
        bypassPasscode: passcode,
      });
      setMessages([
        ...nextHistory,
        {
          role: "assistant",
          content: res.reply,
          model_used: res.model_used,
          latency_ms: res.latency_ms,
          rag_citations: res.rag_citations,
        },
      ]);
    } catch (err: unknown) {
      setMessages([
        ...nextHistory,
        {
          role: "assistant",
          content: `Error: ${(err as Error).message || "AI Copilot temporarily unavailable."}`,
        },
      ]);
    } finally {
      setIsSending(false);
    }
  };

  const handleCopy = async (content: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx((curr) => (curr === idx ? null : curr)), 1600);
    } catch {
      // Ignore clipboard permission errors
    }
  };

  const quickPrompts = [
    t(lang, "copilotAsk1"),
    t(lang, "copilotAsk2"),
    t(lang, "copilotAsk3"),
  ];

  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const initW = Math.min(440, Math.max(340, vw - 40));
  const initH = Math.min(540, Math.max(340, vh - 120));

  return (
    <>
      {/* Persistent Floating Launcher Button (never covered; click again to minimize) */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`fixed bottom-5 right-5 z-50 inline-flex items-center gap-2 rounded-full px-4 py-3 text-xs font-extrabold shadow-[0_0_25px_rgba(6,182,212,0.45)] transition hover:scale-105 ${
          open
            ? "bg-slate-800 text-cyan-300 ring-2 ring-cyan-400/70"
            : "bg-gradient-to-r from-cyan-500 to-emerald-500 text-slate-950"
        }`}
      >
        {open ? <ChevronDown className="h-4 w-4" /> : <MessageSquare className="h-4 w-4" />}
        <span>{open ? (lang === "zh" ? "收起 AI 助手" : "Minimize Copilot") : t(lang, "copilotTitle")}</span>
      </button>

      {/* Draggable & Resizable Floating Chat Terminal positioned above the launcher button */}
      {open && (
        <FloatingWindow
          initialRect={{
            x: Math.max(20, vw - initW - 20),
            y: Math.max(20, vh - initH - 76),
            width: initW,
            height: initH,
          }}
          minWidth={320}
          minHeight={300}
          zIndex={46}
          className="border border-cyan-500/35 bg-slate-950/95 shadow-[0_0_40px_rgba(0,0,0,0.45)] backdrop-blur-xl"
          renderHeader={(dragProps) => (
            <div
              {...dragProps}
              className="flex cursor-move select-none items-center justify-between border-b border-slate-800 bg-slate-900/95 px-4 py-3"
            >
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400 ring-1 ring-cyan-500/30">
                  <Bot className="h-4 w-4" />
                </div>
                <div>
                  <div className="flex items-center gap-1.5 text-xs font-bold text-white">
                    {t(lang, "copilotTitle")}
                    {activeReport && (
                      <span className="rounded bg-cyan-500/20 px-1.5 py-0.5 font-mono text-[10px] text-cyan-500">
                        {activeReport.ticker}
                      </span>
                    )}
                  </div>
                  <div className="text-[10px] text-slate-400">
                    {lang === "zh" ? "拖动标题栏移动 · 边缘拉动调大小" : "Drag header to move · Drag edges to resize"}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setShowRagPanel((v) => !v)}
                  title={lang === "zh" ? "财报/研报 Hybrid RAG 知识库" : "Filings Hybrid RAG Knowledge Base"}
                  className={`inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[10px] font-semibold transition ${
                    showRagPanel
                      ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                      : "text-slate-400 hover:bg-slate-800 hover:text-cyan-300"
                  }`}
                >
                  <BookOpen className="h-3.5 w-3.5" />
                  <span>{lang === "zh" ? "财报库" : "Filings"}</span>
                  {ragDocs.length > 0 && (
                    <span className="rounded-full bg-cyan-500/25 px-1.5 text-[9px] text-cyan-300">
                      {ragDocs.length}
                    </span>
                  )}
                </button>
                <GripHorizontal className="mr-0.5 h-3.5 w-3.5 text-slate-500" />
                {messages.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setMessages([])}
                    title={lang === "zh" ? "清空对话" : "Clear chat"}
                    className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  title={lang === "zh" ? "收起窗口" : "Minimize"}
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
          )}
        >

          {/* Collapsible Hybrid RAG Filings Knowledge Base */}
          {showRagPanel && (
            <div className="border-b border-slate-800 bg-slate-900/90 px-3.5 py-2.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div className="text-[11px] font-semibold text-cyan-300">
                  {lang === "zh"
                    ? `财报 / 研报 Hybrid RAG (${activeTicker || "全部标的"})`
                    : `Filings Hybrid RAG (${activeTicker || "All Tickers"})`}
                </div>
                <input
                  ref={ragInputRef}
                  type="file"
                  accept=".pdf,.md,.txt,.csv"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleUploadRagFiling(f);
                    e.target.value = "";
                  }}
                />
                <button
                  type="button"
                  disabled={isIndexingRag}
                  onClick={() => ragInputRef.current?.click()}
                  className="inline-flex items-center gap-1 rounded-lg bg-cyan-500/20 px-2.5 py-1 text-[10px] font-semibold text-cyan-300 ring-1 ring-cyan-500/35 hover:bg-cyan-500/30 disabled:opacity-50"
                >
                  {isIndexingRag ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Upload className="h-3 w-3" />
                  )}
                  {lang === "zh" ? "入库 PDF/MD" : "Index PDF/MD"}
                </button>
              </div>
              {ragError && <div className="mt-1.5 text-[10px] text-rose-400">{ragError}</div>}
              {ragDocs.length === 0 ? (
                <div className="mt-1.5 text-[10px] text-slate-400">
                  {lang === "zh"
                    ? "上传 10-K / 港股年报 / 研报后，Copilot 与深度报告将通过 BM25+向量混合检索自动引用页码。"
                    : "Upload 10-K / annual reports to enable BM25 + vector hybrid retrieval with page citations."}
                </div>
              ) : (
                <div className="mt-2 max-h-28 space-y-1 overflow-y-auto">
                  {ragDocs.map((doc) => (
                    <div
                      key={doc.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[11px] font-medium text-slate-200">
                          {doc.filename}
                        </div>
                        <div className="font-mono text-[9px] text-slate-400">
                          {doc.ticker} · {doc.page_count}p · {doc.chunk_count} chunks
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleDeleteRagFiling(doc.id)}
                        className="rounded p-1 text-slate-500 hover:bg-slate-800 hover:text-rose-400"
                        title={lang === "zh" ? "删除文档" : "Delete document"}
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Messages */}
          <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto p-4">
            {messages.length === 0 && (
              <div className="space-y-2.5 pt-2">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-cyan-400">
                  <Sparkles className="h-3.5 w-3.5" />
                  {lang === "zh" ? "快捷提问（已自动读取当前标的与持仓）：" : "Quick Prompts (context-aware):"}
                </div>
                {quickPrompts.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => void ask(q)}
                    className="block w-full rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2 text-left text-xs text-slate-300 transition hover:border-cyan-500/40 hover:text-cyan-200"
                  >
                    {q}
                  </button>
                ))}
              </div>
            )}

            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                    msg.role === "user"
                      ? "max-w-[85%] whitespace-pre-wrap bg-cyan-500 text-slate-950 font-medium"
                      : "max-w-[94%] border border-slate-800 bg-slate-900/95 text-slate-200"
                  }`}
                >
                  {msg.role === "assistant" ? (
                    <>
                      <MarkdownRenderer content={msg.content} />
                      {msg.rag_citations && msg.rag_citations.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1 border-t border-slate-800/80 pt-2">
                          {msg.rag_citations.map((c, ci) => (
                            <span
                              key={ci}
                              title={c.snippet}
                              className="inline-flex items-center gap-1 rounded-md bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[9px] text-cyan-300 ring-1 ring-cyan-500/30"
                            >
                              <BookOpen className="h-2.5 w-2.5" />
                              {c.citation}
                            </span>
                          ))}
                        </div>
                      )}
                    </>
                  ) : (
                    <div className="space-y-1.5">
                      {msg.images && msg.images.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {msg.images.map((src, i) => (
                            <img
                              key={i}
                              src={src}
                              alt="uploaded"
                              className="max-h-28 max-w-[180px] rounded-lg border border-white/30 object-cover"
                            />
                          ))}
                        </div>
                      )}
                      {msg.files && msg.files.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {msg.files.map((fn, i) => (
                            <span
                              key={i}
                              className="inline-flex items-center gap-1 rounded-md bg-slate-950/20 px-2 py-0.5 text-[10px] font-semibold"
                            >
                              <FileSpreadsheet className="h-3 w-3" />
                              {fn}
                            </span>
                          ))}
                        </div>
                      )}
                      <div>{msg.content}</div>
                    </div>
                  )}
                </div>
                {msg.role === "assistant" && (
                  <div className="mt-1 flex items-center gap-2 px-1">
                    {msg.model_used && (
                      <span className="font-mono text-[9px] text-slate-500">
                        {msg.model_used} · {msg.latency_ms}ms
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleCopy(msg.content, idx)}
                      className="inline-flex items-center gap-1 rounded px-1 py-0.5 text-[10px] text-slate-500 transition hover:bg-slate-800 hover:text-slate-200"
                      title={lang === "zh" ? "复制回答" : "Copy reply"}
                    >
                      {copiedIdx === idx ? (
                        <>
                          <Check className="h-3 w-3 text-emerald-400" />
                          <span className="text-emerald-400">{lang === "zh" ? "已复制" : "Copied"}</span>
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" />
                          <span>{lang === "zh" ? "复制" : "Copy"}</span>
                        </>
                      )}
                    </button>
                  </div>
                )}
              </div>
            ))}

            {isSending && (
              <div className="flex items-center gap-2 text-xs text-cyan-400">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>{lang === "zh" ? "AI 正在结合数据思考..." : "Analyzing context..."}</span>
              </div>
            )}
          </div>

          {/* Attachment Previews (Images / PDF / Excel) */}
          {(pendingImages.length > 0 || pendingFiles.length > 0 || isUploadingFile || uploadError) && (
            <div className="border-t border-slate-800 bg-slate-900/70 px-3 py-2">
              {uploadError && <div className="mb-1 text-[11px] text-rose-500">{uploadError}</div>}
              <div className="flex flex-wrap items-center gap-2">
                {pendingImages.map((src, idx) => (
                  <div key={idx} className="relative">
                    <img
                      src={src}
                      alt="preview"
                      className="h-12 w-12 rounded-lg border border-cyan-500/40 object-cover"
                    />
                    <button
                      type="button"
                      onClick={() => setPendingImages((prev) => prev.filter((_, i) => i !== idx))}
                      className="absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-rose-500 text-[10px] text-white"
                    >
                      ×
                    </button>
                  </div>
                ))}
                {pendingFiles.map((f, idx) => (
                  <span
                    key={idx}
                    className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2 py-1 text-[11px] font-medium text-cyan-500"
                  >
                    <FileSpreadsheet className="h-3.5 w-3.5" />
                    <span className="max-w-[140px] truncate">{f.filename}</span>
                    <button
                      type="button"
                      onClick={() => setPendingFiles((prev) => prev.filter((_, i) => i !== idx))}
                      className="ml-0.5 text-rose-400 hover:text-rose-300"
                    >
                      ×
                    </button>
                  </span>
                ))}
                {isUploadingFile && (
                  <span className="inline-flex items-center gap-1 text-[11px] text-cyan-400">
                    <Loader2 className="h-3 w-3 animate-spin" />
                    {lang === "zh" ? "解析文件中..." : "Parsing file..."}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void ask(input);
            }}
            className="flex items-center gap-2 border-t border-slate-800 bg-slate-900/80 p-3"
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept="image/*,.pdf,.xlsx,.xls,.csv,.txt,.md,.json"
              className="hidden"
              onChange={(e) => {
                if (e.target.files) void handleFilesSelected(e.target.files);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              title={
                lang === "zh"
                  ? "上传图片 / PDF / Excel / CSV（也支持直接 Ctrl+V 粘贴截图）"
                  : "Upload image, PDF, Excel, CSV (or Ctrl+V paste screenshot)"
              }
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-slate-700 bg-slate-950 text-slate-400 transition hover:border-cyan-500/50 hover:text-cyan-400"
            >
              <Paperclip className="h-4 w-4" />
            </button>
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onPaste={(e) => void handlePaste(e)}
              placeholder={
                lang === "zh"
                  ? "提问 / Ctrl+V 粘贴截图 / 点左侧上传 PDF·Excel..."
                  : "Ask, Ctrl+V screenshot, or attach PDF/Excel..."
              }
              className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={
                isSending ||
                isUploadingFile ||
                (!input.trim() && pendingImages.length === 0 && pendingFiles.length === 0)
              }
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-cyan-500 text-slate-950 transition hover:bg-cyan-400 disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          </form>
        </FloatingWindow>
      )}
    </>
  );
};
