import { useEffect, useRef, useState, type CSSProperties } from "react";
import { api, type Session, type Result } from "./types";
import { MD } from "./ui";

type Props = {
  session: Session;
  onSession: (session: Session) => void;
  onError: (message: string) => void;
  onResult: (result: Result) => void;
  style: string;
  fullNotes: boolean;
  collapsedNotes: boolean;
  layoutVersion: number;
};

export function Workspace({
  session,
  onSession,
  onError,
  onResult,
  style,
  fullNotes,
  collapsedNotes,
  layoutVersion,
}: Props) {
  const [index, setIndex] = useState(0);
  const [selection, setSelection] = useState<number | null>(null);
  const [busy, setBusy] = useState("");
  const [chat, setChat] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [split, setSplit] = useState(50);
  const [vertical, setVertical] = useState(54);
  const layoutRef = useRef<HTMLDivElement>(null);
  const chatEnd = useRef<HTMLDivElement>(null);
  const chatInput = useRef<HTMLTextAreaElement>(null);
  const stopDrag = useRef<(() => void) | null>(null);
  const question =
    session.questions[Math.min(index, session.questions.length - 1)];

  useEffect(() => {
    setSelection(null);
  }, [question?.id]);
  useEffect(() => {
    chatEnd.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [session.messages.length, busy]);
  useEffect(() => {
    setSplit(50);
    setVertical(54);
  }, [layoutVersion]);
  useEffect(
    () => () => {
      stopDrag.current?.();
    },
    [],
  );

  async function run(key: string, operation: () => Promise<void>) {
    if (busy) return;
    setBusy(key);
    try {
      await operation();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function mutate(path: string, body?: unknown, method = "POST") {
    const next = await api<Session>(
      `/sessions/${session.id}${path}`,
      method,
      body,
    );
    onSession(next);
    return next;
  }
  function next() {
    if (index < session.questions.length - 1) {
      setIndex(index + 1);
      return;
    }
    run("next", async () => {
      const next = await mutate("/questions", {});
      setIndex(next.questions.length - 1);
    });
  }
  function send() {
    if (!chat.trim()) return;
    run("chat", async () => {
      await mutate("/chat", { content: chat, question_index: index, style });
      setChat("");
    });
  }
  function discuss(content: string) {
    setChat(content);
    chatInput.current?.focus();
  }
  function resize(
    direction: "horizontal" | "vertical",
    event: React.PointerEvent,
  ) {
    event.preventDefault();
    stopDrag.current?.();
    const rect = layoutRef.current!.getBoundingClientRect();
    const move = (e: PointerEvent) => {
      if (direction === "horizontal")
        setSplit(
          Math.max(
            30,
            Math.min(70, ((e.clientX - rect.left) / rect.width) * 100),
          ),
        );
      else
        setVertical(
          Math.max(
            30,
            Math.min(70, ((e.clientY - rect.top) / rect.height) * 100),
          ),
        );
    };
    const stop = () => {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", stop);
      document.removeEventListener("pointercancel", stop);
      document.body.classList.remove("resizing");
      stopDrag.current = null;
    };
    stopDrag.current = stop;
    document.body.classList.add("resizing");
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", stop);
    document.addEventListener("pointercancel", stop);
  }

  if (session.active_assessment)
    return (
      <Assessment
        session={session}
        onSession={onSession}
        onError={onError}
        onResult={onResult}
      />
    );
  return (
    <div className="workspace-page">
      <div
        className={`learning-layout ${fullNotes ? "notes-expanded" : ""}`}
        ref={layoutRef}
        style={
          {
            "--left": split,
            "--right": 100 - split,
            "--top": vertical,
            "--bottom": 100 - vertical,
          } as CSSProperties
        }
      >
        {!fullNotes && (
          <>
            <div className="workspace-left">
              <section className="practice-pane panel" aria-label="Practice">
                <header className="panel-header">
                  <h2>Practice</h2>
                  <div className="question-nav">
                    <button
                      className="icon-button"
                      aria-label="Previous question"
                      disabled={index === 0 || !!busy}
                      onClick={() => setIndex(index - 1)}
                    >
                      ‹
                    </button>
                    <span>
                      {index + 1}/{session.questions.length}
                    </span>
                    <button
                      className="icon-button"
                      aria-label="Next question"
                      disabled={!!busy}
                      onClick={next}
                    >
                      ›
                    </button>
                  </div>
                </header>
                {question && (
                  <div className="practice-content">
                    <h3>{question.prompt}</h3>
                    <div className="answer-options">
                      {question.options.map((option, i) => {
                        const selected = question.answer
                          ? question.answer.option === i
                          : selection === i;
                        const correct =
                          (question.answer || question.solution_used) &&
                          question.correct === i;
                        const wrong =
                          question.answer &&
                          question.answer.option === i &&
                          !question.answer.correct;
                        return (
                          <button
                            key={i}
                            disabled={
                              !!question.answer ||
                              !!question.solution_used ||
                              !!busy
                            }
                            onClick={() => setSelection(i)}
                            className={`answer-option ${selected ? "selected" : ""} ${correct ? "is-correct" : ""} ${wrong ? "is-wrong" : ""}`}
                          >
                            <span>{String.fromCharCode(65 + i)}</span>
                            <span>{option}</span>
                          </button>
                        );
                      })}
                    </div>
                    {question.hint && (
                      <div className="hint-box">
                        <MD>{question.hint}</MD>
                      </div>
                    )}
                    {(question.answer || question.solution_used) && (
                      <div className="feedback-box">
                        <strong
                          className={
                            question.answer
                              ? question.answer.correct
                                ? "correct-text"
                                : "incorrect-text"
                              : ""
                          }
                        >
                          {question.answer
                            ? question.answer.correct
                              ? "Correct"
                              : "Incorrect"
                            : "Solution"}
                        </strong>
                        <MD>{question.explanation || ""}</MD>
                      </div>
                    )}
                    <div className="question-footer">
                      <div className="question-tools">
                        <button
                          className="text-button"
                          disabled={!!busy || question.hint_used}
                          onClick={() =>
                            run("hint", async () => {
                              await mutate(`/questions/${question.id}/hint`);
                            })
                          }
                        >
                          Hint
                        </button>
                        <button
                          className="text-button"
                          disabled={
                            !!busy ||
                            question.solution_used ||
                            !!question.answer
                          }
                          onClick={() =>
                            run("solution", async () => {
                              await mutate(
                                `/questions/${question.id}/solution`,
                              );
                            })
                          }
                        >
                          Solution
                        </button>
                        <button
                          className="text-button"
                          disabled={!!busy}
                          onClick={() =>
                            discuss(
                              `Walk me through this question: ${question.prompt}`,
                            )
                          }
                        >
                          Discuss
                        </button>
                      </div>
                      {question.answer || question.solution_used ? (
                        <button
                          className="primary"
                          disabled={!!busy}
                          onClick={next}
                        >
                          {busy === "next" ? "Loading…" : "Next"}
                        </button>
                      ) : (
                        <button
                          className="primary"
                          disabled={selection === null || !!busy}
                          onClick={() =>
                            run("answer", async () => {
                              await mutate(`/questions/${question.id}/answer`, {
                                option: selection,
                              });
                            })
                          }
                        >
                          {busy === "answer" ? "Checking…" : "Check"}
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </section>
              <div
                className="resize-row"
                role="separator"
                tabIndex={0}
                aria-label="Resize practice and tutor panels"
                aria-orientation="horizontal"
                aria-valuenow={vertical}
                aria-valuemin={30}
                aria-valuemax={70}
                onPointerDown={(event) => resize("vertical", event)}
                onKeyDown={(event) => {
                  if (["ArrowUp", "ArrowDown"].includes(event.key)) {
                    event.preventDefault();
                    setVertical((value) =>
                      Math.max(
                        30,
                        Math.min(
                          70,
                          value + (event.key === "ArrowUp" ? -2 : 2),
                        ),
                      ),
                    );
                  }
                }}
              />
              <section className="chat-pane panel" aria-label="Tutor">
                <header className="panel-header">
                  <h2>Tutor</h2>
                </header>
                <div
                  className="chat-messages"
                  role="log"
                  aria-label="Conversation"
                >
                  {!session.messages.length && (
                    <p className="muted">
                      Ask a question about {session.topic}, or use Discuss
                      beside a question or note to begin.
                    </p>
                  )}
                  {session.messages.map((message) => (
                    <div
                      className={`chat-message ${message.role}`}
                      aria-label={
                        message.role === "user"
                          ? "Your message"
                          : "Tutor message"
                      }
                      key={message.id}
                    >
                      <MD>{message.content}</MD>
                    </div>
                  ))}
                  {busy === "chat" && (
                    <div className="sending" role="status">
                      Sending…
                    </div>
                  )}
                  <div ref={chatEnd} />
                </div>
                <form
                  className="chat-composer"
                  onSubmit={(event) => {
                    event.preventDefault();
                    send();
                  }}
                >
                  <textarea
                    ref={chatInput}
                    rows={1}
                    value={chat}
                    onChange={(event) => setChat(event.target.value)}
                    placeholder="Message"
                    aria-label="Message your tutor"
                    maxLength={6000}
                    onKeyDown={(event) => {
                      if (
                        event.key === "Enter" &&
                        !event.shiftKey &&
                        !event.nativeEvent.isComposing
                      ) {
                        event.preventDefault();
                        send();
                      }
                    }}
                  />
                  <button
                    className="icon-button send-button"
                    disabled={!chat.trim() || !!busy}
                    aria-label="Send message"
                  >
                    ↑
                  </button>
                </form>
              </section>
            </div>
            <div
              className="resize-column"
              role="separator"
              tabIndex={0}
              aria-label="Resize practice and notes panels"
              aria-orientation="vertical"
              aria-valuenow={split}
              aria-valuemin={30}
              aria-valuemax={70}
              onPointerDown={(event) => resize("horizontal", event)}
              onKeyDown={(event) => {
                if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
                  event.preventDefault();
                  setSplit((value) =>
                    Math.max(
                      30,
                      Math.min(
                        70,
                        value + (event.key === "ArrowLeft" ? -2 : 2),
                      ),
                    ),
                  );
                }
              }}
            />
          </>
        )}
        <section className="notes-pane panel" aria-label="Notes">
          <header className="panel-header">
            <h2>Notes</h2>
          </header>
          <div className="notes-scroll">
            {session.sections.map((section) => (
              <details
                key={`${section.id}-${collapsedNotes}`}
                className="note-section"
                open={!collapsedNotes}
              >
                <summary>
                  <h3>{section.title}</h3>
                  <span aria-hidden="true">⌄</span>
                </summary>
                <div className="note-content">
                  {editing === section.id ? (
                    <>
                      <textarea
                        className="note-editor"
                        value={draft}
                        onChange={(event) => setDraft(event.target.value)}
                        aria-label={`Edit ${section.title}`}
                        maxLength={40000}
                      />
                      <div className="editor-actions">
                        <button
                          className="secondary"
                          onClick={() => setEditing(null)}
                        >
                          Cancel
                        </button>
                        <button
                          className="primary"
                          disabled={!!busy || !draft.trim()}
                          onClick={() =>
                            run("notes", async () => {
                              await mutate(
                                `/notes/${section.id}`,
                                { content: draft },
                                "PATCH",
                              );
                              setEditing(null);
                            })
                          }
                        >
                          Save
                        </button>
                      </div>
                    </>
                  ) : (
                    <>
                      <MD>{section.content}</MD>
                      <div className="note-actions">
                        <button
                          className="text-button"
                          onClick={() => {
                            setEditing(section.id);
                            setDraft(section.content);
                          }}
                        >
                          Edit
                        </button>
                        <button
                          className="text-button"
                          disabled={fullNotes}
                          onClick={() =>
                            discuss(
                              `Explain the note section: ${section.title}`,
                            )
                          }
                        >
                          Discuss
                        </button>
                      </div>
                    </>
                  )}
                </div>
              </details>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

function Assessment({
  session,
  onSession,
  onError,
  onResult,
}: Pick<Props, "session" | "onSession" | "onError" | "onResult">) {
  const active = session.active_assessment!;
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const question = active.questions[index];
  const count = Object.keys(active.answers).length;
  async function answer(option: number) {
    setBusy(true);
    try {
      onSession(
        await api<Session>(
          `/sessions/${session.id}/assessments/${active.id}/answers/${question.id}`,
          "PUT",
          { option },
        ),
      );
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function submit() {
    setBusy(true);
    try {
      const data = await api<{ session: Session; result: Result }>(
        `/sessions/${session.id}/assessments/${active.id}/submit`,
        "POST",
      );
      onSession(data.session);
      onResult(data.result);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="assessment-page">
      <section className="assessment-question panel">
        <header className="panel-header">
          <h1>Assessment</h1>
          <span className="muted">
            {count}/{active.questions.length}
          </span>
        </header>
        <div className="assessment-content">
          <h2>{question.prompt}</h2>
          <div className="answer-options">
            {question.options.map((option, i) => (
              <button
                className={`answer-option ${active.answers[question.id] === i ? "selected" : ""}`}
                key={i}
                disabled={busy}
                onClick={() => answer(i)}
              >
                <span>{String.fromCharCode(65 + i)}</span>
                <span>{option}</span>
              </button>
            ))}
          </div>
          <footer className="assessment-question-footer">
            <button
              className="secondary"
              disabled={index === 0 || busy}
              onClick={() => setIndex(index - 1)}
            >
              Previous
            </button>
            <div className="question-dots">
              {active.questions.map((item, i) => (
                <button
                  key={item.id}
                  aria-label={`Go to question ${i + 1}`}
                  aria-current={i === index ? "step" : undefined}
                  className={
                    active.answers[item.id] !== undefined ? "answered" : ""
                  }
                  disabled={busy}
                  onClick={() => setIndex(i)}
                >
                  {i + 1}
                </button>
              ))}
            </div>
            {index < active.questions.length - 1 ? (
              <button
                className="primary"
                disabled={busy}
                onClick={() => setIndex(index + 1)}
              >
                Next
              </button>
            ) : (
              <button
                className="primary"
                disabled={count !== active.questions.length || busy}
                onClick={submit}
              >
                {busy ? "Submitting…" : "Submit"}
              </button>
            )}
          </footer>
        </div>
      </section>
    </div>
  );
}
