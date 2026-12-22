"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { ChatMessage } from "@/lib/types";
import { ChatActionList } from "./ChatActionList";

const EXAMPLES = ["How concentrated is my portfolio?", "Buy 5 shares of NVDA", "Add PYPL to my watchlist"];

function Message({ role, content, actions }: ChatMessage) {
  const own = role === "user";
  return (
    <div
      data-testid={`chat-message-${role}`}
      className={own ? "ml-8 self-end rounded-md bg-raised px-3 py-2" : "mr-2 self-start"}
    >
      <p className="break-words whitespace-pre-wrap">{content}</p>
      {actions && <ChatActionList actions={actions} />}
    </div>
  );
}

interface Props {
  open: boolean;
  onToggle: () => void;
  /** Called after each assistant reply, which may have changed the account. */
  onReply: () => Promise<void>;
}

export function ChatPanel({ open, onToggle, onReply }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  /** Sending waits for this, so stored history never includes the new message. */
  const historyLoaded = useRef<Promise<void>>(null);

  useEffect(() => {
    let active = true;
    historyLoaded.current = api.chatHistory().then(
      (stored) => {
        if (active) setMessages((current) => [...stored, ...current]);
      },
      (cause: Error) => {
        if (active) setError(cause.message);
      },
    );
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages, loading, error, open]);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || loading) return;
    setDraft("");
    setError(null);
    setLoading(true);
    setMessages((current) => [...current, { role: "user", content, actions: null }]);
    try {
      await historyLoaded.current;
      const { message, trades, watchlist_changes } = await api.chat(content);
      setMessages((current) => [
        ...current,
        { role: "assistant", content: message, actions: { trades, watchlist_changes } },
      ]);
      await onReply();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <aside
      aria-label="Assistant"
      data-testid="chat-panel"
      className={`flex min-h-0 min-w-0 flex-col bg-panel ${open ? "h-120 lg:h-auto" : ""}`}
    >
      <button
        data-testid="chat-toggle"
        aria-expanded={open}
        aria-label={open ? "Collapse assistant" : "Open assistant"}
        onClick={onToggle}
        className={`flex h-8 shrink-0 items-center justify-between gap-2 px-3 font-semibold hover:text-accent ${
          open ? "" : "lg:h-auto lg:flex-1 lg:items-start lg:py-3 lg:[writing-mode:vertical-rl]"
        }`}
      >
        Assistant
        <span className="font-normal text-muted">{open ? "Collapse" : "Open"}</span>
      </button>
      {open && (
        <>
          <div aria-live="polite" className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-3 py-2">
            {messages.length === 0 && !loading && (
              <div className="space-y-2 text-muted">
                <p>Ask about your portfolio, or have the assistant trade and manage your watchlist.</p>
                {EXAMPLES.map((example) => (
                  <button
                    key={example}
                    onClick={() => setDraft(example)}
                    className="block text-left text-data hover:underline"
                  >
                    {example}
                  </button>
                ))}
              </div>
            )}
            {messages.map((message, index) => (
              <Message key={index} {...message} />
            ))}
            {loading && (
              <p data-testid="chat-loading" className="animate-pulse text-muted">
                Thinking...
              </p>
            )}
            {error && (
              <p data-testid="chat-error" role="alert" className="text-down">
                {error}
              </p>
            )}
            <div ref={end} />
          </div>
          <form onSubmit={send} className="flex gap-2 border-t border-line p-3">
            <input
              data-testid="chat-input"
              aria-label="Message"
              placeholder="Ask or give an order"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              className="field min-w-0 flex-1"
            />
            <button data-testid="chat-send" className="submit" disabled={loading}>
              Send
            </button>
          </form>
        </>
      )}
    </aside>
  );
}
