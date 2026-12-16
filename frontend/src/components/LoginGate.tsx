import React, { useState } from "react";
import { Loader2, Lock, ShieldCheck, User } from "lucide-react";
import { Language } from "../types/report";
import { loginSuperAccount } from "../lib/api";

interface LoginGateProps {
  lang: Language;
  onToggleLang: () => void;
  onSuccess: (username: string) => void;
}

export const LoginGate: React.FC<LoginGateProps> = ({
  lang,
  onToggleLang,
  onSuccess,
}) => {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await loginSuperAccount(username.trim(), password);
      onSuccess(res.username);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : lang === "zh"
          ? "登录失败，请检查账号密码"
          : "Sign in failed. Please check your credentials."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#060d1f] px-4 text-slate-100">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-950/90 p-8 shadow-2xl shadow-cyan-950/30 backdrop-blur">
        <div className="mb-6 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-500 to-blue-600 text-slate-950 shadow-lg shadow-cyan-500/20">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <div>
              <h1 className="text-lg font-black tracking-tight text-white">
                {lang === "zh" ? "投资天才 · InvestGenius" : "InvestGenius"}
              </h1>
              <p className="text-xs text-slate-400">
                {lang === "zh"
                  ? "私有投研终端 · 请验证超级账号"
                  : "Private Research Terminal · Super Account Login"}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onToggleLang}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-slate-300 hover:border-cyan-500/50 hover:text-cyan-300"
          >
            {lang === "zh" ? "EN" : "中文"}
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-300">
              {lang === "zh" ? "账号" : "Username"}
            </label>
            <div className="relative">
              <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                autoComplete="username"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={lang === "zh" ? "输入超级账号" : "Enter username"}
                className="w-full rounded-xl border border-slate-700 bg-slate-900 py-2.5 pl-10 pr-3 text-sm text-white placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-300">
              {lang === "zh" ? "密码" : "Password"}
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={lang === "zh" ? "输入访问密码" : "Enter password"}
                className="w-full rounded-xl border border-slate-700 bg-slate-900 py-2.5 pl-10 pr-3 text-sm text-white placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting || !username.trim() || !password}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 py-2.5 text-sm font-bold text-slate-950 shadow-lg shadow-cyan-500/20 transition hover:brightness-110 disabled:opacity-50"
          >
            {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
            {lang === "zh" ? "登录终端" : "Sign In"}
          </button>
        </form>

        <p className="mt-6 text-center text-[11px] text-slate-500">
          {lang === "zh"
            ? "超级账号自动解锁无限制 AI 研报与私人持仓同步"
            : "Super account unlocks unlimited AI research & private portfolio sync."}
        </p>
      </div>
    </div>
  );
};
