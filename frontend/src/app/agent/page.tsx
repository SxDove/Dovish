"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface Message { role: "user" | "assistant"; content: string; }
type Status = "idle" | "loading" | "streaming";
interface ParsedMsg { reasoning: string; answer: string; }

const MAX_DISPLAY_MSGS = 50;
const MAX_HISTORY_MSGS = 20;
const REASONING_SEP = "\n\n---\n\n";

/** 将 assistant 的原始内容拆分为「思考过程」和「正式回答」 */
function parseContent(text: string): ParsedMsg {
  const trimmed = text.trimStart();
  if (!trimmed.startsWith("> **思考过程**")) return { reasoning: "", answer: text };

  const idx = trimmed.indexOf(REASONING_SEP);
  if (idx === -1) {
    const raw = trimmed.slice("> **思考过程**".length).replace(/^\n?/, "");
    return { reasoning: raw.replace(/^> /gm, "").trim(), answer: "" };
  }

  const rawReasoning = trimmed.slice("> **思考过程**".length, idx).replace(/^\n?/, "");
  return {
    reasoning: rawReasoning.replace(/^> /gm, "").trim(),
    answer: trimmed.slice(idx + REASONING_SEP.length),
  };
}

function ThinkingBlock({ text, isStreaming }: { text: string; isStreaming: boolean }) {
  const [open, setOpen] = useState(true);

  if (!text && !isStreaming) return null;

  return (
    <details open={open} className="group mb-3">
      <summary
        onClick={(e) => { e.preventDefault(); setOpen(!open); }}
        className="flex cursor-pointer items-center gap-2 text-xs text-gray-400 select-none hover:text-gray-500 transition-colors"
      >
        <span className={`transition-transform duration-200 ${open ? "rotate-90" : ""}`}>▶</span>
        <span className="font-medium">{isStreaming ? "思考中…" : "思考过程"}</span>
        {isStreaming && <span className="inline-block w-1.5 h-3 bg-gray-300 ml-0.5 animate-pulse" />}
      </summary>
      <div className="mt-2 rounded-lg border border-gray-100 bg-gray-50/70 px-3.5 py-2.5 text-xs leading-relaxed text-gray-500 whitespace-pre-wrap">
        {text}
      </div>
    </details>
  );
}

