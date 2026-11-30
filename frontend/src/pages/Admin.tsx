import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { LuExternalLink, LuPencil, LuTrash2, LuX } from "react-icons/lu";
import { Link, Navigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type {
  AdminParty,
  AdminStats,
  AdminUser,
  AdminUserPage,
  IntegrationCheck,
  PlexStatus,
  ServerSettingKey,
  ServerSettings,
  SettingValue,
} from "../types";

type Msg = { kind: "error" | "success"; text: string } | null;
type Section = "overview" | "people" | "parties" | "settings";

const SECTIONS: { id: Section; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "people", label: "People" },
  { id: "parties", label: "Parties" },
  { id: "settings", label: "Settings" },
];

function errText(err: unknown, fallback: string) {
  return err instanceof ApiError ? err.message : fallback;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
}

// Admins only: accounts, every party, server settings and high-level numbers.
export default function Admin() {
  const { user } = useAuth();
  const [section, setSection] = useState<Section>("overview");
  if (!user?.is_admin) return <Navigate to="/parties" replace />;
  return (
    <div className="page wide admin">
      <div className="page-head">
        <div>
          <div className="eyebrow">Projection booth</div>
          <h1 className="display">Admin</h1>
        </div>
        <div className="segmented" role="tablist" aria-label="Admin sections">
          {SECTIONS.map((s) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={section === s.id}
              className={section === s.id ? "active" : ""}
              onClick={() => setSection(s.id)}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>
      {section === "overview" && <Overview />}
      {section === "people" && <People />}
      {section === "parties" && <Parties />}
      {section === "settings" && <SettingsPanel />}
    </div>
  );
}

// ── Overview ──────────────────────────────────────────────────────────

function Stat({ label, value, note }: { label: string; value: number; note?: string }) {
  return (
    <div className="stat">
      <div className="stat-value">{value.toLocaleString()}</div>
      <div className="stat-label">{label}</div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  );
}

function Overview() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api
      .get<AdminStats>("/api/admin/stats")
      .then(setStats)
      .catch((err) => setError(errText(err, "Couldn't load the numbers")));
  }, []);
  if (error) return <div className="alert error">{error}</div>;
  if (!stats) return <div className="muted">Loading…</div>;
  return (
    <>
      <div className="stat-grid">
        <Stat
          label="People"
          value={stats.users}
          note={`${stats.new_users_30d} new in 30 days · ${stats.admins} admin${stats.admins === 1 ? "" : "s"}`}
        />
        <Stat label="Parties" value={stats.parties} note={`${stats.members} member seats`} />
        <Stat label="Watched" value={stats.watched} note={`${stats.ratings} scores`} />
        <Stat label="On the deck" value={stats.deck} note={`${stats.votes} upvotes`} />
        <Stat label="Syncs" value={stats.syncs} note={`${stats.syncs_30d} in 30 days`} />
        <Stat
          label="Guests now"
          value={stats.active_guests}
          note={`${stats.active_invites} live magic links`}
        />
        <Stat label="Placeholders" value={stats.placeholders} note="ranked for by leaders" />
        <Stat
          label="Accounts off"
          value={stats.users - stats.active_users}
          note={`${stats.api_keys} API keys`}
        />
      </div>
      <div className="card">
        <h2>Busiest parties</h2>
        {stats.top_parties.length === 0 ? (
          <p className="muted">Nobody has ranked anything yet.</p>
        ) : (
          <ol className="admin-list ranked">
            {stats.top_parties.map((p) => (
              <li key={p.id}>
                <Link to={`/p/${p.id}/rankings`}>{p.name}</Link>
                <span className="muted small top-meta">
                  {p.watched_count} watched · {p.member_count} people
                </span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </>
  );
}

// ── People ────────────────────────────────────────────────────────────

const PAGE = 50;

function People() {
  const { user: me } = useAuth();
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [page, setPage] = useState<AdminUserPage | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);

  const load = useCallback(
    (query: string) =>
      api
        .get<AdminUserPage>(`/api/admin/users?limit=${limit}&q=${encodeURIComponent(query)}`)
        .then(setPage)
        .catch((err) => setMsg({ kind: "error", text: errText(err, "Couldn't load people") })),
    [limit],
  );
  useEffect(() => {
    const t = window.setTimeout(() => void load(q), 200);
    return () => window.clearTimeout(t);
  }, [q, load]);

  const remove = async (u: AdminUser) => {
    if (
      !window.confirm(
        `Delete ${u.email}? Their spots in parties become placeholders that keep their scores.`,
      )
    )
      return;
    try {
      await api.del(`/api/admin/users/${u.id}`);
      setMsg({ kind: "success", text: `Deleted ${u.email}.` });
      void load(q);
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't delete") });
    }
  };

  return (
    <div className="card">
      <div className="row admin-toolbar">
        <input
          type="search"
          placeholder="Search by email or name"
          aria-label="Search people"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button type="button" className="btn" onClick={() => setAdding((a) => !a)}>
          {adding ? "Cancel" : "Add person"}
        </button>
      </div>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      {adding && (
        <UserForm
          onDone={(text) => {
            setAdding(false);
            setMsg({ kind: "success", text });
            void load(q);
          }}
        />
      )}
      {page && (
        <p className="muted small">
          {page.total} {page.total === 1 ? "account" : "accounts"}
        </p>
      )}
      <ul className="admin-list">
        {page?.items.map((u) => (
          <li key={u.id} className={u.is_active ? "" : "off"}>
            <div className="grow">
              <div className="admin-name">
                {u.display_name || u.email}
                {u.id === me?.id && <span className="muted"> (you)</span>}
              </div>
              <div className="muted small">
                {u.email} · {u.party_count} {u.party_count === 1 ? "party" : "parties"} · joined{" "}
                {formatDate(u.created_at)}
              </div>
              <div className="row badges">
                {u.is_admin && <span className="badge gold">Admin</span>}
                {u.admin_from_env && (
                  <span className="badge" title="ADMIN_EMAILS or COTERIE_ADMIN_EMAIL">
                    Admin by env
                  </span>
                )}
                {!u.is_active && <span className="badge">Turned off</span>}
              </div>
            </div>
            <button
              type="button"
              className="icon-btn"
              aria-label={editing === u.id ? "Close" : `Edit ${u.email}`}
              onClick={() => setEditing(editing === u.id ? null : u.id)}
            >
              {editing === u.id ? <LuX aria-hidden /> : <LuPencil aria-hidden />}
            </button>
            {u.id !== me?.id && (
              <button
                type="button"
                className="icon-btn"
                aria-label={`Delete ${u.email}`}
                onClick={() => void remove(u)}
              >
                <LuTrash2 aria-hidden />
              </button>
            )}
              {editing === u.id && (
                <UserForm
                  user={u}
                  self={u.id === me?.id}
                  onDone={(text) => {
                    setEditing(null);
                    setMsg({ kind: "success", text });
                    void load(q);
                  }}
                />
              )}
          </li>
        ))}
      </ul>
      {page && page.items.length < page.total && limit < 200 && (
        <button type="button" className="btn ghost" onClick={() => setLimit((l) => l + PAGE)}>
          Show more
        </button>
      )}
      {page && page.items.length < page.total && limit >= 200 && (
        <p className="muted small">Showing the newest 200; search to find others.</p>
      )}
    </div>
  );
}

// Create (no `user`) or edit an account.
function UserForm({
  user,
  self = false,
  onDone,
}: {
  user?: AdminUser;
  self?: boolean;
  onDone: (message: string) => void;
}) {
  const [email, setEmail] = useState(user?.email ?? "");
  const [name, setName] = useState(user?.display_name ?? "");
  const [password, setPassword] = useState("");
  const [isAdmin, setIsAdmin] = useState(user?.is_admin ?? false);
  const [active, setActive] = useState(user?.is_active ?? true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (user) {
        const body: Record<string, unknown> = {};
        if (email.trim().toLowerCase() !== user.email) body.email = email.trim();
        if (name !== user.display_name) body.display_name = name;
        if (password) body.password = password;
        if (isAdmin !== user.is_admin) body.is_admin = isAdmin;
        if (active !== user.is_active) body.is_active = active;
        await api.patch(`/api/admin/users/${user.id}`, body);
        onDone(`Saved ${email.trim()}.`);
      } else {
        await api.post("/api/admin/users", {
          email: email.trim(),
          password,
          display_name: name,
          is_admin: isAdmin,
        });
        onDone(`Created ${email.trim()}. Send them their password.`);
      }
    } catch (err) {
      setError(errText(err, "Couldn't save"));
    } finally {
      setBusy(false);
    }
  };

  const id = user?.id ?? "new";
  return (
    <form className="admin-form" onSubmit={submit}>
      {error && <div className="alert error">{error}</div>}
      <div className="grid-2">
        <div className="field">
          <label htmlFor={`u-email-${id}`}>Email</label>
          <input
            id={`u-email-${id}`}
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`u-name-${id}`}>Name</label>
          <input
            id={`u-name-${id}`}
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`u-pass-${id}`}>{user ? "New password" : "Password"}</label>
          <input
            id={`u-pass-${id}`}
            type="password"
            autoComplete="new-password"
            minLength={8}
            required={!user}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {user && <div className="help">Leave blank to keep it.</div>}
        </div>
        <div className="field">
          <label className="check">
            <input
              type="checkbox"
              checked={isAdmin}
              disabled={self || (user?.admin_from_env && user.is_admin)}
              onChange={(e) => setIsAdmin(e.target.checked)}
            />
            Admin
          </label>
          {user && (
            <label className="check">
              <input
                type="checkbox"
                checked={active}
                disabled={self}
                onChange={(e) => setActive(e.target.checked)}
              />
              Can sign in
            </label>
          )}
          {self && <div className="help">You can't demote or turn off yourself.</div>}
          {user?.admin_from_env && (
            <div className="help">
              An admin by the server's environment (ADMIN_EMAILS or COTERIE_ADMIN_EMAIL); change
              it there.
            </div>
          )}
        </div>
      </div>
      <button className="btn" disabled={busy}>
        {user ? "Save" : "Create account"}
      </button>
    </form>
  );
}

// ── Parties ───────────────────────────────────────────────────────────

function Parties() {
  const [q, setQ] = useState("");
  const [parties, setParties] = useState<AdminParty[] | null>(null);
  const [msg, setMsg] = useState<Msg>(null);

  const load = useCallback(
    (query: string) =>
      api
        .get<AdminParty[]>(`/api/admin/parties?q=${encodeURIComponent(query)}`)
        .then(setParties)
        .catch((err) => setMsg({ kind: "error", text: errText(err, "Couldn't load parties") })),
    [],
  );
  useEffect(() => {
    const t = window.setTimeout(() => void load(q), 200);
    return () => window.clearTimeout(t);
  }, [q, load]);

  const remove = async (p: AdminParty) => {
    if (!window.confirm(`Delete ${p.name} and everything in it? This can't be undone.`)) return;
    try {
      await api.del(`/api/parties/${p.id}`);
      setMsg({ kind: "success", text: `Deleted ${p.name}.` });
      void load(q);
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't delete") });
    }
  };

  return (
    <div className="card">
      <div className="row admin-toolbar">
        <input
          type="search"
          placeholder="Search parties"
          aria-label="Search parties"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <p className="muted small">
        Open any party to change its settings, people and links, even ones you aren't in.
      </p>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      {parties?.length === 0 && <p className="muted">No parties yet.</p>}
      <ul className="admin-list">
        {parties?.map((p) => (
          <li key={p.id}>
            <div className="grow">
              <div className="admin-name">{p.name}</div>
              <div className="muted small">
                {p.leader_name ? `Led by ${p.leader_name}` : "No leader"}
                {p.leader_email && ` (${p.leader_email})`} · {p.member_count} people ·{" "}
                {p.watched_count} watched · {p.deck_count} on the deck
                {p.plex_configured && " · Plex"}
              </div>
            </div>
            <Link
              className="icon-btn"
              to={`/p/${p.id}/settings`}
              aria-label={`Open ${p.name}`}
              title="Open"
            >
              <LuExternalLink aria-hidden />
            </Link>
            <button
              type="button"
              className="icon-btn"
              aria-label={`Delete ${p.name}`}
              onClick={() => void remove(p)}
            >
              <LuTrash2 aria-hidden />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ── Settings ──────────────────────────────────────────────────────────

function SourceBadge({ s }: { s: SettingValue }) {
  if (s.source === "dashboard") return <span className="badge gold">Set here</span>;
  if (s.source === "environment") return <span className="badge">From environment</span>;
  return <span className="badge">Not set</span>;
}

function envHint(s: SettingValue, format: (v: SettingValue["env_value"]) => string = String) {
  if (s.secret) return s.env_is_set ? "The environment has one." : "The environment has none.";
  return s.env_is_set ? `Environment: ${format(s.env_value)}` : "Not set in the environment.";
}

function SettingRow({
  label,
  s,
  onReset,
  hint,
  children,
}: {
  label: string;
  s: SettingValue;
  onReset: () => void;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="setting-row">
      <div className="row setting-head">
        <span className="setting-label">{label}</span>
        <SourceBadge s={s} />
        {s.source === "dashboard" && (
          <button type="button" className="btn ghost small" onClick={onReset}>
            Use environment
          </button>
        )}
      </div>
      {children}
      <div className="help">{hint ?? envHint(s)}</div>
    </div>
  );
}

function SecretInput({
  id,
  s,
  value,
  onChange,
  placeholder,
}: {
  id: string;
  s: SettingValue;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
}) {
  return (
    <input
      id={id}
      type="password"
      autoComplete="off"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={
        s.source === "dashboard"
          ? "Saved here (type to replace)"
          : s.source === "environment"
            ? "Using the environment's (type to override)"
            : placeholder
      }
    />
  );
}

function SettingsPanel() {
  const [settings, setSettings] = useState<ServerSettings | null>(null);
  const [draft, setDraft] = useState<Partial<Record<ServerSettingKey, string>>>({});
  const [msg, setMsg] = useState<Msg>(null);
  const [check, setCheck] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .get<ServerSettings>("/api/admin/settings")
      .then(setSettings)
      .catch((err) => setMsg({ kind: "error", text: errText(err, "Couldn't load settings") }));
  }, []);

  const patch = async (body: Partial<Record<ServerSettingKey, unknown>>, done: string) => {
    setMsg(null);
    setBusy(true);
    try {
      setSettings(await api.patch<ServerSettings>("/api/admin/settings", body));
      setDraft({});
      setMsg({ kind: "success", text: done });
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't save") });
    } finally {
      setBusy(false);
    }
  };

  if (!settings) return msg ? <div className={`alert ${msg.kind}`}>{msg.text}</div> : null;

  const field = (key: ServerSettingKey) =>
    draft[key] ?? (settings[key].secret ? "" : String(settings[key].value ?? ""));
  const set = (key: ServerSettingKey) => (v: string) => setDraft((d) => ({ ...d, [key]: v }));
  const reset = (key: ServerSettingKey) => () =>
    void patch({ [key]: null }, "Back to the environment's value.");

  const save = (e: FormEvent) => {
    e.preventDefault();
    const body: Partial<Record<ServerSettingKey, unknown>> = {};
    for (const [key, raw] of Object.entries(draft) as [ServerSettingKey, string][]) {
      if (key === "max_guest_link_hours") {
        const days = Number(raw);
        if (!raw || !Number.isFinite(days) || days <= 0) continue;
        body[key] = Math.max(1, Math.round(days * 24));
      } else if (raw.trim() || !settings[key].secret) {
        body[key] = raw.trim() || null;
      }
    }
    if (Object.keys(body).length === 0) return;
    void patch(body, "Saved. It applies right away.");
  };

  const testPlex = async () => {
    setCheck(null);
    try {
      const s = await api.post<PlexStatus>("/api/admin/settings/plex/test");
      setCheck(
        s.ok
          ? {
              kind: "success",
              text: `Connected to ${s.server_name}: ${s.libraries.join(", ") || "no movie or TV libraries"}`,
            }
          : { kind: "error", text: s.error ?? "Couldn't connect" },
      );
    } catch (err) {
      setCheck({ kind: "error", text: errText(err, "Couldn't test Plex") });
    }
  };
  const testTmdb = async () => {
    setCheck(null);
    try {
      const r = await api.post<IntegrationCheck>("/api/admin/settings/tmdb/test");
      setCheck({ kind: r.ok ? "success" : "error", text: r.detail });
    } catch (err) {
      setCheck({ kind: "error", text: errText(err, "Couldn't test TMDB") });
    }
  };

  const reg = settings.allow_registration;
  const hours = settings.max_guest_link_hours;
  const days = (h: unknown) => {
    const d = Number(h) / 24;
    return `${Number.isInteger(d) ? d : d.toFixed(1)} days`;
  };

  return (
    <form className="card admin-settings" onSubmit={save}>
      <p className="muted small">
        Values set here override the server's environment variables, on every replica, from the
        next request. "Use environment" drops the override.
        {settings.updated_by &&
          settings.updated_at &&
          ` Last changed by ${settings.updated_by} on ${formatDate(settings.updated_at)}.`}
      </p>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}

      <h2>Sign-up</h2>
      <SettingRow
        label="Registration"
        s={reg}
        onReset={reset("allow_registration")}
        hint={envHint(reg, (v) => (v ? "open" : "closed"))}
      >
        <div className="segmented" role="group" aria-label="Registration">
          {[true, false].map((on) => (
            <button
              key={String(on)}
              type="button"
              className={reg.value === on ? "active" : ""}
              disabled={busy}
              onClick={() =>
                reg.value !== on || reg.source !== "dashboard"
                  ? void patch(
                      { allow_registration: on },
                      on ? "Anyone can sign up now." : "Sign-up is closed. Add people here.",
                    )
                  : undefined
              }
            >
              {on ? "Open" : "Closed"}
            </button>
          ))}
        </div>
      </SettingRow>

      <h2>Guest links</h2>
      <SettingRow
        label="Longest a guest link lasts"
        s={hours}
        onReset={reset("max_guest_link_hours")}
        hint={envHint(hours, days)}
      >
        <div className="row nowrap guest-days">
          <input
            id="set-guest"
            type="number"
            min={0.5}
            max={365}
            step={0.5}
            aria-label="Days"
            value={draft.max_guest_link_hours ?? String(Number(hours.value) / 24)}
            onChange={(e) => set("max_guest_link_hours")(e.target.value)}
          />
          <span className="muted">days</span>
        </div>
      </SettingRow>

      <h2>TMDB</h2>
      <p className="muted small">Posters, title search and "something new" picks.</p>
      <div className="grid-2">
        <SettingRow label="API key" s={settings.tmdb_api_key} onReset={reset("tmdb_api_key")}>
          <SecretInput
            id="set-tmdb"
            s={settings.tmdb_api_key}
            value={draft.tmdb_api_key ?? ""}
            onChange={set("tmdb_api_key")}
            placeholder="v3 API key or v4 read token"
          />
        </SettingRow>
        <SettingRow label="Region" s={settings.tmdb_region} onReset={reset("tmdb_region")}>
          <input
            id="set-region"
            type="text"
            maxLength={2}
            aria-label="TMDB region"
            value={field("tmdb_region")}
            onChange={(e) => set("tmdb_region")(e.target.value.toUpperCase())}
            placeholder="US"
          />
        </SettingRow>
      </div>

      <h2>Plex</h2>
      <p className="muted small">
        A shared Plex server for parties that don't connect their own. A party's own Plex wins.
      </p>
      <div className="grid-2">
        <SettingRow label="Server URL" s={settings.plex_url} onReset={reset("plex_url")}>
          <input
            id="set-plexurl"
            type="url"
            aria-label="Plex server URL"
            value={field("plex_url")}
            onChange={(e) => set("plex_url")(e.target.value)}
            placeholder="http://plex.lan:32400"
          />
        </SettingRow>
        <SettingRow label="Token" s={settings.plex_token} onReset={reset("plex_token")}>
          <SecretInput
            id="set-plextoken"
            s={settings.plex_token}
            value={draft.plex_token ?? ""}
            onChange={set("plex_token")}
            placeholder="X-Plex-Token"
          />
        </SettingRow>
      </div>

      <h2>Notion</h2>
      <SettingRow
        label="Integration token"
        s={settings.notion_token}
        onReset={reset("notion_token")}
      >
        <SecretInput
          id="set-notion"
          s={settings.notion_token}
          value={draft.notion_token ?? ""}
          onChange={set("notion_token")}
          placeholder="ntn_…"
        />
      </SettingRow>

      {check && <div className={`alert ${check.kind}`}>{check.text}</div>}
      <div className="row">
        <button className="btn" disabled={busy || Object.keys(draft).length === 0}>
          Save
        </button>
        {settings.tmdb_api_key.is_set && (
          <button type="button" className="btn secondary" onClick={testTmdb}>
            Test TMDB
          </button>
        )}
        {settings.plex_url.is_set && settings.plex_token.is_set && (
          <button type="button" className="btn secondary" onClick={testPlex}>
            Test Plex
          </button>
        )}
      </div>
    </form>
  );
}
