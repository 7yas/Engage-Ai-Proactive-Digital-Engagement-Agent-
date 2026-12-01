import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from 'react';
import {
  Bot,
  Send,
  X,
  User,
  LoaderCircle,
  ShieldCheck,
  Maximize2,
  Minimize2,
  Columns2,
  Copy,
  Check,
  Trash2,
  AlertTriangle,
  BellRing,
  Wrench,
  Clock,
  ShieldAlert,
} from 'lucide-react';
import { api } from '../services/api';
import RichMessage from './RichMessage';

type ChatMessage = {
  role: 'user' | 'assistant';
  content: string;
  mcp_tools_used?: string[];
  guardrail_status?: string;
  needs_human?: boolean;
  latency_ms?: number;
  created_at?: string;
};

type ProactiveNotification = {
  dispatch_id: string;
  channel: string;
  title: string;
  message: string;
  priority: string;
  status: string;
  created_at?: string;
};

type SizeMode = 'compact' | 'wide' | 'full';

const WIDTH_STORAGE_KEY = 'ps22_chat_width';
const MODE_STORAGE_KEY = 'ps22_chat_mode';

export default function CustomerChatbot({
  customerId,
  onClose,
}: {
  customerId: string;
  onClose: () => void;
}) {
  const welcomeMessage: ChatMessage = {
    role: 'assistant',
    content: `Hello! I can help explain the account activity and engagement analysis available for **${customerId}**.\n\n- Ask about recent **transactions** or **behavioral shifts**\n- Ask why a **proactive recommendation** was triggered\n- Request a **human relationship manager** anytime`,
    guardrail_status: 'safe',
  };

  const [messages, setMessages] = useState<ChatMessage[]>([welcomeMessage]);
  const [notifications, setNotifications] = useState<ProactiveNotification[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState('');
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const [sizeMode, setSizeMode] = useState<SizeMode>(() => {
    const saved = localStorage.getItem(MODE_STORAGE_KEY);
    return saved === 'wide' || saved === 'full' ? saved : 'compact';
  });
  const [customWidth, setCustomWidth] = useState<number>(() => {
    const saved = Number(localStorage.getItem(WIDTH_STORAGE_KEY));
    return saved >= 380 && saved <= 1100 ? saved : 480;
  });

  const endRef = useRef<HTMLDivElement>(null);
  const draggingRef = useRef(false);

  useEffect(() => {
    localStorage.setItem(MODE_STORAGE_KEY, sizeMode);
  }, [sizeMode]);

  useEffect(() => {
    localStorage.setItem(WIDTH_STORAGE_KEY, String(customWidth));
  }, [customWidth]);

  useEffect(() => {
    let active = true;
    setLoadingHistory(true);
    Promise.all([
      api.chatHistory(customerId).catch(() => []),
      api.notifications(customerId).catch(() => []),
    ])
      .then(([history, notifs]) => {
        if (!active) return;
        if (Array.isArray(history) && history.length > 0) {
          setMessages(history);
        } else {
          setMessages([welcomeMessage]);
        }
        if (Array.isArray(notifs)) {
          setNotifications(notifs.filter((n: ProactiveNotification) => n.status !== 'Dismissed').slice(0, 3));
        }
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [customerId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!draggingRef.current) return;
      const newWidth = Math.min(Math.max(window.innerWidth - e.clientX - 22, 380), window.innerWidth - 44);
      setSizeMode('compact');
      setCustomWidth(newWidth);
    };
    const onUp = () => {
      draggingRef.current = false;
      document.body.style.userSelect = '';
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, []);

  const send = async (event?: FormEvent) => {
    event?.preventDefault();
    const text = input.trim();
    if (!text || sending) return;
    const next = [...messages, { role: 'user' as const, content: text }];
    setMessages(next);
    setInput('');
    setSending(true);
    setError('');
    try {
      const historyPayload = next
        .slice(0, -1)
        .map((m) => ({ role: m.role, content: m.content }));
      const result = await api.customerChat(customerId, text, historyPayload);
      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          content: result.reply || 'I could not prepare a response.',
          mcp_tools_used: result.mcp_tools_used || [],
          guardrail_status: result.guardrail_status || 'safe',
          needs_human: Boolean(result.needs_human),
          latency_ms: result.latency_ms,
        },
      ]);
      if (Array.isArray(result.proactive_notifications)) {
        setNotifications(result.proactive_notifications.slice(0, 3));
      }
    } catch (err: any) {
      setError(err?.message || 'The assistant is temporarily unavailable.');
    } finally {
      setSending(false);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  const handleClear = async () => {
    try {
      await api.clearChatHistory(customerId);
    } catch {
      // Ignore clear error and reset UI state
    }
    setMessages([welcomeMessage]);
  };

  const handleCopy = (idx: number, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1500);
  };

  const handleNotificationAction = async (dispatchId: string, action: 'opened' | 'clicked' | 'dismissed') => {
    try {
      await api.interactNotification(dispatchId, action);
      if (action === 'dismissed') {
        setNotifications((prev) => prev.filter((n) => n.dispatch_id !== dispatchId));
      } else {
        setNotifications((prev) =>
          prev.map((n) => (n.dispatch_id === dispatchId ? { ...n, status: action.charAt(0).toUpperCase() + action.slice(1) } : n))
        );
      }
    } catch {
      // ignore
    }
  };

  const panelStyle =
    sizeMode === 'full'
      ? { width: 'min(1180px, calc(100vw - 32px))', height: 'calc(100vh - 32px)' }
      : sizeMode === 'wide'
      ? { width: 'min(740px, calc(100vw - 32px))', height: 'min(820px, calc(100vh - 36px))' }
      : { width: `min(${customWidth}px, calc(100vw - 32px))`, height: 'min(720px, calc(100vh - 44px))' };

  return (
    <div className="chat-overlay" role="dialog" aria-modal="true" aria-label="Customer assistant">
      <section className={`customer-chat size-${sizeMode}`} style={panelStyle}>
        {sizeMode !== 'full' && (
          <div
            className="chat-resize-handle"
            title="Drag to resize chat width"
            onMouseDown={() => {
              draggingRef.current = true;
              document.body.style.userSelect = 'none';
            }}
          />
        )}

        <header className="chat-header">
          <div className="chat-avatar">
            <Bot size={20} />
          </div>
          <div className="chat-heading">
            <strong>Customer Assistant</strong>
            <span>MCP-Connected · {customerId}</span>
          </div>
          <div className="chat-size-controls">
            <button
              type="button"
              className={`chat-icon-btn ${sizeMode === 'compact' ? 'active' : ''}`}
              title="Compact size"
              onClick={() => {
                setSizeMode('compact');
                setCustomWidth(480);
              }}
            >
              <Minimize2 size={14} />
            </button>
            <button
              type="button"
              className={`chat-icon-btn ${sizeMode === 'wide' ? 'active' : ''}`}
              title="Wide view"
              onClick={() => setSizeMode('wide')}
            >
              <Columns2 size={14} />
            </button>
            <button
              type="button"
              className={`chat-icon-btn ${sizeMode === 'full' ? 'active' : ''}`}
              title="Fullscreen"
              onClick={() => setSizeMode(sizeMode === 'full' ? 'wide' : 'full')}
            >
              <Maximize2 size={14} />
            </button>
            <button
              type="button"
              className="chat-icon-btn"
              title="Clear conversation"
              onClick={handleClear}
            >
              <Trash2 size={14} />
            </button>
          </div>
          <button className="chat-close" onClick={onClose} aria-label="Close assistant">
            <X size={19} />
          </button>
        </header>

        <div className="chat-context">
          <ShieldCheck size={15} />
          <span>Customer-scoped MCP tools · Input/Output Guardrails active · Drag left edge to resize</span>
        </div>

        {notifications.length > 0 && (
          <div className="chat-proactive-banner">
            <div className="proactive-banner-head">
              <BellRing size={14} />
              <span>Proactive Updates ({notifications.length})</span>
            </div>
            {notifications.map((n) => (
              <div key={n.dispatch_id} className="proactive-banner-item">
                <div>
                  <strong>{n.title}</strong>
                  <span className="channel-pill">{n.channel}</span>
                  <p>{n.message}</p>
                </div>
                <div className="proactive-banner-actions">
                  <button
                    type="button"
                    onClick={() => {
                      handleNotificationAction(n.dispatch_id, 'opened');
                      setInput(`Tell me more about: ${n.title}`);
                    }}
                  >
                    Ask AI
                  </button>
                  <button
                    type="button"
                    className="ghost"
                    onClick={() => handleNotificationAction(n.dispatch_id, 'dismissed')}
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="chat-messages">
          {loadingHistory ? (
            <div className="chat-typing">
              <LoaderCircle size={15} className="spin" /> Loading conversation history…
            </div>
          ) : (
            messages.map((message, index) => (
              <div className={`chat-line ${message.role}`} key={index}>
                <div className="chat-message-icon">
                  {message.role === 'assistant' ? <Bot size={15} /> : <User size={15} />}
                </div>
                <div className="chat-bubble-wrap">
                  <div className="chat-bubble">
                    {message.role === 'assistant' ? (
                      <RichMessage content={message.content} />
                    ) : (
                      <span>{message.content}</span>
                    )}
                  </div>

                  {message.role === 'assistant' && (
                    <div className="chat-meta-row">
                      {message.guardrail_status && message.guardrail_status !== 'safe' && (
                        <span className={`meta-pill ${message.guardrail_status === 'blocked' || message.guardrail_status === 'rate_limited' ? 'danger' : 'warn'}`}>
                          <ShieldAlert size={11} /> {message.guardrail_status.replace('_', ' ')}
                        </span>
                      )}
                      {message.mcp_tools_used && message.mcp_tools_used.length > 0 && (
                        <span className="meta-pill tool">
                          <Wrench size={11} /> {Array.from(new Set(message.mcp_tools_used)).join(', ')}
                        </span>
                      )}
                      {message.latency_ms ? (
                        <span className="meta-pill">
                          <Clock size={11} /> {Math.round(message.latency_ms)} ms
                        </span>
                      ) : null}
                      <button
                        type="button"
                        className="copy-msg-btn"
                        onClick={() => handleCopy(index, message.content)}
                        title="Copy response"
                      >
                        {copiedIdx === index ? <Check size={12} /> : <Copy size={12} />}
                      </button>
                    </div>
                  )}

                  {message.needs_human && (
                    <div className="chat-escalation-card">
                      <AlertTriangle size={15} />
                      <div>
                        <strong>Human Relationship Manager Recommended</strong>
                        <p>This request involves sensitive account topics. A banking specialist can follow up directly.</p>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
          {sending && (
            <div className="chat-line assistant">
              <div className="chat-message-icon">
                <Bot size={15} />
              </div>
              <div className="chat-bubble chat-typing">
                <LoaderCircle size={15} className="spin" /> Checking customer context via MCP…
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        {error && <div className="chat-error">{error}</div>}

        <div className="chat-suggestions">
          {[
            'Summarize my profile & recent transactions in a table',
            'What behavioral changes were detected?',
            'Why was this proactive action recommended?',
            'Connect me to a relationship manager',
          ].map((item) => (
            <button key={item} type="button" disabled={sending} onClick={() => setInput(item)}>
              {item}
            </button>
          ))}
        </div>

        <form className="chat-compose" onSubmit={send}>
          <textarea
            rows={1}
            maxLength={2000}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about your account, transactions, or recommendations… (Shift+Enter for newline)"
            disabled={sending}
          />
          <span className="char-count">{input.length}/2000</span>
          <button type="submit" disabled={sending || !input.trim()} aria-label="Send message">
            <Send size={17} />
          </button>
        </form>
        <p className="chat-disclaimer">
          Information is based on available records and is not personalized financial advice.
        </p>
      </section>
    </div>
  );
}