/** Markdown 渲染器 — 让表格、标题、加粗、引用都正确显示 */
function MarkdownContent({ content, isStreaming }: { content: string; isStreaming: boolean }) {
  return (
    <div className="markdown-body text-sm leading-relaxed">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          table({ children }) {
            return (
              <div className="overflow-x-auto my-2">
                <table className="w-full text-xs border-collapse border border-gray-200">
                  {children}
                </table>
              </div>
            );
          },
          th({ children }) {
            return (
              <th className="border border-gray-200 bg-gray-50 px-2 py-1.5 font-semibold text-left">
                {children}
              </th>
            );
          },
          td({ children }) {
            return (
              <td className="border border-gray-200 px-2 py-1.5">
                {children}
              </td>
            );
          },
          strong({ children }) {
            return <strong className="font-semibold">{children}</strong>;
          },
          blockquote({ children }) {
            return (
              <blockquote className="border-l-3 border-gray-300 pl-3 my-2 text-gray-500 text-xs italic">
                {children}
              </blockquote>
            );
          },
          h4({ children }) {
            return <h4 className="text-sm font-bold mt-3 mb-1.5">{children}</h4>;
          },
          h3({ children }) {
            return <h3 className="text-base font-bold mt-4 mb-2">{children}</h3>;
          },
          p({ children }) {
            return <p className="my-1">{children}</p>;
          },
          code({ children }) {
            return (
              <code className="bg-gray-100 rounded px-1 py-0.5 text-xs font-mono">
                {children}
              </code>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
      {isStreaming && (
        <span className="inline-block w-1.5 h-4 bg-accent ml-0.5 animate-pulse align-text-bottom" />
      )}
    </div>
  );
}

export default function AgentPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const endRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const streamingRef = useRef(false);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setMessages(prev => {
      const last = prev[prev.length - 1];
      if (last?.role === "assistant" && !last.content) {
        return prev.slice(0, -1);
      }
      return prev;
    });
    setStatus("idle");
    streamingRef.current = false;
  }, []);

  const send = async () => {
    const text = input.trim();
    if (!text || streamingRef.current) return;
    streamingRef.current = true;

    const userMsg: Message = { role: "user", content: text };
    const asstMsg: Message = { role: "assistant", content: "" };
    setMessages(prev => [...prev, userMsg, asstMsg]);
    setInput("");
    setStatus("loading");

    const historySnapshot = messages
      .filter(m => !(m.role === "assistant" && !m.content))
      .slice(-MAX_HISTORY_MSGS);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const res = await fetch("/api/agent", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: [...historySnapshot, userMsg] }),
        signal: controller.signal,
      });

      if (!res.ok) {
        const errText = await res.text().catch(() => "");
        throw new Error(`HTTP ${res.status}${errText ? `: ${errText}` : ""}`);
      }

      setStatus("streaming");
      const reader = res.body!.getReader();
      const dec = new TextDecoder();
      let accumulated = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = dec.decode(value, { stream: true });
        accumulated += chunk;
        setMessages(prev => {
          const next = [...prev];
          const last = next[next.length - 1];
          if (last?.role === "assistant") {
            next[next.length - 1] = { ...last, content: accumulated };
          }
          return next;
        });
      }
    } catch (e: unknown) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      const errMsg = e instanceof Error ? e.message : "未知错误";
      setMessages(prev => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (last?.role === "assistant" && !last.content) {
          next[next.length - 1] = { role: "assistant", content: `❌ 请求失败：${errMsg}` };
        } else if (last?.role === "assistant") {
          next[next.length - 1] = { ...last, content: last.content + `\n\n❌ 请求中断：${errMsg}` };
        }
        return next;
      });
    } finally {
      setStatus("idle");
      abortRef.current = null;
      streamingRef.current = false;
    }
  };

  const visibleMessages = messages.length > MAX_DISPLAY_MSGS
    ? messages.slice(-MAX_DISPLAY_MSGS)
    : messages;

  const isBusy = status === "loading" || status === "streaming";

  return (
    <div className="flex h-[calc(100vh-100px)] flex-col">
      <div className="flex-1 overflow-y-auto px-2 py-4">
        <div className="mx-auto max-w-3xl">
          {messages.length === 0 && (
            <div className="text-center pt-20 pb-12">
              <div className="text-5xl mb-3">🕊️</div>
              <h2 className="text-lg font-semibold">Dovish Agent</h2>
              <p className="text-sm text-accent-light mt-1">A 股量化投研智能体</p>
            </div>
          )}

          {visibleMessages.map((msg, i) => {
            const isLastAssistant = i === visibleMessages.length - 1 && status !== "idle";
            const { reasoning, answer } = msg.role === "assistant"
              ? parseContent(msg.content)
              : { reasoning: "", answer: msg.content };

            return (
              <div key={i} className={`flex mb-5 ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
                {msg.role === "assistant" && (
                  <div className="mr-3 mt-1 h-8 w-8 shrink-0 rounded-full bg-surface-hover flex items-center justify-center text-sm">🕊️</div>
                )}

                <div className={`max-w-[75%] ${msg.role === "user" ? "" : "min-w-0"}`}>
                  {/* 思考过程块（仅 assistant） */}
                  {msg.role === "assistant" && (
                    <ThinkingBlock
                      text={reasoning}
                      isStreaming={isLastAssistant && status === "loading"}
                    />
                  )}

                  {/* 正式回答 / 用户消息 */}
                  {(answer || msg.role === "user") ? (
                    <div
                      className={`rounded-2xl px-4 py-3 leading-relaxed ${
                        msg.role === "user"
                          ? "bg-accent text-white text-sm"
                          : "border border-border bg-surface"
                      }`}
                    >
                      {msg.role === "user" ? (
                        <span className="text-sm whitespace-pre-wrap">{answer || msg.content}</span>
                      ) : (
                        <MarkdownContent
                          content={answer}
                          isStreaming={isLastAssistant && status === "streaming"}
                        />
                      )}
                    </div>
                  ) : msg.role === "assistant" && !reasoning && !answer && status === "loading" ? (
                    <div className="rounded-2xl border border-border bg-surface px-4 py-3">
                      <span className="inline-block w-2 h-4 bg-accent animate-pulse" />
                    </div>
                  ) : null}
                </div>

                {msg.role === "user" && (
                  <div className="ml-3 mt-1 h-8 w-8 shrink-0 rounded-full bg-accent text-white text-xs flex items-center justify-center">U</div>
                )}
              </div>
            );
          })}
          <div ref={endRef} />
        </div>
      </div>

      <div className="shrink-0 border-t border-border bg-white px-4 py-3">
        <form onSubmit={e => { e.preventDefault(); send(); }} className="mx-auto flex max-w-3xl gap-3">
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            placeholder="输入研究问题、股票代码或任务…"
            className="flex-1 rounded-xl border border-border bg-background px-4 py-2.5 text-sm outline-none disabled:opacity-40"
            disabled={isBusy}
          />
          {isBusy ? (
            <button type="button" onClick={cancel}
              className="rounded-xl bg-red-500 px-5 py-2.5 text-sm text-white hover:bg-red-600">
              取消
            </button>
          ) : (
            <button type="submit" disabled={!input.trim()}
              className="rounded-xl bg-accent px-5 py-2.5 text-sm text-white hover:bg-accent-hover disabled:opacity-30">
              发送
            </button>
          )}
        </form>
      </div>
    </div>
  );
}
