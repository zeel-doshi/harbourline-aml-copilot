import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { api, ApiError, groups } from "./api";
import type { Identity, Role, Session } from "./api";
import { Brand, Badge, ErrorMessage } from "./components";
import { CaseQueue, EvidenceWorkspace, PackLibrary } from "./cases";
import { Configuration, Management, Oversight, Telemetry } from "./operations";
import { Investigation } from "./investigation";
import "./styles.css";

const nav: Record<Role, [string, string, string][]> = {
  l1: [["overview", "◉", "My overview"], ["queue", "▤", "Assigned alerts"], ["packs", "▣", "Evidence packs"], ["history", "◴", "My review history"], ["guidelines", "◇", "AI usage guidelines"]],
  l2: [["queue", "↳", "L2 handover"]],
  qa: [["queue", "✓", "Quality & audit"]],
  owner: [["usage", "◈", "AI operations"], ["config", "▣", "Configurations"], ["assistant", "◇", "Owner Copilot"]],
  cco: [["metrics", "▥", "Bank oversight"], ["config", "◇", "Configuration decisions"], ["queue", "▤", "Entitled case replay"]],
  partner: [["metrics", "▥", "Team oversight"]],
  risk: [["config", "◎", "Model risk & evaluation"]],
  security: [["controls", "▣", "Security controls"]],
  privacy: [["controls", "◉", "Privacy evidence"]],
};

function Login({ onLogin, startupError }: { onLogin: (user: Session) => void; startupError: string }) {
  const [busy, setBusy] = useState<Identity | "password" | null>(null);
  const [error, setError] = useState("");
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    let active = true;
    api<{ demo_enabled: boolean }>("/auth/config").then((config) => {
      if (active) setDemo(config.demo_enabled);
    }).catch(() => { if (active) setDemo(false); });
    return () => { active = false; };
  }, []);
  async function signIn(method: Identity | "password", path: string, body: object) {
    setBusy(method);
    setError("");
    try { onLogin(await api<Session>(path, { body })); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(null); }
  }
  function submitPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void signIn("password", "/auth/login", {
      username: fields.get("username"),
      password: fields.get("password"),
    });
  }

  return <div className="login">
    <header className="login-header"><Brand /><Badge tone="purple">Synthetic demo</Badge></header>
    <main className="login-main">
      <section className="login-primary">
        <div className="login-intro">
          <div className="eyebrow cyan-text"><i className="signal" /> FINANCIAL CRIME OPERATIONS</div>
          <h1>Sign in to Harbourline</h1>
          <p>Enter your credentials to open your assigned AML workspace.</p>
        </div>
        <form className="form-stack panel padded login-form" method="post" onSubmit={submitPassword}>
          <label htmlFor="username">Username
            <input id="username" name="username" autoComplete="username" spellCheck={false} maxLength={64} required />
          </label>
          <label htmlFor="password">Password
            <input id="password" name="password" type="password" autoComplete="current-password" maxLength={128} required />
          </label>
          <button className="primary full" disabled={busy !== null}>{busy === "password" ? "Signing in…" : "Sign in"}</button>
        </form>
      </section>
      <ErrorMessage message={error || startupError} />
      {demo && <section className="quick-demo" aria-labelledby="quick-demo-title">
        <h2 id="quick-demo-title">Quick Demo Login</h2>
        <div className="role-groups">
          {groups.map((group) => <section key={group.label} className="role-group">
            <h3>{group.label}</h3>
            {group.identities.map(([id, label, description, icon]) => <button key={id} className="role-button panel"
              onClick={() => void signIn(id, "/auth/demo", { identity: id })} disabled={busy !== null}>
              <span className="role-icon" aria-hidden="true">{icon}</span>
              <span><strong>{label}</strong><small>{busy === id ? "Signing in…" : description}</small></span>
              <span className="role-arrow" aria-hidden="true">↗</span>
            </button>)}
          </section>)}
        </div>
      </section>}
      <div className="login-footer"><span><i className="signal" /> Local session</span><span>Synthetic data · Simulated decisions</span></div>
    </main>
  </div>;
}

