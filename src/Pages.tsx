import { useState } from "react";
import { dateLabel, duration, type Result, type SessionSummary } from "./types";
import { MD } from "./ui";
import { ProviderSettings } from "./ProviderSettings";

export function Home({
  onCreate,
}: {
  onCreate: (topic: string, description: string) => Promise<void>;
}) {
  const [topic, setTopic] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit() {
    if (!topic.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      await onCreate(topic.trim(), description.trim());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="home-page">
      <form
        className="topic-form"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <h1>New topic</h1>
        <label className="sr-only" htmlFor="topic">
          Topic
        </label>
        <input
          id="topic"
          placeholder="Topic"
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
          autoFocus
          maxLength={160}
          required
          disabled={busy}
        />
        <details className="topic-context">
          <summary>
            Context <span className="muted">(optional)</span>
          </summary>
          <label className="sr-only" htmlFor="description">
            Context
          </label>
          <textarea
            id="description"
            rows={3}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            maxLength={2500}
            disabled={busy}
          />
        </details>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={!topic.trim() || busy}>
          {busy ? "Creating…" : "Create"}
        </button>
      </form>
    </div>
  );
}

export function GeneralSettings({
  style,
  onStyle,
  onProviderSaved,
}: {
  style: string;
  onStyle: (style: string) => void;
  onProviderSaved: () => Promise<void>;
}) {
  return (
    <div className="settings-section">
      <label className="setting-row">
        <span>Teaching style</span>
        <select value={style} onChange={(e) => onStyle(e.target.value)}>
          {["Guided", "Simple", "In depth"].map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      </label>
      <ProviderSettings onSaved={onProviderSaved} />
      <details className="settings-details">
        <summary>Storage</summary>
        <p>
          Sessions: data/morrow.db. Preferences: this browser. A configured AI
          provider receives your topic, notes, and conversation context.
        </p>
      </details>
    </div>
  );
}

export function SavedTopics({
  sessions,
  activeId,
  onOpen,
  onExport,
  onDelete,
}: {
  sessions: SessionSummary[];
  activeId?: string;
  onOpen: (id: string) => void;
  onExport: (session: SessionSummary) => Promise<void>;
  onDelete: (session: SessionSummary) => Promise<void>;
}) {
  const [search, setSearch] = useState("");
  const [deleting, setDeleting] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
      setDeleting(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const matches = sessions.filter((session) =>
    session.topic.toLowerCase().includes(search.toLowerCase()),
  );
  return (
    <div className="saved-topics">
      <input
        type="search"
        aria-label="Search saved topics"
        placeholder="Search"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="saved-topic-list">
        {matches.length ? (
          matches.map((session) => (
            <div className="saved-topic" key={session.id}>
              <button
                className="saved-topic-name"
                aria-current={session.id === activeId ? "page" : undefined}
                onClick={() => onOpen(session.id)}
              >
                {session.topic}
              </button>
              <button
                className="text-button"
                onClick={() => run(() => onExport(session))}
                disabled={busy || !!session.active_assessment}
              >
                Export
              </button>
              <button
                className="text-button"
                onClick={() =>
                  setDeleting(deleting === session.id ? null : session.id)
                }
                disabled={busy}
              >
                Delete
              </button>
              {deleting === session.id && (
                <div className="delete-confirm">
                  <span>Delete this topic and its data?</span>
                  <button
                    className="secondary"
                    disabled={busy}
                    onClick={() => setDeleting(null)}
                  >
                    Cancel
                  </button>
                  <button
                    className="danger"
                    disabled={busy}
                    onClick={() => run(() => onDelete(session))}
                  >
                    Delete
                  </button>
                </div>
              )}
            </div>
          ))
        ) : (
          <p className="muted empty-label">No topics</p>
        )}
      </div>
    </div>
  );
}

export function Progress({
  sessions,
  onResult,
}: {
  sessions: SessionSummary[];
  onResult: (id: string, result: Result) => void;
}) {
  const results = sessions
    .flatMap((session) =>
      session.assessments.map((result) => ({ session, result })),
    )
    .sort((a, b) => b.result.completed_at.localeCompare(a.result.completed_at));
  const answered = sessions.reduce((sum, s) => sum + s.answered, 0);
  const correct = sessions.reduce((sum, s) => sum + s.correct, 0);
  const independent = sessions.reduce(
    (sum, s) => sum + s.answered - s.assisted,
    0,
  );
  const dimensions = [
    "Factual knowledge",
    "Conceptual understanding",
    "Practical application",
    "Independent reasoning",
  ];
  return (
    <div className="progress-settings">
      <dl className="metrics">
        <div>
          <dt>Study time</dt>
          <dd>
            {duration(sessions.reduce((sum, s) => sum + s.studied_seconds, 0))}
          </dd>
        </div>
        <div>
          <dt>Practice accuracy</dt>
          <dd>
            {answered ? `${Math.round((correct / answered) * 100)}%` : "—"}
          </dd>
        </div>
        <div>
          <dt>Independent answers</dt>
          <dd>{independent}</dd>
        </div>
        <div>
          <dt>Assessments</dt>
          <dd>{results.length}</dd>
        </div>
      </dl>
      {!!results.length && (
        <>
          <h3>Assessments</h3>
          <div className="result-list">
            {results.map(({ session, result }) => (
              <button
                key={result.id}
                onClick={() => onResult(session.id, result)}
              >
                <span>{session.topic}</span>
                <span className="muted">{dateLabel(result.completed_at)}</span>
                <strong>{result.score}%</strong>
              </button>
            ))}
          </div>
          <details className="settings-details">
            <summary>Dimensions</summary>
            <dl>
              {dimensions.map((dimension) => {
                const questions = results
                  .flatMap(({ result }) => result.questions)
                  .filter((q) => q.dimension === dimension);
                return (
                  <div className="setting-row" key={dimension}>
                    <dt>{dimension}</dt>
                    <dd>
                      {questions.length
                        ? `${Math.round((questions.filter((q) => q.is_correct).length / questions.length) * 100)}%`
                        : "—"}
                    </dd>
                  </div>
                );
              })}
            </dl>
          </details>
        </>
      )}
    </div>
  );
}

export function Results({
  result,
  topic,
  onBack,
}: {
  result: Result;
  topic: string;
  onBack: () => void;
}) {
  return (
    <div className="results-page">
      <div className="result-header">
        <h1>{topic}</h1>
        <span>
          {result.score}% · {result.classification}
        </span>
      </div>
      <div className="results-columns">
        <section>
          <h2>Strengths</h2>
          <ul>
            {result.strengths.length ? (
              result.strengths.map((value) => <li key={value}>{value}</li>)
            ) : (
              <li>—</li>
            )}
          </ul>
        </section>
        <section>
          <h2>Review</h2>
          <ul>
            {result.weaknesses.length ? (
              result.weaknesses.map((value) => <li key={value}>{value}</li>)
            ) : (
              <li>—</li>
            )}
          </ul>
        </section>
      </div>
      <section className="result-questions">
        <h2>Answers</h2>
        {result.questions.map((question, index) => (
          <details key={question.id}>
            <summary>
              <span
                className={
                  question.is_correct ? "correct-text" : "incorrect-text"
                }
              >
                {question.is_correct ? "✓" : "×"}
              </span>
              <span>
                {index + 1}. {question.prompt}
              </span>
            </summary>
            <div className="result-question-detail">
              <p>Your answer: {question.options[question.selected]}</p>
              {!question.is_correct && (
                <p>Correct answer: {question.options[question.correct!]}</p>
              )}
              <MD>{question.explanation || ""}</MD>
            </div>
          </details>
        ))}
      </section>
      <details className="settings-details">
        <summary>Assessment evidence</summary>
        <p>{result.confidence_note}</p>
        <p>
          {duration(result.duration_seconds)} · {dateLabel(result.completed_at)}{" "}
          · {result.confidence} confidence
        </p>
      </details>
      <button className="secondary" onClick={onBack}>
        Return to topic
      </button>
    </div>
  );
}
