import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import {
  Check,
  FileText,
  History,
  LayoutDashboard,
  Lock,
  Menu,
  MessageSquare,
  Paperclip,
  Pencil,
  Plus,
  Send,
  Trash2,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  askAssistant,
  askAssistantStream,
  deleteHistory,
  deleteMessage,
  getHistories,
  getMessages,
  renameHistory,
  updateMessage,
} from "../api/client";
import {
  Avatar,
  Banner,
  GhostButton,
  Modal,
  Sidebar,
  Spinner,
  inputClass,
} from "../components/ui";
import { formatRelative, formatTime } from "../utils/format";

const SUGGESTIONS = [];

/**
 * Make model output safe for remark-math/rehype-katex.
 *
 * Models are inconsistent: some emit $$...$$, some emit \[...\] or bare
 * LaTeX with no delimiters, and some add \tag, which KaTeX rejects. Normalise
 * all of them so nothing is shown as raw code or a red parse error.
 */
function normalizeMath(input) {
  if (!input) return input;
  let text = input;

  // \[ ... \] -> $$ ... $$ and \( ... \) -> $ ... $
  text = text.replace(/\\\[([\s\S]*?)\\\]/g, (_, body) => `\n$$${body}$$\n`);
  text = text.replace(/\\\(([\s\S]*?)\\\)/g, (_, body) => `$${body}$`);

  // equation environments -> display math; align -> aligned inside $$
  text = text.replace(
    /\\begin\{(?:equation|displaymath)\*?\}([\s\S]*?)\\end\{(?:equation|displaymath)\*?\}/g,
    (_, body) => `\n$$${body}$$\n`,
  );
  text = text.replace(
    /\\begin\{align\*?\}([\s\S]*?)\\end\{align\*?\}/g,
    (_, body) => `\n$$\n\\begin{aligned}\n${body}\n\\end{aligned}\n$$\n`,
  );

  // KaTeX rejects \tag outside the amsmath package.
  text = text.replace(/\\tag\*?\{([^}]*)\}/g, (_, tag) => `\\qquad(${tag})`);

  // Wrap a line of bare display LaTeX (starts with a command, or is a
  // frac/mathrm equation). Prose lines are left alone.
  text = text
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.includes("$")) return line;
      const startsWithCommand = /^\\[a-zA-Z]+/.test(trimmed);
      const isEquation =
        /\\(?:frac|mathrm|operatorname)\b/.test(trimmed) &&
        /[=^_]/.test(trimmed);
      return startsWithCommand || isEquation ? `$$${trimmed}$$` : line;
    })
    .join("\n");

  return text;
}

function Welcome({ onAsk }) {
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center py-10 text-center sm:py-14">
      <span className="logo-rise-delayed flex h-16 items-center justify-center">
        <img
          src="/ensam-mark.png"
          alt="ENSAM"
          className="h-14 w-auto object-contain"
        />
      </span>
      <h2 className="mt-4 text-base font-bold text-slate-900">
        Explorez les mémoires de l&apos;université
      </h2>
      <p className="mt-2 max-w-md text-xs leading-relaxed text-slate-500">
        Posez une question : l&apos;assistant retrouve les passages pertinents
        dans les mémoires et articles indexés, puis vous les présente avec leurs
        sources.
      </p>
      <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            onClick={() => onAsk(suggestion)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-left text-[11px] font-medium leading-relaxed text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50/50 hover:text-indigo-700"
          >
            {suggestion}
          </button>
        ))}
      </div>
    </div>
  );
}

