import { useCallback, useEffect, useRef, useState } from "react";
import { GeneralSettings, Home, Progress, Results, SavedTopics } from "./Pages";
import { Workspace } from "./Workspace";
import { Modal, Spinner } from "./ui";
import { LearningProgress } from "./LearningProgress";
import {
  api,
  type Page,
  type Result,
  type Route,
  type Session,
  type SessionSummary,
  type Status,
} from "./types";

type SettingsTab = "Topic" | "Topics" | "Progress" | "General";
function readRoute(): Route {
  const params = new URLSearchParams(window.location.search);
  const id = params.get("session") || undefined;
  const page = params.get("view") as Page;
  return {
    page: [
      "home",
      "library",
      "progress",
      "settings",
      "workspace",
      "results",
    ].includes(page)
      ? page
      : id
        ? "workspace"
        : "home",
    id,
  };
}

export default function App() {
  const [route, setRoute] = useState<Route>(readRoute);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [error, setError] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(() =>
    ["settings", "library", "progress"].includes(readRoute().page),
  );
  const [settingsTab, setSettingsTab] = useState<SettingsTab>(() =>
    readRoute().page === "progress"
      ? "Progress"
      : readRoute().page === "library"
        ? "Topics"
        : "General",
  );
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [settingsError, setSettingsError] = useState("");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [fullNotes, setFullNotes] = useState(false);
  const [collapsedNotes, setCollapsedNotes] = useState(false);
  const [layoutVersion, setLayoutVersion] = useState(0);
  const [style, setStyle] = useState(
    () => localStorage.getItem("morrow-style") || "Guided",
  );
  const [selectedResult, setSelectedResult] = useState<{
    sid: string;
    result: Result;
  } | null>(null);
  const latestRoute = useRef(route);
  latestRoute.current = route;
  const activeSession = session?.id === route.id ? session : null;
  const currentResult =
    selectedResult && selectedResult.sid === route.id
      ? selectedResult.result
      : activeSession?.assessments.at(-1);
  const reportError = useCallback((message: string) => setError(message), []);

  function navigate(page: Page, id?: string) {
    const params = new URLSearchParams();
    if (page !== "home") params.set("view", page);
    if (id) params.set("session", id);
    window.history.pushState(
      {},
      "",
      `${window.location.pathname}${params.size ? "?" + params : ""}`,
    );
    setRoute({ page, id });
    setSettingsOpen(false);
    setError("");
    document.querySelector(".main-content")?.scrollTo(0, 0);
  }
  function updateSession(next: Session) {
    setSession(next);
    setSessions((previous) =>
      [...previous.filter((item) => item.id !== next.id), next].sort((a, b) =>
        b.updated_at.localeCompare(a.updated_at),
      ),
    );
  }
  function openSession(id: string) {
    setSelectedResult(null);
    navigate("workspace", id);
  }
  function showResult(sid: string, result: Result) {
    setSelectedResult({ sid, result });
    navigate("results", sid);
  }
  function closeSettings() {
    setSettingsOpen(false);
    if (["settings", "library", "progress"].includes(route.page))
      navigate(route.id ? "workspace" : "home", route.id);
  }
  function openSettings() {
    setSettingsTab(activeSession ? "Topic" : "General");
    setSettingsError("");
    setConfirmCancel(false);
    setSettingsOpen(true);
    api<SessionSummary[]>("/sessions")
      .then(setSessions)
      .catch((e) => setSettingsError(e.message));
  }

  useEffect(() => {
    let live = true;
    Promise.all([api<SessionSummary[]>("/sessions"), api<Status>("/status")])
      .then(([items, connection]) => {
        if (live) {
          setSessions(items);
          setStatus(connection);
        }
      })
      .catch((e) => {
        if (live) reportError(e.message);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    const pop = () => {
      const next = readRoute();
      setRoute(next);
      setSettingsOpen(["settings", "library", "progress"].includes(next.page));
      setSettingsTab(
        next.page === "progress"
          ? "Progress"
          : next.page === "library"
            ? "Topics"
            : "General",
      );
    };
    const keys = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key === "k") {
        event.preventDefault();
        setSettingsTab("Topics");
        setSettingsOpen(true);
      }
    };
    window.addEventListener("popstate", pop);
    window.addEventListener("keydown", keys);
    return () => {
      live = false;
      window.removeEventListener("popstate", pop);
      window.removeEventListener("keydown", keys);
    };
  }, [reportError]);

  useEffect(() => {
    if (!route.id) return;
    let live = true;
    setSessionLoading(true);
    api<Session>(`/sessions/${route.id}`)
      .then((next) => {
        if (live) setSession(next);
      })
      .catch((e) => {
        if (live) reportError(e.message);
      })
      .finally(() => {
        if (live) setSessionLoading(false);
      });
    return () => {
      live = false;
    };
  }, [route.id, reportError]);

  useEffect(() => {
    if (!route.id || route.page !== "workspace") return;
    let last = Date.now();
    const timer = window.setInterval(() => {
      const elapsed = Math.min(60, Math.round((Date.now() - last) / 1000));
      last = Date.now();
      if (
        document.visibilityState !== "visible" ||
        latestRoute.current.page !== "workspace" ||
        elapsed < 1
      )
        return;
      api<{ studied_seconds: number }>(
        `/sessions/${route.id}/heartbeat`,
        "POST",
        { seconds: elapsed },
      )
        .then((data) =>
          setSessions((items) =>
            items.map((item) =>
              item.id === route.id
                ? { ...item, studied_seconds: data.studied_seconds }
                : item,
            ),
          ),
        )
        .catch(() => {});
    }, 30000);
    const visibility = () => {
      last = Date.now();
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [route.id, route.page]);

  async function create(topic: string, description: string) {
    const next = await api<Session>("/sessions", "POST", {
      topic,
      description,
    });
    updateSession(next);
    setFullNotes(false);
    navigate("workspace", next.id);
  }
  async function remove(item: SessionSummary) {
    await api(`/sessions/${item.id}`, "DELETE");
    setSessions((items) => items.filter((s) => s.id !== item.id));
    if (route.id === item.id) {
      setSession(null);
      navigate("home");
    }
  }
  function download(content: string, filename: string, type: string) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
  }
  async function exportSession(item: SessionSummary) {
    const data = await api(`/sessions/${item.id}/export`);
    download(
      JSON.stringify(data, null, 2),
      `${item.topic.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.json`,
      "application/json",
    );
  }
  function exportNotes() {
    if (!activeSession || activeSession.active_assessment) return;
    download(
      `# ${activeSession.topic}\n\n${activeSession.sections.map((section) => `## ${section.title}\n\n${section.content}`).join("\n\n")}`,
      `${activeSession.topic.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.md`,
      "text/markdown",
    );
  }
  async function runSetting(action: () => Promise<void>) {
    if (settingsBusy) return;
    setSettingsBusy(true);
    setSettingsError("");
    try {
      await action();
    } catch (e) {
      setSettingsError((e as Error).message);
    } finally {
      setSettingsBusy(false);
    }
  }
  async function startAssessment() {
    if (!activeSession) return;
    const next = await api<Session>(
      `/sessions/${activeSession.id}/assessments`,
      "POST",
    );
    updateSession(next);
    navigate("workspace", next.id);
  }
  async function cancelAssessment() {
    if (!activeSession?.active_assessment) return;
    await api(
      `/sessions/${activeSession.id}/assessments/${activeSession.active_assessment.id}`,
      "DELETE",
    );
    updateSession(await api<Session>(`/sessions/${activeSession.id}`));
    setConfirmCancel(false);
    closeSettings();
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="app-nav">
        <button onClick={() => navigate("home")}>Home</button>
        <button onClick={openSettings}>Settings</button>
        {activeSession && ["workspace", "results"].includes(route.page) && (
          <LearningProgress
            key={activeSession.id}
            sessionId={activeSession.id}
            initial={activeSession.progress}
            connected={!!activeSession.integration}
          />
        )}
      </header>
      <main
        id="main"
        className={`main-content ${route.page === "workspace" ? "workspace-content" : ""}`}
      >
        {loading ? (
          <Spinner />
        ) : route.page === "home" ||
          ["settings", "library", "progress"].includes(route.page) ? (
          <Home onCreate={create} />
        ) : sessionLoading ? (
          <Spinner />
        ) : activeSession ? (
          route.page === "results" && currentResult ? (
            <Results
              result={currentResult}
              topic={activeSession.topic}
              onBack={() => navigate("workspace", activeSession.id)}
            />
          ) : (
            <Workspace
              key={activeSession.id}
              session={activeSession}
              onSession={updateSession}
              onError={reportError}
              onResult={(result) => showResult(activeSession.id, result)}
              style={style}
              fullNotes={fullNotes}
              collapsedNotes={collapsedNotes}
              layoutVersion={layoutVersion}
            />
          )
        ) : (
          <div className="empty-state">
            <button className="secondary" onClick={() => navigate("home")}>
              New topic
            </button>
          </div>
        )}
      </main>
      {error && (
        <div className="error-toast" role="alert">
          <p>{error}</p>
          <button
            className="icon-button"
            aria-label="Dismiss error"
            onClick={() => setError("")}
          >
            ×
          </button>
        </div>
      )}
      {settingsOpen && (
        <Modal title="Settings" onClose={closeSettings}>
          <nav className="settings-tabs" aria-label="Settings sections">
            {(["Topic", "Topics", "Progress", "General"] as SettingsTab[])
              .filter((tab) => tab !== "Topic" || activeSession)
              .map((tab) => (
                <button
                  key={tab}
                  aria-pressed={settingsTab === tab}
                  onClick={() => {
                    setSettingsTab(tab);
                    setSettingsError("");
                  }}
                >
                  {tab}
                </button>
              ))}
          </nav>
          {settingsTab === "Topic" && activeSession ? (
            <div className="topic-settings">
              <h3>{activeSession.topic}</h3>
              <dl>
                <div className="setting-row">
                  <dt>Difficulty</dt>
                  <dd>{activeSession.difficulty}</dd>
                </div>
                <div className="setting-row">
                  <dt>Content</dt>
                  <dd>
                    {activeSession.source === "sample"
                      ? "Sample lesson"
                      : "AI generated"}
                  </dd>
                </div>
              </dl>
              <div className="setting-actions">
                {activeSession.active_assessment ? (
                  <>
                    <button className="secondary" onClick={closeSettings}>
                      Resume assessment
                    </button>
                    <button
                      className="text-button"
                      onClick={() => setConfirmCancel(true)}
                    >
                      End assessment
                    </button>
                  </>
                ) : activeSession.assessments.length ? (
                  <button
                    className="secondary"
                    onClick={() =>
                      showResult(
                        activeSession.id,
                        activeSession.assessments.at(-1)!,
                      )
                    }
                  >
                    Assessment results
                  </button>
                ) : (
                  <button
                    className="secondary"
                    disabled={settingsBusy}
                    onClick={() => runSetting(startAssessment)}
                  >
                    {settingsBusy ? "Loading…" : "Start assessment"}
                  </button>
                )}
              </div>
              {!activeSession.active_assessment &&
                !activeSession.assessments.length && (
                  <small className="muted assessment-note">
                    Notes and tutor are unavailable during assessment.
                  </small>
                )}
              {confirmCancel && activeSession.active_assessment && (
                <div className="delete-confirm">
                  <span>Discard assessment answers?</span>
                  <button
                    className="secondary"
                    disabled={settingsBusy}
                    onClick={() => setConfirmCancel(false)}
                  >
                    Cancel
                  </button>
                  <button
                    className="danger"
                    disabled={settingsBusy}
                    onClick={() => runSetting(cancelAssessment)}
                  >
                    Discard
                  </button>
                </div>
              )}
              <details className="settings-details">
                <summary>Layout</summary>
                <label className="setting-row">
                  <span>Notes only</span>
                  <input
                    type="checkbox"
                    checked={fullNotes}
                    onChange={(event) => setFullNotes(event.target.checked)}
                  />
                </label>
                <label className="setting-row">
                  <span>Collapse note sections</span>
                  <input
                    type="checkbox"
                    checked={collapsedNotes}
                    onChange={(event) =>
                      setCollapsedNotes(event.target.checked)
                    }
                  />
                </label>
                <button
                  className="secondary"
                  onClick={() => {
                    setFullNotes(false);
                    setCollapsedNotes(false);
                    setLayoutVersion((value) => value + 1);
                  }}
                >
                  Reset layout
                </button>
              </details>
              {!activeSession.active_assessment && (
                <>
                  <details className="settings-details">
                    <summary>Learning goals</summary>
                    <ul>
                      {activeSession.objectives.map((goal) => (
                        <li key={goal}>{goal}</li>
                      ))}
                    </ul>
                    <h4>Prerequisites</h4>
                    <ul>
                      {activeSession.prerequisites.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </details>
                  <div className="setting-actions">
                    <button
                      className="secondary"
                      disabled={settingsBusy}
                      onClick={() =>
                        runSetting(() => exportSession(activeSession))
                      }
                    >
                      Export session
                    </button>
                    <button className="secondary" onClick={exportNotes}>
                      Export notes
                    </button>
                  </div>
                </>
              )}
            </div>
          ) : settingsTab === "Topics" ? (
            <SavedTopics
              sessions={sessions}
              activeId={route.id}
              onOpen={openSession}
              onExport={exportSession}
              onDelete={remove}
            />
          ) : settingsTab === "Progress" ? (
            <Progress sessions={sessions} onResult={showResult} />
          ) : (
            <GeneralSettings
              style={style}
              onProviderSaved={async () => {
                setStatus(await api<Status>("/status"));
              }}
              onStyle={(value) => {
                setStyle(value);
                localStorage.setItem("morrow-style", value);
              }}
            />
          )}
          {settingsError && (
            <p className="form-error" role="alert">
              {settingsError}
            </p>
          )}
        </Modal>
      )}
    </div>
  );
}