function Dashboard({ user, onLogout }: { user: Session; onLogout: () => void }) {
  const [page, setPage] = useState(nav[user.role_code][0][0]);
  const [activeAlert, setActiveAlert] = useState<string | null>(null);
  const [activePack, setActivePack] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [signingOut, setSigningOut] = useState(false);

  function navigate(next: string) {
    setActiveAlert(null);
    setActivePack(null);
    setPage(next);
    window.scrollTo(0, 0);
  }

  function openAlert(id: string, pack?: string) {
    setActiveAlert(id);
    setActivePack(pack ?? null);
    window.scrollTo(0, 0);
  }

  async function signOut() {
    setSigningOut(true);
    try { await api("/auth/logout", { csrf: user.csrf }); onLogout(); }
    catch (err) {
      if (err instanceof ApiError && err.status === 401) onLogout();
      else setError((err as Error).message);
    } finally { setSigningOut(false); }
  }

  const initials = user.name.split(" ").map((part) => part[0]).join("");
  return <div className="shell">
    <aside className="rail">
      <Brand />
      <div className="rail-context"><Badge tone="purple">⬡ Synthetic environment</Badge></div>
      <nav aria-label="Workspace">
        <div className="eyebrow">Workspace</div>
        {nav[user.role_code].map(([id, glyph, label]) => <button className={`nav-row ${id === page ? "selected" : ""}`} key={id} onClick={() => navigate(id)}
          aria-current={id === page ? "page" : undefined}><span aria-hidden="true">{glyph}</span>{label}</button>)}
      </nav>
      <div className="rail-footer"><span className="avatar">{initials}</span><div><strong>{user.name}</strong><small>{user.role}{user.role_code === "l1" && ` · ${user.team === "south" ? "South" : "North"}`}</small></div></div>
    </aside>
    <div className="workbench">
      <header className="topbar">
        <div className="topbar-left"><Badge tone="amber">▣ Restricted · AML Compliance</Badge></div>
        <div className="topbar-right">
          {(user.role_code === "l1" || user.id === "owner") && <Badge tone={user.ai_mode === "mock" || user.assistant_provider ? "mint" : "neutral"}>
            {user.ai_mode === "mock" ? "Mock AI" : user.assistant_provider ? `${user.assistant_provider} live` : "AI off"}
          </Badge>}
          <button className="secondary" onClick={() => void signOut()} disabled={signingOut}>{signingOut ? "Signing out…" : "Sign out"}</button></div>
      </header>
      <main className="workspace">
        <ErrorMessage message={error} />
        {activeAlert ? <EvidenceWorkspace key={activeAlert + (activePack ?? "")} user={user} alert={activeAlert}
            initialPack={activePack} onBack={() => navigate(page)} /> :
          page === "usage" ? <Telemetry /> :
          page === "assistant" ? <Investigation user={user} /> :
          page === "config" ? <Configuration user={user} /> :
          page === "metrics" ? <Management user={user} /> :
          page === "controls" ? <Oversight user={user} /> :
          page === "packs" ? <PackLibrary onOpen={openAlert} /> :
          <CaseQueue key={page} user={user} page={page} onOpen={openAlert} />}

      </main>
    </div>
  </div>;
}

function App() {
  const [directLogin] = useState(() => window.location.pathname === "/login");
  const [user, setUser] = useState<Session | null | undefined>(() => directLogin ? null : undefined);
  const [error, setError] = useState("");
  useEffect(() => {
    if (directLogin) return;
    api<Session>("/me").then(setUser).catch((err) => {
      if (!(err instanceof ApiError && err.status === 401)) setError((err as Error).message);
      setUser(null);
    });
  }, [directLogin]);
  if (user === undefined) return <div className="loading-screen"><Brand /><p role="status">Restoring session…</p></div>;
  if (!user) return <Login startupError={error} onLogin={(next) => {
    window.history.replaceState(null, "", "/");
    setUser(next);
    setError("");
  }} />;
  return <Dashboard user={user} onLogout={() => {
    window.history.replaceState(null, "", "/login");
    setUser(null);
  }} />;
}

createRoot(document.getElementById("root")!).render(<App />);
