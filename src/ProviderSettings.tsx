import { useEffect, useState } from "react";
import { api, type ProviderConfig } from "./types";

const presets = {
  openai: {
    label: "OpenAI",
    api_base: "https://api.openai.com/v1",
    model: "gpt-4.1-mini",
    local: false,
  },
  openrouter: {
    label: "OpenRouter",
    api_base: "https://openrouter.ai/api/v1",
    model: "openai/gpt-4.1-mini",
    local: false,
  },
  ollama: {
    label: "Ollama (local)",
    api_base: "http://127.0.0.1:11434/v1",
    model: "",
    local: true,
  },
  custom: {
    label: "Custom (OpenAI-compatible)",
    api_base: "",
    model: "",
    local: false,
  },
};
const normalize = (value: string) =>
  value
    .trim()
    .replace(/\/+$/, "")
    .replace(/\/chat\/completions$/, "");

export function ProviderSettings({
  onSaved,
}: {
  onSaved: () => Promise<void>;
}) {
  const [saved, setSaved] = useState<ProviderConfig | null>(null);
  const [provider, setProvider] =
    useState<ProviderConfig["provider"]>("openai");
  const [base, setBase] = useState(presets.openai.api_base);
  const [model, setModel] = useState(presets.openai.model);
  const [protocol, setProtocol] = useState<"chat" | "responses">("chat");
  const [key, setKey] = useState("");
  const [local, setLocal] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [clearKey, setClearKey] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [models, setModels] = useState<{ id: string; name: string }[]>([]);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsLoaded, setModelsLoaded] = useState(false);
  const [modelsError, setModelsError] = useState("");
  const [manualModel, setManualModel] = useState(false);
  const [modelsRefresh, setModelsRefresh] = useState(0);
  const hasSavedKey =
    !!saved?.has_api_key &&
    !clearKey &&
    normalize(base) === normalize(saved.api_base);
  const canLoadModels =
    /^https?:\/\/\S+/.test(base.trim()) &&
    (local || hasSavedKey || !!key.trim());

  function apply(config: ProviderConfig) {
    setSaved(config);
    setProvider(config.provider);
    setProtocol(config.protocol || "chat");
    setBase(config.api_base);
    setModel(config.model);
    setLocal(config.local_provider);
    setEnabled(config.enabled);
    setKey("");
    setClearKey(false);
    setShowKey(false);
  }
  useEffect(() => {
    let live = true;
    api<ProviderConfig>("/provider")
      .then((config) => {
        if (live) apply(config);
      })
      .catch((e) => {
        if (live) {
          setLoadFailed(true);
          setError(e.message);
        }
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    setModels([]);
    setModelsError("");
    setModelsLoaded(false);
    setModelsLoading(false);
    if (loading || loadFailed || saved?.read_only || !canLoadModels) return;
    let live = true;
    const controller = new AbortController();
    // Wait for typing to pause and ignore responses from superseded credentials.
    const timer = window.setTimeout(async () => {
      setModelsLoading(true);
      try {
        const result = await api<{ models: { id: string; name: string }[] }>(
          "/provider/models",
          "POST",
          {
            provider,
            api_base: base.trim(),
            api_key: key.trim() || undefined,
            local_provider: local,
            enabled,
            clear_api_key: clearKey,
          },
          controller.signal,
        );
        if (live) {
          setModels(result.models);
          setModelsLoaded(true);
        }
      } catch (e) {
        if (live) setModelsError((e as Error).message);
      } finally {
        if (live) setModelsLoading(false);
      }
    }, 700);
    return () => {
      live = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [
    provider,
    base,
    key,
    local,
    clearKey,
    hasSavedKey,
    loading,
    loadFailed,
    canLoadModels,
    modelsRefresh,
  ]);
  function edited() {
    setMessage("");
    setError("");
  }
  function chooseProvider(value: ProviderConfig["provider"]) {
    const preset = presets[value];
    setProvider(value);
    setProtocol("chat");
    setBase(preset.api_base);
    setModel(preset.model);
    setLocal(preset.local);
    setKey("");
    setClearKey(false);
    setShowKey(false);
    setManualModel(false);
    edited();
  }
  function draft() {
    return {
      provider,
      api_base: base.trim(),
      model: model.trim(),
      protocol,
      api_key: key.trim() || undefined,
      local_provider: local,
      enabled,
      clear_api_key: clearKey,
    };
  }
  async function save() {
    if (busy || loading || loadFailed) return;
    setBusy("save");
    edited();
    try {
      const config = await api<ProviderConfig>("/provider", "PUT", draft());
      apply(config);
      await onSaved();
      setMessage(
        config.configured ? "Saved. AI is enabled." : "Saved. AI is disabled.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function test() {
    if (busy || loading || loadFailed) return;
    setBusy("test");
    edited();
    try {
      await api("/provider/test", "POST", draft());
      setMessage("Connection verified. Save to apply these settings.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  if (saved?.read_only) return (
    <section className="provider-form"><h3>AI provider</h3>
      <p>{saved.configured ? "AI is connected." : "AI is not configured."} {saved.model}</p>
      <p>API settings are managed in this project's Vercel Environment Variables and persist across deployments. Redeploy after changing them.</p>
    </section>
  );
  return (
    <form
      className="provider-form"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <h3>AI provider</h3>
      {loading ? (
        <p className="settings-message" role="status">
          Loading…
        </p>
      ) : (
        <fieldset disabled={!!busy || loadFailed}>
          <label className="setting-row">
            <span>Enable AI</span>
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => {
                setEnabled(event.target.checked);
                edited();
              }}
            />
          </label>
          <label className="provider-field">
            <span>Provider</span>
            <select
              value={provider}
              onChange={(event) =>
                chooseProvider(event.target.value as ProviderConfig["provider"])
              }
            >
              {Object.entries(presets).map(([value, preset]) => (
                <option key={value} value={value}>
                  {preset.label}
                </option>
              ))}
            </select>
          </label>
          <label className="provider-field">
            <span>Base URL</span>
            <input
              type="url"
              value={base}
              onChange={(event) => {
                setBase(event.target.value);
                edited();
              }}
              placeholder="https://api.example.com/v1"
              maxLength={1000}
              required
            />
          </label>
          <label className="provider-field">
            <span>API format</span>
            <select value={protocol} onChange={(event) => {
              setProtocol(event.target.value as "chat" | "responses");
              edited();
            }}>
              <option value="chat">Chat Completions</option>
              <option value="responses">Responses</option>
            </select>
          </label>
          <div className="provider-field">
            <label htmlFor="provider-api-key">API key</label>
            <div className="key-input">
              <input
                id="provider-api-key"
                type={showKey ? "text" : "password"}
                value={key}
                onChange={(event) => {
                  setKey(event.target.value);
                  edited();
                }}
                placeholder={
                  hasSavedKey
                    ? "Saved — leave blank to keep"
                    : local
                      ? "Optional"
                      : "API key"
                }
                autoComplete="new-password"
                spellCheck={false}
                maxLength={4096}
                required={enabled && !local && !hasSavedKey}
              />
              <button
                type="button"
                className="text-button"
                onClick={() => setShowKey((value) => !value)}
                disabled={!key}
              >
                {showKey ? "Hide" : "Show"}
              </button>
            </div>
            {hasSavedKey && (
              <button
                type="button"
                className="text-button remove-key"
                onClick={() => {
                  setKey("");
                  setClearKey(true);
                  setEnabled(false);
                  edited();
                }}
              >
                Remove saved key
              </button>
            )}
          </div>
          <label className="setting-row">
            <span>No API key required (local provider)</span>
            <input
              type="checkbox"
              checked={local}
              onChange={(event) => {
                setLocal(event.target.checked);
                edited();
              }}
            />
          </label>
          <div className="provider-field">
            <div className="model-label">
              <label htmlFor="provider-model">Model</label>
              <div>
                <button
                  type="button"
                  className="text-button"
                  disabled={!canLoadModels || modelsLoading}
                  onClick={() => setModelsRefresh((value) => value + 1)}
                >
                  Refresh
                </button>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => setManualModel((value) => !value)}
                >
                  {manualModel ? "Choose from list" : "Enter ID"}
                </button>
              </div>
            </div>
            {manualModel ? (
              <input
                id="provider-model"
                value={model}
                onChange={(event) => {
                  setModel(event.target.value);
                  edited();
                }}
                placeholder="Model ID"
                maxLength={200}
                required
              />
            ) : (
              <select
                id="provider-model"
                value={model}
                disabled={modelsLoading || !models.length}
                required
                onChange={(event) => {
                  setModel(event.target.value);
                  edited();
                }}
              >
                <option value="" disabled>
                  {modelsLoading ? "Loading models…" : "Select a model"}
                </option>
                {model && !models.some((item) => item.id === model) && (
                  <option value={model}>{model} (current)</option>
                )}
                {models.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name === item.id
                      ? item.id
                      : `${item.name} — ${item.id}`}
                  </option>
                ))}
              </select>
            )}
            {modelsLoading && (
              <span className="model-notice" role="status">
                Loading models…
              </span>
            )}
            {!canLoadModels && (
              <span className="model-notice">
                Enter an API key or select a local provider to load models.
              </span>
            )}
            {modelsLoaded && !models.length && (
              <span className="model-notice" role="status">
                No models returned. You can enter a model ID.
              </span>
            )}
            {modelsError && (
              <span className="model-error" role="alert">
                {modelsError}
              </span>
            )}
          </div>
          <p className="provider-note">
            Shared with connected roadmap apps and saved across sign-out and server restarts. Leave blank to keep an existing key.
          </p>
          <div className="setting-actions">
            <button
              className="primary"
              type="submit"
              disabled={
                !base.trim() ||
                !model.trim() ||
                (enabled && !local && !hasSavedKey && !key.trim())
              }
            >
              {busy === "save" ? "Saving…" : "Save"}
            </button>
            <button
              className="secondary"
              type="button"
              onClick={test}
              disabled={
                !enabled ||
                !base.trim() ||
                !model.trim() ||
                (!local && !hasSavedKey && !key.trim())
              }
            >
              {busy === "test" ? "Testing…" : "Test connection"}
            </button>
          </div>
        </fieldset>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {message && (
        <p className="settings-message" role="status">
          {message}
        </p>
      )}
    </form>
  );
}