function CitationCard({ citation }) {
  if (!citation) return null;
  const meta = [
    citation.filiere,
    citation.encadrant,
    citation.page ? `page ${citation.page}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
        Sources citées
      </p>
      <p className="mt-1 flex items-center gap-1.5 text-[11px] font-medium text-slate-800">
        <FileText className="h-3 w-3 shrink-0 text-indigo-600" />
        <span className="truncate">{citation.document1}</span>
      </p>
      {meta && <p className="pl-[18px] text-[10px] text-slate-500">{meta}</p>}
    </div>
  );
}

function SourceGrid({ results, onSelect }) {
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
      {results.slice(0, 3).map((result, index) => {
        const meta = result.metadata || {};
        const title = meta.title || meta.document1 || `Source ${index + 1}`;
        const sub = meta.page
          ? `page ${meta.page}`
          : meta.section || "Passage pertinent";
        return (
          <div
            key={result.id || index}
            onClick={() => onSelect?.(result)}
            className="cursor-pointer rounded-lg bg-white p-2.5 ring-1 ring-slate-200 transition hover:ring-indigo-300"
            title={result.text}
          >
            <div className="flex items-start gap-2">
              <FileText className="mt-0.5 h-4 w-4 shrink-0 text-red-500" />
              <div className="min-w-0">
                <p className="truncate text-[11px] font-semibold text-slate-900">
                  {title}
                </p>
                <p className="text-[10px] text-slate-500">{sub}</p>
              </div>
            </div>
            <p className="mt-1.5 line-clamp-2 text-[10px] leading-relaxed text-slate-500">
              {result.text}
            </p>
          </div>
        );
      })}
    </div>
  );
}

export default function ChatPage() {
  const { user, token, logout } = useAuth();
  const navigate = useNavigate();
  const params = useParams();

  const selectedId = params.historyId ? Number(params.historyId) : null;

  const [histories, setHistories] = useState([]);
  const [historiesLoaded, setHistoriesLoaded] = useState(false);
  const [messages, setMessages] = useState([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editingText, setEditingText] = useState("");
  const [renameTarget, setRenameTarget] = useState(null);
  const [renameValue, setRenameValue] = useState("");
  const [selectedChunk, setSelectedChunk] = useState(null);

  const textareaRef = useRef(null);
  const bottomRef = useRef(null);
  // Retrieval chunks are kept in memory so the source cards survive a reload
  // of the conversation during this session.
  const retrievalCache = useRef(new Map());
  const streamAbortRef = useRef(null);

  // Abort an in-flight stream when switching conversation or unmounting.
  useEffect(() => () => streamAbortRef.current?.abort(), [selectedId]);

  const isAdmin = user.role === "admin";
  const selectedHistory = histories.find(
    (history) => history.id === selectedId,
  );

  function handleUnauthorized(err) {
    if (err?.status !== 401) return false;
    logout();
    navigate("/login", { replace: true });
    return true;
  }

  function mergeRetrieval(list) {
    return list.map((message) => {
      const retrieval = retrievalCache.current.get(message.id);
      return retrieval ? { ...message, retrieval } : message;
    });
  }

  useEffect(() => {
    let alive = true;
    getHistories(token)
      .then((list) => {
        if (alive) setHistories(list);
      })
      .catch((err) => {
        if (alive && !handleUnauthorized(err)) {
          setError(err.message || "Impossible de charger les discussions.");
        }
      })
      .finally(() => {
        if (alive) setHistoriesLoaded(true);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  useEffect(() => {
    setEditingId(null);
    setEditingText("");
    setError("");

    if (!selectedId) {
      setMessages([]);
      setLoadingMessages(false);
      return undefined;
    }

    let alive = true;
    setLoadingMessages(true);
    getMessages(token, selectedId)
      .then((list) => {
        if (alive) setMessages(mergeRetrieval(list));
      })
      .catch((err) => {
        if (alive && !handleUnauthorized(err)) {
          setError(err.message || "Impossible de charger la discussion.");
        }
      })
      .finally(() => {
        if (alive) setLoadingMessages(false);
      });

    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, token]);

  // A history id that does not belong to the user must not stay in the URL.
  useEffect(() => {
    if (!historiesLoaded || !selectedId) return;
    if (!histories.some((history) => history.id === selectedId)) {
      navigate("/chat", { replace: true });
    }
  }, [historiesLoaded, selectedId, histories, navigate]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: sending ? "auto" : "smooth",
      block: "end",
    });
  }, [messages, sending]);

  function autoResize(element) {
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 160)}px`;
  }

  function resetTextarea() {
    if (textareaRef.current) textareaRef.current.style.height = "auto";
  }

  async function handleSend(explicitText) {
    const text = (explicitText ?? input).trim();
    if (!text || sending) return;

    streamAbortRef.current?.abort();
    const controller = new AbortController();
    streamAbortRef.current = controller;

    setInput("");
    resetTextarea();
    setError("");
    setSending(true);
    setSidebarOpen(false);

    const promptHistory = messages
      .slice(-10)
      .map(({ sender, message }) => ({ sender, message }));

    const optimistic = {
      id: `tmp-${Date.now()}`,
      id_history: selectedId,
      date_creation: new Date().toISOString(),
      message: text,
      sender: "human",
      citation: null,
    };
    const streamId = `stream-${Date.now()}`;
    const placeholder = {
      id: streamId,
      id_history: selectedId,
      date_creation: new Date().toISOString(),
      message: "",
      sender: "ai",
      citation: null,
      retrieval: [],
      streaming: true,
    };
    setMessages((previous) => [...previous, optimistic, placeholder]);

    let started = null;
    let errorEvent = null;
    let done = null;

    try {
      const outcome = await askAssistantStream(
        token,
        text,
        promptHistory,
        8,
        selectedId,
        {
          signal: controller.signal,
          onEvent: (event) => {
            if (event.type === "start") {
              started = event;
              // Swap the temporary human message for the saved one immediately.
              setMessages((previous) =>
                previous.map((item) =>
                  item.id === optimistic.id && event.user_message
                    ? event.user_message
                    : item,
                ),
              );
            } else if (event.type === "token" && event.delta) {
              setMessages((previous) =>
                previous.map((item) =>
                  item.id === streamId
                    ? { ...item, message: item.message + event.delta }
                    : item,
                ),
              );
            } else if (event.type === "error") {
              errorEvent = event;
              setError(event.message || "La génération a été interrompue.");
            }
          },
        },
      );
      done = outcome.done;
      errorEvent = outcome.error ?? errorEvent;
    } catch (err) {
      if (err?.name === "AbortError") {
        setMessages((previous) =>
          previous.filter(
            (item) => item.id !== optimistic.id && item.id !== streamId,
          ),
        );
        setSending(false);
        return;
      }
      if (handleUnauthorized(err)) {
        setSending(false);
        return;
      }
      // Streaming unavailable (old backend / buffering proxy): use /chat.
      try {
        const result = await askAssistant(
          token,
          text,
          promptHistory,
          8,
          selectedId,
        );
        done = {
          history_id: result.history_id,
          user_message: result.user_message,
          answer_message: result.answer_message,
          results: result.results ?? [],
        };
      } catch (fallbackError) {
        if (handleUnauthorized(fallbackError)) {
          setSending(false);
          return;
        }
        setError(
          fallbackError.message || err.message || "La génération a échoué.",
        );
      }
    }

    // The server saved an interrupted answer: show it instead of dropping it.
    if (!done && errorEvent?.answer_message) {
      done = {
        history_id: errorEvent.history_id ?? started?.history_id,
        user_message: started?.user_message ?? null,
        answer_message: errorEvent.answer_message,
        results: [],
      };
    }
    if (!done && !errorEvent) {
      setError("La génération a été interrompue. Réessayez.");
    }

    if (done) {
      const results = done.results ?? [];
      const answer = done.answer_message
        ? { ...done.answer_message, retrieval: results }
        : null;
      if (answer?.id) retrievalCache.current.set(answer.id, results);

      try {
        const freshHistories = await getHistories(token);
        setHistories(freshHistories);
      } catch {
        // The answer is already visible; history refresh is non-blocking.
      }

      if (done.history_id && done.history_id !== selectedId) {
        navigate(`/chat/${done.history_id}`, { replace: true });
      }

      setMessages((previous) => {
        const cleaned = previous.filter(
          (item) =>
            item.id !== optimistic.id &&
            item.id !== streamId &&
            item.id !== done.user_message?.id,
        );
        return [
          ...cleaned,
          ...(done.user_message ? [done.user_message] : []),
          ...(answer ? [answer] : []),
        ];
      });
    } else {
      setMessages((previous) =>
        previous.filter(
          (item) => item.id !== optimistic.id && item.id !== streamId,
        ),
      );
    }

    setSending(false);
  }

  function handleKeyDown(event) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSend();
    }
  }

  function handleSelectHistory(historyId) {
    setSidebarOpen(false);
    navigate(`/chat/${historyId}`);
  }

  function handleNewChat() {
    setSidebarOpen(false);
    navigate("/chat");
  }

  function openRename(history) {
    setRenameTarget(history);
    setRenameValue(history.titre);
  }

  async function saveRename() {
    const titre = renameValue.trim();
    if (!renameTarget || !titre) return;
    try {
      const updated = await renameHistory(token, renameTarget.id, titre);
      setHistories((previous) =>
        previous.map((history) =>
          history.id === updated.id ? updated : history,
        ),
      );
      setRenameTarget(null);
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || "Le renommage a échoué.");
      }
    }
  }

  async function handleDeleteHistory(history) {
    if (!window.confirm(`Supprimer « ${history.titre} » ?`)) return;
    try {
      await deleteHistory(token, history.id);
      setHistories((previous) =>
        previous.filter((item) => item.id !== history.id),
      );
      if (history.id === selectedId) navigate("/chat");
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || "La suppression a échoué.");
      }
    }
  }

  function startEditing(message) {
    setEditingId(message.id);
    setEditingText(message.message);
  }

  function cancelEditing() {
    setEditingId(null);
    setEditingText("");
  }

  async function saveEdit() {
    const text = editingText.trim();
    if (!text || !editingId) return;
    try {
      const list = await updateMessage(token, editingId, text);
      setMessages(mergeRetrieval(list));
      setEditingId(null);
      setEditingText("");
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || "La modification a échoué.");
      }
    }
  }

  async function handleDeleteMessage(messageId) {
    if (!window.confirm("Supprimer ce message et les messages suivants ?"))
      return;
    try {
      await deleteMessage(token, messageId);
      const list = await getMessages(token, selectedId);
      setMessages(mergeRetrieval(list));
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || "La suppression a échoué.");
      }
    }
  }

  function renderSidebarHistories() {
    if (!historiesLoaded) {
      return (
        <div className="flex items-center gap-2 px-2 py-3 text-[11px] text-slate-400">
          <Spinner className="h-3 w-3" /> Chargement…
        </div>
      );
    }
    if (histories.length === 0) {
      return (
        <p className="px-2 py-3 text-[11px] leading-relaxed text-slate-400">
          Aucune discussion pour le moment. Posez votre première question pour
          en créer une.
        </p>
      );
    }
    return (
      <div className="space-y-0.5">
        {histories.map((history) => {
          const active = history.id === selectedId;
          return (
            <div
              key={history.id}
              className={`group relative flex items-center rounded-md transition ${
                active ? "bg-indigo-50" : "hover:bg-slate-100"
              }`}
            >
              <button
                type="button"
                onClick={() => handleSelectHistory(history.id)}
                className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-1.5 text-left"
              >
                <MessageSquare
                  className={`h-3.5 w-3.5 shrink-0 ${
                    active ? "text-indigo-600" : "text-slate-400"
                  }`}
                />
                <span className="min-w-0 flex-1">
                  <span
                    className={`block truncate text-xs font-medium ${
                      active ? "text-indigo-700" : "text-slate-700"
                    }`}
                  >
                    {history.titre}
                  </span>
                  <span className="block text-[10px] text-slate-400">
                    {formatRelative(history.creation_date)}
                  </span>
                </span>
              </button>
              <span className="absolute right-1 top-1/2 flex -translate-y-1/2 items-center rounded-md bg-white pl-1 opacity-0 shadow-sm ring-1 ring-slate-200/60 transition focus-within:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100">
                <button
                  type="button"
                  onClick={() => openRename(history)}
                  aria-label={`Renommer ${history.titre}`}
                  className="rounded p-1 text-slate-400 transition hover:bg-slate-50 hover:text-indigo-600"
                >
                  <Pencil className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  onClick={() => handleDeleteHistory(history)}
                  aria-label={`Supprimer ${history.titre}`}
                  className="rounded p-1 text-slate-400 transition hover:bg-red-50 hover:text-red-500"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </span>
            </div>
          );
        })}
      </div>
    );
  }

  function renderMessage(message) {
    const isHuman = message.sender === "human";
    const isEditing = editingId === message.id;

    return (
      <div
        key={message.id}
        className={`group flex items-start gap-2 ${isHuman ? "justify-end" : ""}`}
      >
        {!isHuman && (
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-50 ring-1 ring-indigo-100">
            <img
              src="/ensam-mark.png"
              alt=""
              className="h-4 w-auto object-contain"
            />
          </span>
        )}

        <div
          className={`min-w-0 space-y-2 ${
            isHuman ? "flex max-w-[85%] flex-col items-end" : "max-w-2xl"
          }`}
        >
          <div
            className={`w-full rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
              isHuman
                ? "bg-indigo-100/70 text-slate-800"
                : "bg-white text-slate-800 shadow-sm ring-1 ring-slate-200/80"
            }`}
          >
            {isEditing ? (
              <div className="space-y-2">
                <textarea
                  autoFocus
                  rows={3}
                  value={editingText}
                  onChange={(event) => setEditingText(event.target.value)}
                  className="w-full resize-none rounded-lg border border-indigo-200 bg-white px-2.5 py-2 text-xs outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
                <p className="text-[10px] text-amber-600">
                  Modifier ce message supprime tous les messages suivants.
                </p>
                <div className="flex justify-end gap-2">
                  <GhostButton className="h-7 px-2" onClick={cancelEditing}>
                    Annuler
                  </GhostButton>
                  <button
                    type="button"
                    onClick={saveEdit}
                    className="flex h-7 items-center gap-1 rounded-lg bg-indigo-600 px-2.5 text-[11px] font-semibold text-white transition hover:bg-indigo-700"
                  >
                    <Check className="h-3 w-3" /> Enregistrer
                  </button>
                </div>
              </div>
            ) : isHuman ? (
              <p className="whitespace-pre-wrap break-words">
                {message.message}
              </p>
            ) : (
              <div className="chat-markdown break-words">
                {message.streaming && !message.message ? (
                  <span className="inline-flex items-center gap-1 py-1">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-slate-400" />
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-slate-400 [animation-delay:150ms]" />
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-slate-400 [animation-delay:300ms]" />
                  </span>
                ) : (
                  <ReactMarkdown
                    remarkPlugins={[remarkMath]}
                    rehypePlugins={[
                      [rehypeKatex, { throwOnError: false, strict: false }],
                    ]}
                  >
                    {normalizeMath(message.message)}
                  </ReactMarkdown>
                )}
              </div>
            )}
          </div>

          {!isHuman && <CitationCard citation={message.citation} />}
          {!isHuman && message.retrieval?.length > 0 && (
            <SourceGrid results={message.retrieval} onSelect={setSelectedChunk} />
          )}

          <div
            className={`flex items-center gap-2 text-[10px] text-slate-400 ${
              isHuman ? "justify-end" : ""
            }`}
          >
            <span>{formatTime(message.date_creation)}</span>
            {isHuman && !isEditing && (
              <span className="flex items-center gap-1 opacity-0 transition group-hover:opacity-100">
                <button
                  type="button"
                  onClick={() => startEditing(message)}
                  aria-label="Modifier le message"
                  className="rounded p-0.5 text-slate-400 hover:text-indigo-600"
                >
                  <Pencil className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  onClick={() => handleDeleteMessage(message.id)}
                  aria-label="Supprimer le message"
                  className="rounded p-0.5 text-slate-400 hover:text-red-500"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </span>
            )}
          </div>
        </div>

        {isHuman && <Avatar name={user.name} />}
      </div>
    );
  }

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 text-xs text-slate-800">
      <Sidebar
        user={user}
        onLogout={logout}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      >
        <button
          type="button"
          onClick={handleNewChat}
          className="mt-1 flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 py-2 text-xs font-semibold text-white shadow-sm shadow-indigo-600/20 transition hover:bg-indigo-700"
        >
          <Plus className="h-3.5 w-3.5" /> Nouvelle discussion
        </button>

        <p className="mb-1.5 mt-5 flex items-center gap-1.5 px-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
          <History className="h-3 w-3" /> Historiques
        </p>
        {renderSidebarHistories()}
      </Sidebar>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Ouvrir les discussions"
              className="rounded-md p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <h1 className="truncate text-[13px] font-semibold text-slate-900">
                  {selectedHistory
                    ? selectedHistory.titre
                    : "Nouvelle discussion"}
                </h1>
                {selectedHistory && (
                  <button
                    type="button"
                    onClick={() => openRename(selectedHistory)}
                    aria-label="Renommer la discussion"
                    className="rounded p-0.5 text-slate-400 transition hover:text-slate-700"
                  >
                    <Pencil className="h-3 w-3" />
                  </button>
                )}
              </div>
              <p className="mt-0.5 text-[10px] text-slate-500">
                {selectedHistory
                  ? `${messages.length} message${messages.length > 1 ? "s" : ""} · ${formatRelative(
                      selectedHistory.creation_date,
                    )}`
                  : "Posez votre première question"}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={isAdmin ? () => navigate("/admin") : undefined}
            aria-disabled={!isAdmin}
            title={
              isAdmin
                ? "Ouvrir le tableau de bord"
                : "Accès réservé aux administrateurs"
            }
            className={`flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium transition ${
              isAdmin
                ? "text-slate-700 hover:bg-slate-50"
                : "cursor-not-allowed text-slate-400 opacity-70"
            }`}
          >
            <LayoutDashboard className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Tableau de bord</span>
            {!isAdmin && <Lock className="h-3 w-3" />}
          </button>
        </header>

        {error && (
          <div className="px-4 pt-3 sm:px-6">
            <Banner message={error} onClose={() => setError("")} />
          </div>
        )}

        <div className="flex-1 overflow-y-auto px-4 py-5 sm:px-6">
          {loadingMessages ? (
            <div className="flex h-full flex-col items-center justify-center gap-2 text-[11px] text-slate-500">
              <Spinner className="h-5 w-5 text-indigo-600" />
              Chargement de la discussion…
            </div>
          ) : messages.length === 0 ? (
            <Welcome onAsk={handleSend} />
          ) : (
            <div className="mx-auto max-w-3xl space-y-5">
              {messages.map(renderMessage)}

              {sending && !messages.some((message) => message.streaming) && (
                <div className="flex items-start gap-2">
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-50 ring-1 ring-indigo-100">
                    <img
                      src="/ensam-mark.png"
                      alt=""
                      className="h-4 w-auto object-contain"
                    />
                  </span>
                  <div className="rounded-xl bg-white px-4 py-3 shadow-sm ring-1 ring-slate-200/80">
                    <span
                      className="flex items-center gap-1"
                      aria-label="L'assistant rédige"
                    >
                      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.3s]" />
                      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.15s]" />
                      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400" />
                    </span>
                  </div>
                </div>
              )}
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <div className="border-t border-slate-200 bg-white px-4 py-3 sm:px-6">
          <div className="mx-auto max-w-3xl">
            <div className="flex items-end gap-2 rounded-xl border border-slate-200 bg-slate-50 py-1.5 pl-2.5 pr-1.5 transition focus-within:border-indigo-500 focus-within:bg-white focus-within:ring-2 focus-within:ring-indigo-500/20">
              <button
                type="button"
                disabled
                title="Les pièces jointes ne sont pas encore disponibles"
                aria-label="Joindre un fichier"
                className="mb-1 text-slate-300"
              >
                <Paperclip className="h-3.5 w-3.5" />
              </button>
              <textarea
                ref={textareaRef}
                rows={1}
                value={input}
                placeholder={
                  selectedHistory
                    ? "Posez une question sur cette discussion…"
                    : "Posez une question sur les mémoires de l'université…"
                }
                onChange={(event) => {
                  setInput(event.target.value);
                  autoResize(event.target);
                }}
                onKeyDown={handleKeyDown}
                className="max-h-40 min-w-0 flex-1 resize-none bg-transparent py-1 text-xs leading-relaxed text-slate-800 outline-none placeholder:text-slate-400"
              />
              <button
                type="button"
                onClick={() => handleSend()}
                disabled={!input.trim() || sending}
                aria-label="Envoyer le message"
                className="mb-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white transition hover:bg-indigo-700 disabled:opacity-40"
              >
                {sending ? (
                  <Spinner className="h-3.5 w-3.5" />
                ) : (
                  <Send className="h-3.5 w-3.5" />
                )}
              </button>
            </div>
            <p className="mt-1.5 text-right text-[10px] text-slate-400">
              Entrée pour envoyer · Maj + Entrée pour un retour à la ligne
            </p>
          </div>
        </div>
      </main>

      {/* Right panel for retrieved chunk detail */}
      <div
        className={`flex-shrink-0 overflow-y-auto border-l border-slate-200 bg-white transition-all duration-300 ease-out ${
          selectedChunk ? 'w-96 opacity-100' : 'w-0 overflow-hidden opacity-0'
        }`}
      >
        {selectedChunk && (
          <div className="p-3">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-xs font-semibold text-slate-900">Passage</h3>
              <button
                onClick={() => setSelectedChunk(null)}
                aria-label="Fermer"
                className="rounded p-0.5 text-slate-400 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {selectedChunk.metadata?.title && (
              <p className="flex items-center gap-1.5 text-[11px] font-medium text-slate-800">
                <FileText className="h-3.5 w-3.5 shrink-0 text-red-500" />
                <span className="truncate">{selectedChunk.metadata.title}</span>
              </p>
            )}
            {selectedChunk.metadata?.page && (
              <p className="mt-1 text-[10px] text-slate-500">
                Page {selectedChunk.metadata.page}
              </p>
            )}

            <div className="mt-3 max-h-[60vh] overflow-y-auto rounded-lg bg-slate-50 p-3 font-mono text-[11px] leading-6 text-slate-700 whitespace-pre-wrap break-words">
              {selectedChunk.text}
            </div>
          </div>
        )}
      </div>

      {renameTarget && (
        <Modal
          title="Renommer la discussion"
          subtitle="Choisissez un titre clair pour retrouver cet échange."
          onClose={() => setRenameTarget(null)}
          footer={
            <>
              <GhostButton onClick={() => setRenameTarget(null)}>
                Annuler
              </GhostButton>
              <button
                type="button"
                onClick={saveRename}
                disabled={!renameValue.trim()}
                className="flex h-8 items-center justify-center rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
              >
                Enregistrer
              </button>
            </>
          }
        >
          <input
            autoFocus
            value={renameValue}
            onChange={(event) => setRenameValue(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                saveRename();
              }
            }}
            className={inputClass}
            placeholder="Titre de la discussion"
          />
        </Modal>
      )}
    </div>
  );
}
