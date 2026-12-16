import React, { useEffect, useRef, useState } from "react";
import {
  Bot,
  Check,
  ChevronDown,
  Copy,
  GripHorizontal,
  Loader2,
  MessageSquare,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { AnalysisReport, ChatMessage, Language } from "../types/report";
import { t } from "../i18n/translations";
import { sendResearchChat } from "../lib/api";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { FloatingWindow } from "./FloatingWindow";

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
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isSending, setIsSending] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, open]);

  const ask = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || isSending) return;

    const userMsg: ChatMessage = { role: "user", content: trimmed };
    const nextHistory = [...messages, userMsg];
    setMessages(nextHistory);
    setInput("");
    setIsSending(true);

    try {
      const res = await sendResearchChat({
        message: trimmed,
        history: messages,
        language: lang,
        activeReport,
        portfolioSummary,
        bypassPasscode: passcode,
      });
      setMessages([
        ...nextHistory,
        {
          role: "assistant",
          content: res.reply,
          model_used: res.model_used,
          latency_ms: res.latency_ms,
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
                    <MarkdownRenderer content={msg.content} />
                  ) : (
                    msg.content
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

          {/* Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void ask(input);
            }}
            className="flex items-center gap-2 border-t border-slate-800 bg-slate-900/80 p-3"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={t(lang, "copilotPlaceholder")}
              className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={isSending || !input.trim()}
              className="flex h-8 w-8 items-center justify-center rounded-xl bg-cyan-500 text-slate-950 transition hover:bg-cyan-400 disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          </form>
        </FloatingWindow>
      )}
    </>
  );
};
