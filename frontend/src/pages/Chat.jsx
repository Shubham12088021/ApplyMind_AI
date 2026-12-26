import { useState, useRef, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams, Link } from "react-router-dom";
import {
  Sparkles,
  Plus,
  MessageSquareText,
  Send,
  Square,
  Copy,
  MoreHorizontal,
  Pencil,
  Trash2,
  ChevronDown,
  ArrowUpRight,
  Menu,
  Check,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import toast from "react-hot-toast";
import {
  get,
  post,
  patch,
  remove,
  health,
  streamMessage,
  errorText,
} from "../services/api";
import {
  Dialog,
  Button,
  QueryState,
  Loading,
  Badge,
} from "../components/Common";
import { money, dateLabel } from "../utils";
const prompts = [
  "Where did I apply this week?",
  "Show my pending applications.",
  "Which jobs require Generative AI?",
  "What is my interview conversion rate?",
  "Show upcoming interviews.",
  "Which company offers the highest stipend?",
];
export function parseSaved(message) {
  const text = message.message || "",
    lines = text.split("\n");
  if (message.sender === "assistant") {
    for (let i = 1; i < lines.length; i++) {
      try {
        const data = JSON.parse(lines.slice(i).join("\n"));
        if (data && typeof data === "object")
          return {
            ...message,
            message: lines.slice(0, i).join("\n"),
            data,
            sources: Array.isArray(data)
              ? data.filter((x) => x.excerpt && x.application_id)
              : [],
          };
      } catch {}
    }
  }
  return message;
}
function Value({ value }) {
  if (value == null) return "Not provided";
  if (Array.isArray(value))
    return (
      <ul>
        {value.map((v, i) => (
          <li key={i}>
            <Value value={v} />
          </li>
        ))}
      </ul>
    );
  if (typeof value === "object")
    return (
      <dl className="response-fields">
        {Object.entries(value)
          .filter(
            ([k, v]) =>
              !["user_id", "id", "embedding"].includes(k) &&
              v != null &&
              v !== "",
          )
          .map(([k, v]) => (
            <div key={k}>
              <dt>{k.replaceAll("_", " ")}</dt>
              <dd>
                <Value value={v} />
              </dd>
            </div>
          ))}
      </dl>
    );
  return String(value);
}
function Result({ record, onConfirm, onCancel, busy }) {
  const sources = record.sources || [],
    data = record.data,
    companySummary = data && !Array.isArray(data) &&
      (Object.hasOwn(data, "distinct_companies") && Object.keys(data).length === 1 ||
       Object.hasOwn(data, "company_names") && Object.keys(data).length === 1),
    apps =
      Array.isArray(data) &&
      data.length &&
      data.every((x) => x.company_name && x.id);
  return (
    <div className="assistant-result">
      <ReactMarkdown>{record.message || ""}</ReactMarkdown>
      {sources.length > 0 ? (
        <div className="sources">
          <p className="eyebrow">SOURCES · {sources.length}</p>
          {sources.map((s, i) => (
            <details key={s.chunk_id || i}>
              <summary>
                <span className="source-index">{s.citation || i + 1}</span>
                <strong>{s.company_name}</strong>
                <span>{s.source?.replaceAll("_", " ")}</span>
                <ChevronDown size={16} />
              </summary>
              <p>{s.job_role || ""}</p>
              <blockquote>{s.excerpt}</blockquote>
              <Link
                className="text-link"
                to={"/applications/" + s.application_id}
              >
                View application <ArrowUpRight size={14} />
              </Link>
            </details>
          ))}
        </div>
      ) : apps ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Company</th>
                <th>Role</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link to={"/applications/" + a.id}>{a.company_name}</Link>
                  </td>
                  <td>{a.job_role || "—"}</td>
                  <td>
                    {a.application_status ? (
                      <Badge status={a.application_status} />
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        data && !companySummary && (
          <div className="response-card">
            <Value value={data} />
          </div>
        )
      )}
      {record.requires_confirmation && (
        <div className="confirmation">
          <p>Review this action before continuing.</p>
          <Button className="primary" busy={busy} onClick={onConfirm}>
            <Check size={16} /> Confirm
          </Button>
          <button disabled={busy} onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
      <button
        className="icon copy"
        aria-label="Copy response"
        onClick={() =>
          navigator.clipboard.writeText(record.message).then(
            () => toast.success("Copied"),
            () => toast.error("Clipboard unavailable"),
          )
        }
      >
        <Copy size={16} />
      </button>
    </div>
  );
}
export function Chat() {
  const qc = useQueryClient(),
    [params] = useSearchParams(),
    [sid, setSid] = useState(null),
    [input, setInput] = useState(params.get("prompt") || ""),
    [messages, setMessages] = useState([]),
    [busy, setBusy] = useState(false),
    [side, setSide] = useState(false),
    [rename, setRename] = useState(null),
    [title, setTitle] = useState(""),
    [del, setDel] = useState(null),
    [failure, setFailure] = useState(null);
  const controller = useRef(null),
    bottom = useRef(null),
    textarea = useRef(null);
  const sessions = useQuery({
      queryKey: ["chat", "sessions"],
      queryFn: () => get("/chat/sessions"),
    }),
    status = useQuery({
      queryKey: ["ai-health"],
      queryFn: health,
      retry: false,
      refetchInterval: 30000,
    }),
    history = useQuery({
      queryKey: ["chat", "history", sid],
      queryFn: () => get("/chat/sessions/" + sid),
      enabled: !!sid,
    });
  useEffect(() => {
    if (history.data && !busy)
      setMessages(history.data.messages.map(parseSaved));
  }, [history.data, sid]);
  useEffect(() => {
    bottom.current?.parentElement?.scrollTo({
      top: bottom.current.parentElement.scrollHeight,
      behavior: "instant",
    });
  }, [messages, busy]);
  useEffect(() => {
    if (textarea.current) {
      textarea.current.style.height = "auto";
      textarea.current.style.height =
        Math.min(160, textarea.current.scrollHeight) + "px";
    }
  }, [input]);
  async function create() {
    const created = await post("/chat/sessions", { title: "New conversation" });
    setSid(created.id);
    setMessages([]);
    qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
    return created.id;
  }
  async function send(text, kind = "message") {
    if (busy || !text.trim()) return;
    setBusy(true);
    setFailure(null);
    const aborter = new AbortController();
    controller.current = aborter;
    try {
      const current = sid || (await create());
      setInput("");
      setMessages((m) => [...m, { sender: "user", message: text }]);
      const key = crypto.randomUUID();
      const result =
        kind === "message"
          ? await streamMessage(
              { session_id: current, message: text },
              key,
              aborter.signal,
            )
          : await post(
              "/chat/" + kind,
              { session_id: current },
              {
                headers: { "Idempotency-Key": key },
                signal: aborter.signal,
                timeout: 180000,
              },
            );
      setMessages((m) => [
        ...m.map((r) => ({ ...r, requires_confirmation: false })),
        { ...result, sender: "assistant" },
      ]);
      qc.invalidateQueries({
        predicate: (q) =>
          ["applications", "analytics", "reminders"].includes(q.queryKey[0]),
      });
      qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
    } catch (e) {
      if (aborter.signal.aborted)
        setFailure(
          "Stopped waiting. The backend may still finish the request; reopen the conversation to check.",
        );
      else setFailure(errorText(e));
      qc.invalidateQueries({ queryKey: ["chat", "history", sid] });
    } finally {
      setBusy(false);
      controller.current = null;
    }
  }
  function select(id) {
    if (busy) return;
    if (id !== sid) {
      setSid(id);
      setMessages([]);
      setFailure(null);
    }
    setSide(false);
  }
  return (
    <div className="chat-layout">
      <aside className={"chat-sidebar " + (side ? "show-chat-sidebar" : "")}>
        <button
          className="primary full"
          disabled={busy}
          onClick={() => create().catch((e) => toast.error(errorText(e)))}
        >
          <Plus size={18} /> New chat
        </button>
        <p className="eyebrow">CONVERSATIONS</p>
        <QueryState query={sessions}>
          {(rows) =>
            rows.length ? (
              rows.map((s) => (
                <div
                  className={"conversation " + (s.id === sid ? "active" : "")}
                  key={s.id}
                >
                  <button
                    className="conversation-name"
                    onClick={() => select(s.id)}
                    disabled={busy}
                  >
                    <MessageSquareText size={16} />
                    <span>{s.title}</span>
                  </button>
                  <button
                    className="icon"
                    aria-label="Rename conversation"
                    disabled={busy}
                    onClick={() => {
                      setTitle(s.title);
                      setRename(s);
                    }}
                  >
                    <Pencil size={14} />
                  </button>
                  <button
                    className="icon"
                    aria-label="Delete conversation"
                    disabled={busy}
                    onClick={() => setDel(s)}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))
            ) : (
              <p className="muted">Your conversations will appear here.</p>
            )
          }
        </QueryState>
      </aside>
      <section className="chat-main">
        <header className="chat-header">
          <button
            className="icon chat-menu"
            aria-label="Toggle conversations"
            onClick={() => setSide(!side)}
          >
            <Menu />
          </button>
          <span className="assistant-logo">
            <Sparkles />
          </span>
          <div>
            <strong>ApplyMind Assistant</strong>
            <small>
              <i
                className={"status-dot " + (status.isSuccess ? "online" : "")}
              />
              {status.isSuccess
                ? "AI online"
                : status.isPending
                  ? "Checking connection"
                  : "AI unavailable"}
            </small>
          </div>
        </header>
        <div className="chat-scroll">
          {history.isPending && sid && messages.length === 0 ? (
            <Loading />
          ) : messages.length === 0 && !busy ? (
            <div className="chat-welcome">
              <div className="assistant-logo big">
                <Sparkles size={30} />
              </div>
              <h1>How can I help with your career?</h1>
              <p>
                Ask about your applications, interviews, or job descriptions in
                English, Hindi or Hinglish.
              </p>
              <div className="suggestions">
                {prompts.map((p) => (
                  <button key={p} disabled={busy} onClick={() => send(p)}>
                    <span className="suggestion-icon"><MessageSquareText size={18} /></span>
                    <span>{p}</span>
                    <ArrowUpRight size={16} />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="messages">
              {messages.map((m, i) => (
                <article key={m.id || i} className={"message " + m.sender}>
                  {m.sender === "assistant" ? (
                    <>
                      <span className="assistant-logo">
                        <Sparkles size={18} />
                      </span>
                      <Result
                        record={m}
                        busy={busy}
                        onConfirm={() => send("Confirm", "confirm")}
                        onCancel={() => send("Cancel", "cancel")}
                      />
                    </>
                  ) : (
                    <div className="user-message">{m.message}</div>
                  )}
                </article>
              ))}
              {busy && (
                <div className="thinking">
                  <Sparkles size={18} />
                  <span>Working on your request…</span>
                  <i />
                  <i />
                  <i />
                </div>
              )}
              {failure && <div className="failure">{failure}</div>}
            </div>
          )}
          <div ref={bottom} />
        </div>
        <div className="composer-wrap">
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            <textarea
              ref={textarea}
              aria-label="Message ApplyMind"
              placeholder="Ask about your applications…"
              maxLength={2000}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  send(input);
                }
              }}
            />
            {busy ? (
              <button
                type="button"
                className="primary square"
                aria-label="Stop waiting"
                onClick={() => controller.current?.abort()}
              >
                <Square size={19} />
              </button>
            ) : (
              <button
                className="primary square"
                aria-label="Send message"
                disabled={!input.trim()}
              >
                <Send size={19} />
              </button>
            )}
          </form>
          <small>
            AI uses your saved application records. Review suggested changes
            before confirming.
          </small>
        </div>
      </section>
      {rename && (
        <Dialog title="Rename conversation" onClose={() => setRename(null)}>
          <form
            className="dialog-body"
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await patch("/chat/sessions/" + rename.id, { title });
                qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
                setRename(null);
              } catch (err) {
                toast.error(errorText(err));
              }
            }}
          >
            <label>
              Title
              <input
                required
                maxLength={120}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
            <div className="dialog-actions">
              <button type="button" onClick={() => setRename(null)}>
                Cancel
              </button>
              <button className="primary">Save</button>
            </div>
          </form>
        </Dialog>
      )}
      {del && (
        <Dialog title="Delete conversation?" onClose={() => setDel(null)}>
          <div className="dialog-body">
            <p>Delete this chat and its saved messages?</p>
            <div className="dialog-actions">
              <button onClick={() => setDel(null)}>Cancel</button>
              <button
                className="danger"
                onClick={async () => {
                  try {
                    await remove("/chat/sessions/" + del.id);
                    if (sid === del.id) {
                      setSid(null);
                      setMessages([]);
                    }
                    qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
                    setDel(null);
                  } catch (e) {
                    toast.error(errorText(e));
                  }
                }}
              >
                Delete
              </button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}
