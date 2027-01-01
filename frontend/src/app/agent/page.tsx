"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { getApiUrl } from "@/lib/get-api-url";

const API = getApiUrl();

interface Message { role: "user" | "assistant"; content: string; }
interface Option { label: string; value: string; description: string; }
interface Question { id: string; question: string; options: Option[]; allow_free_text: boolean; }
interface ToolCall { id: number; tool_name: string; arguments: Record<string, unknown>; ok: boolean; error: string | null; elapsed_ms: number | null; }
interface Step { sequence: number; kind: string; state: string; elapsed_ms: number | null; }
interface AgentRun {
  run_id: number; session_id: number; status: string; answer: string | null; error: string | null;
  pending_questions: Question[]; steps: Step[]; tool_calls: ToolCall[]; evidence_count: number; messages: Message[];
}
interface SessionItem { id: number; title: string; updated_at: string; }

async function apiRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(API + path, { ...options, headers: { "Content-Type": "application/json", ...(options?.headers || {}) } });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "HTTP " + response.status);
  return data as T;
}

export default function AgentPage() {
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [latestRun, setLatestRun] = useState<AgentRun | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const locked = busy || deletingId !== null;

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, latestRun]);

  const applyRun = (run: AgentRun) => {
    setSessionId(run.session_id);
    setMessages(run.messages || []);
    setLatestRun(run);
    setError(run.status === "failed" ? (run.error || "Agent 运行失败") : "");
    const defaults: Record<string, string> = {};
    for (const question of run.pending_questions || []) {
      defaults[question.id] = question.options?.[0]?.value || "";
    }
    setAnswers(defaults);
  };

  const loadSessions = async (preferredId?: number) => {
    try {
      const data = await apiRequest<{ items: SessionItem[] }>("/api/v1/agent/sessions");
      setSessions(data.items);
      if (preferredId) await loadSession(preferredId);
      else if (data.items[0] && sessionId == null) await loadSession(data.items[0].id);
    } catch (err: unknown) { setError(err instanceof Error ? err.message : "会话列表加载失败"); }
  };

  const loadSession = async (id: number) => {
    setBusy(true);
    try {
      const data = await apiRequest<{ id: number; messages: Message[]; latest_run: AgentRun | null }>("/api/v1/agent/sessions/" + id);
      setSessionId(data.id);
      setMessages(data.messages || []);
      if (data.latest_run) applyRun(data.latest_run);
      else { setLatestRun(null); setAnswers({}); }
      setError("");
    } catch (err: unknown) { setError(err instanceof Error ? err.message : "会话加载失败"); }
    finally { setBusy(false); }
  };

  useEffect(() => { void loadSessions(); }, []);

  const newConversation = () => {
    setSessionId(null); setMessages([]); setLatestRun(null); setAnswers({}); setError(""); setInput("");
  };

  const deleteSession = async (item: SessionItem) => {
    if (locked) return;
    if (!window.confirm("永久删除会话 #" + item.id + " 及全部消息、工具调用和证据？此操作无法恢复。")) return;
    setDeletingId(item.id);
    setError("");
    try {
      await apiRequest<{ deleted: boolean }>("/api/v1/agent/sessions/" + item.id, { method: "DELETE" });
      const remaining = sessions.filter((session) => session.id !== item.id);
      setSessions(remaining);
      if (sessionId === item.id) {
        newConversation();
        if (remaining[0]) await loadSession(remaining[0].id);
      }
    } catch (err: unknown) { setError(err instanceof Error ? err.message : "会话删除失败"); }
    finally { setDeletingId(null); }
  };

  const send = async () => {
    const content = input.trim();
    if (!content || busy) return;
    setBusy(true); setError(""); setInput("");
    try {
      const run = await apiRequest<AgentRun>("/api/v1/agent/runs", { method: "POST", body: JSON.stringify({ session_id: sessionId, content }) });
      applyRun(run);
      await loadSessions();
    } catch (err: unknown) { setError(err instanceof Error ? err.message : "Agent 请求失败"); }
    finally { setBusy(false); }
  };

  const resume = async () => {
    if (!latestRun || busy) return;
    const missing = latestRun.pending_questions.filter((question) => !(answers[question.id] || "").trim());
    if (missing.length) { setError("请先回答所有澄清问题"); return; }
    setBusy(true); setError("");
    try {
      const run = await apiRequest<AgentRun>("/api/v1/agent/runs/" + latestRun.run_id + "/resume", { method: "POST", body: JSON.stringify({ answers }) });
      applyRun(run);
      await loadSessions();
    } catch (err: unknown) { setError(err instanceof Error ? err.message : "恢复运行失败"); }
    finally { setBusy(false); }
  };

  return (
    <div className="grid h-[calc(100vh-100px)] gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="flex min-h-0 flex-col rounded-2xl border border-border bg-white/90 p-3 shadow-sm">
        <button type="button" onClick={newConversation} disabled={locked} className="rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">＋ 新建研究会话</button>
        <div className="mt-3 flex-1 space-y-1 overflow-auto">
          {sessions.length === 0 && <p className="px-2 py-8 text-center text-xs text-accent-light">还没有历史会话</p>}
          {sessions.map((item) => {
            const selected = item.id === sessionId;
            return <div key={item.id} className={"group flex items-stretch rounded-xl transition " + (selected ? "bg-amber-50 font-semibold text-amber-900" : "text-accent-light hover:bg-stone-50")}>
              <button type="button" disabled={locked} onClick={() => { void loadSession(item.id); }} className="min-w-0 flex-1 px-3 py-2.5 text-left text-xs disabled:opacity-50"><div className="line-clamp-2">{item.title}</div><div className="mt-1 font-mono text-[9px] opacity-60">#{item.id} · {item.updated_at.slice(0, 16).replace("T", " ")}</div></button>
              <button type="button" disabled={locked} onClick={() => { void deleteSession(item); }} aria-label={"删除会话 #" + item.id} title="永久删除会话" className="shrink-0 rounded-xl px-2 text-[10px] font-semibold text-stone-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-30">{deletingId === item.id ? "…" : "删除"}</button>
            </div>;
          })}
        </div>
        <div className="mt-3 rounded-xl border border-border bg-stone-50 p-3 text-[11px] leading-5 text-accent-light"><b className="text-foreground">正式 Agent Runtime</b><p className="mt-1">事实来自只读 PostgreSQL 工具；参数有歧义时暂停在 waiting_user，回答后沿用同一 run_id 恢复。</p></div>
      </aside>

      <main className="flex min-h-0 flex-col rounded-2xl border border-border bg-white/80 shadow-sm">
        <div className="flex-1 overflow-y-auto p-5">
          <div className="mx-auto max-w-4xl space-y-5">
            {messages.length === 0 && !latestRun && (
              <div className="pb-8 pt-24 text-center"><div className="text-5xl">🕊️</div><h2 className="mt-3 text-lg font-bold">Dovish Research Agent</h2><p className="mt-1 text-sm text-accent-light">会先问清边界，再查数据、给判断、留证据。</p><div className="mx-auto mt-5 grid max-w-2xl gap-2 text-left text-xs sm:grid-cols-2"><div className="rounded-xl border border-border bg-white p-3">“600519.SH 在 2026-12-30 的收盘价是多少？”</div><div className="rounded-xl border border-border bg-white p-3">“帮我分析贵州茅台值不值得买”</div></div></div>
            )}

            {messages.map((message, index) => (
              <div key={index} className={"flex " + (message.role === "user" ? "justify-end" : "justify-start")}>
                {message.role === "assistant" && <div className="mr-3 mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface-hover">🕊️</div>}
                <div className={"max-w-[82%] rounded-2xl px-4 py-3 text-sm leading-relaxed " + (message.role === "user" ? "bg-accent text-white whitespace-pre-wrap" : "border border-border bg-surface")}>
                  {message.role === "user" ? message.content : <div className="markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown></div>}
                </div>
              </div>
            ))}

            {latestRun?.status === "waiting_user" && (
              <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4">
                <div className="flex items-center gap-2 text-sm font-bold text-amber-900"><span>🧭</span>需要你先确认几个边界</div>
                <p className="mt-1 text-xs text-amber-800">当前 run #{latestRun.run_id} 已暂停。回答后会从同一个 checkpoint 继续，不会丢弃已查到的数据。</p>
                <div className="mt-4 space-y-4">
                  {latestRun.pending_questions.map((question, qIndex) => (
                    <div key={question.id} className="rounded-xl border border-amber-200 bg-white p-3">
                      <div className="text-sm font-semibold text-foreground">{qIndex + 1}. {question.question}</div>
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        {question.options.map((option) => <button key={option.value} type="button" onClick={() => setAnswers((prev) => ({ ...prev, [question.id]: option.value }))} className={"rounded-xl border p-2.5 text-left text-xs transition " + (answers[question.id] === option.value ? "border-amber-500 bg-amber-50 ring-1 ring-amber-300" : "border-border hover:bg-stone-50")}><b>{option.label}</b>{option.description && <span className="mt-1 block text-[10px] leading-4 text-accent-light">{option.description}</span>}</button>)}
                      </div>
                      {question.allow_free_text && <input value={question.options.some((option) => option.value === answers[question.id]) ? "" : (answers[question.id] || "")} onChange={(event) => setAnswers((prev) => ({ ...prev, [question.id]: event.target.value }))} placeholder="或者输入你自己的答案…" className="mt-2 w-full rounded-lg border border-border px-3 py-2 text-xs outline-none focus:border-amber-400" />}
                    </div>
                  ))}
                </div>
                <button type="button" onClick={() => { void resume(); }} disabled={locked} className="mt-4 rounded-xl bg-amber-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-amber-700 disabled:opacity-40">{busy ? "继续分析中…" : "提交回答并继续"}</button>
              </div>
            )}

            {latestRun && latestRun.tool_calls.length > 0 && (
              <details className="rounded-2xl border border-border bg-stone-50 p-4 text-xs">
                <summary className="cursor-pointer font-semibold text-foreground">🔎 本轮工具与证据 · run #{latestRun.run_id} · {latestRun.tool_calls.length} 次调用 / {latestRun.evidence_count} 条证据</summary>
                <div className="mt-3 space-y-2">{latestRun.tool_calls.map((call) => <div key={call.id} className="rounded-lg border border-border bg-white px-3 py-2"><div className="flex items-center justify-between"><span className="font-mono font-semibold">{call.tool_name}</span><span className={call.ok ? "text-emerald-600" : "text-rose-600"}>{call.ok ? "成功" : "失败"} · {call.elapsed_ms ?? "—"} ms</span></div><div className="mt-1 break-all font-mono text-[10px] text-accent-light">{JSON.stringify(call.arguments)}</div>{call.error && <div className="mt-1 text-rose-600">{call.error}</div>}</div>)}</div>
              </details>
            )}

            {busy && <div className="flex items-center gap-3 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-xs text-sky-800"><span className="h-4 w-4 animate-spin rounded-full border-2 border-sky-500 border-t-transparent" />模型正在理解问题、选择白名单工具并核验证据…</div>}
            {error && <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">❌ {error}</div>}
            <div ref={endRef} />
          </div>
        </div>

        <div className="shrink-0 border-t border-border bg-white px-4 py-3">
          <form onSubmit={(event) => { event.preventDefault(); void send(); }} className="mx-auto flex max-w-4xl gap-3">
            <input value={input} onChange={(event) => setInput(event.target.value)} placeholder="输入研究问题，例如：600519.SH 在 2026-12-30 的收盘价是多少？" disabled={locked || latestRun?.status === "waiting_user"} className="flex-1 rounded-xl border border-border bg-background px-4 py-2.5 text-sm outline-none disabled:opacity-40" />
            <button type="submit" disabled={locked || !input.trim() || latestRun?.status === "waiting_user"} className="rounded-xl bg-accent px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-30">{busy ? "分析中…" : "发送"}</button>
          </form>
        </div>
      </main>
    </div>
  );
}
