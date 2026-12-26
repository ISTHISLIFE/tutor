import { useEffect, useState, type ReactNode } from "react";
import { api, setAccountId } from "./types";

type Account = { id: string; email: string };
type Config = { enabled: boolean; providers: string[] };

export function AccountGate({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<Config>();
  const [account, setAccount] = useState<Account | null>(null);
  const [ready, setReady] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const config = await api<Config>("/auth/config");
        if (!live) return;
        setConfig(config);
        if (config.enabled) {
          const result = await api<{ account: Account }>("/auth/session").catch(() => null);
          if (!live) return;
          if (result) { setAccountId(result.account.id); setAccount(result.account); }
        }
        setReady(true);
      } catch (error) { if (live) setMessage((error as Error).message); }
    })();
    const expired = () => { setAccountId(null); setAccount(null); setMessage("Your session expired. Sign in again to continue."); };
    window.addEventListener("tutor-sign-in-required", expired);
    return () => { live = false; window.removeEventListener("tutor-sign-in-required", expired); };
  }, []);

  async function change(body: Record<string, string>) {
    setBusy(true); setMessage("");
    try {
      const result = await api<{ account: Account | null; url?: string; confirmationRequired?: boolean }>("/auth/change", "POST", body);
      if (result.url) { window.location.assign(result.url); return; }
      if (result.confirmationRequired) { setMessage("Check your email to confirm your account, then sign in."); return; }
      setAccountId(result.account?.id || null); setAccount(result.account);
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  if (!ready) return <main className="account-page"><p role="status">{message || "Opening your account…"}</p>{message && <button onClick={() => location.reload()}>Retry</button>}</main>;
  if (!config?.enabled) return children;
  if (account) return <><div className="account-bar"><span>{account.email}</span><button className="text-button" disabled={busy} onClick={() => change({ action: "sign-out" })}>Sign out</button>{message && <span role="alert">{message}</span>}</div>{children}</>;
  return <main className="account-page"><section className="account-panel">
    <h1>Your learning, saved</h1><p>Sign in to keep your lessons and progress across devices. Use the same account as your roadmap.</p>
    {window.top !== window.self && <p><a href={location.href} target="_blank" rel="noreferrer">Open tutor in a new tab to sign in</a>, then reopen it from your roadmap.</p>}
    <div className="setting-actions">{["google", "github"].map(provider => <button className="secondary" key={provider} disabled={busy || !config.providers.includes(provider)} onClick={() => change({ action: "oauth", provider, session: new URLSearchParams(location.search).get("session") || "" })}>Continue with {provider === "google" ? "Google" : "GitHub"}</button>)}</div>
    {config.providers.length < 2 && <p className="muted">Social sign-in is available once configured by the site owner. You can use email below.</p>}
    <form onSubmit={event => { event.preventDefault(); const data = new FormData(event.currentTarget); const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") || "sign-in"; change({ action, email: String(data.get("email")).trim(), password: String(data.get("password")) }); }}>
      <label>Email or username<input type="text" name="email" required maxLength={254} autoComplete="username" /></label>
      <label>Password<input type="password" name="password" required maxLength={256} autoComplete="current-password" /></label>
      <div className="setting-actions"><button className="primary" value="sign-in" disabled={busy}>Sign in</button><button className="secondary" value="sign-up" disabled={busy}>Create account</button></div>
    </form><p role="status">{busy ? "Please wait…" : message}</p>
  </section></main>;
}
