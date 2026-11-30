import { useEffect, useState, type FormEvent } from "react";
import { LuCopy, LuTrash2, LuUpload } from "react-icons/lu";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import ServicePicker from "../../components/ServicePicker";
import { copyText, relTime } from "../../lib/util";
import type { ImportSummary, Invite, Member, Party, PlexStatus } from "../../types";
import { base, useParty } from "./context";

type Msg = { kind: "error" | "success"; text: string } | null;

function errText(err: unknown, fallback: string) {
  return err instanceof ApiError ? err.message : fallback;
}

export default function Settings() {
  const { party, isLeader } = useParty();
  return (
    <section className="settings">
      {isLeader && <PartyCard />}
      <MembersCard />
      {isLeader && <InvitesCard />}
      {isLeader && <ImportCard />}
      {isLeader && <DangerCard party={party} />}
      {party.me.role !== "leader" && !party.admin_view && <LeaveCard />}
    </section>
  );
}

function PartyCard() {
  const { party, reload, config } = useParty();
  const [name, setName] = useState(party.name);
  const [services, setServices] = useState(party.services);
  const [series, setSeries] = useState(party.allow_series_ratings);
  const [countdown, setCountdown] = useState(party.countdown_seconds);
  const [plexUrl, setPlexUrl] = useState(party.plex_url ?? "");
  const [plexToken, setPlexToken] = useState("");
  const [plex, setPlex] = useState<PlexStatus | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [posters, setPosters] = useState<string | null>(null);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      const body: Record<string, unknown> = {
        name,
        services,
        allow_series_ratings: series,
        countdown_seconds: countdown,
        plex_url: plexUrl || null,
      };
      if (plexToken) body.plex_token = plexToken;
      await api.patch<Party>(base(party.id), body);
      setPlexToken("");
      await reload();
      setMsg({ kind: "success", text: "Saved." });
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't save") });
    }
  };

  const testPlex = async () => {
    setPlex(null);
    try {
      setPlex(await api.post<PlexStatus>(`${base(party.id)}/plex/test`));
    } catch (err) {
      setPlex({ ok: false, server_name: null, libraries: [], error: errText(err, "Failed") });
    }
  };

  const forgetPlex = async () => {
    await api.patch(base(party.id), { plex_url: null, plex_token: "" });
    setPlexUrl("");
    setPlex(null);
    await reload();
  };

  const fillPosters = async () => {
    setPosters("Looking up posters…");
    try {
      const r = await api.post<{ filled: number; remaining: number | null; error?: string }>(
        `${base(party.id)}/entries/posters`,
      );
      setPosters(
        r.error ?? `Found ${r.filled} poster${r.filled === 1 ? "" : "s"}; ${r.remaining} still without one.`,
      );
    } catch (err) {
      setPosters(errText(err, "Couldn't look up posters"));
    }
  };

  return (
    <form className="card" onSubmit={save}>
      <h2>Party</h2>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      <div className="field">
        <label htmlFor="s-name">Name</label>
        <input id="s-name" value={name} onChange={(e) => setName(e.target.value)} required />
      </div>
      <div className="field">
        <label>Where you watch</label>
        <ServicePicker value={services} onChange={setServices} />
      </div>
      <label className="check">
        <input type="checkbox" checked={series} onChange={(e) => setSeries(e.target.checked)} />
        Allow rating a whole TV series (not just one season at a time)
      </label>
      <div className="field">
        <label htmlFor="s-count">Sync countdown: {countdown} seconds</label>
        <input
          id="s-count"
          type="range"
          min={3}
          max={30}
          value={countdown}
          onChange={(e) => setCountdown(Number(e.target.value))}
        />
      </div>

      <h3>Plex</h3>
      {party.plex_shared && (
        <p className="muted small">
          Using this server's shared Plex. Connect your own below to use it instead.
        </p>
      )}
      <div className="grid-2">
        <div className="field">
          <label htmlFor="s-plexurl">Server URL</label>
          <input
            id="s-plexurl"
            type="url"
            value={plexUrl}
            onChange={(e) => setPlexUrl(e.target.value)}
            placeholder="https://plex.example.com:32400"
          />
        </div>
        <div className="field">
          <label htmlFor="s-plextoken">Token</label>
          <input
            id="s-plextoken"
            type="password"
            autoComplete="off"
            value={plexToken}
            onChange={(e) => setPlexToken(e.target.value)}
            placeholder={party.plex_configured ? "Saved (type to replace)" : "X-Plex-Token"}
          />
        </div>
      </div>
      {plex && (
        <div className={`alert ${plex.ok ? "success" : "error"}`}>
          {plex.ok
            ? `Connected to ${plex.server_name}: ${plex.libraries.join(", ") || "no movie or TV libraries"}`
            : plex.error}
        </div>
      )}
      <div className="row">
        <button className="btn">Save</button>
        {party.plex_configured && (
          <>
            <button type="button" className="btn secondary" onClick={testPlex}>
              Test Plex
            </button>
            {!party.plex_shared && (
              <button type="button" className="btn ghost" onClick={forgetPlex}>
                Forget Plex
              </button>
            )}
          </>
        )}
        {config.tmdb_enabled && (
          <button type="button" className="btn ghost" onClick={fillPosters}>
            Fill in posters
          </button>
        )}
      </div>
      {posters && <p className="muted small">{posters}</p>}
    </form>
  );
}

function MembersCard() {
  const { party, reload, isLeader } = useParty();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<Msg>(null);

  const add = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api.post(`${base(party.id)}/members`, email ? { email } : { display_name: name });
      setEmail("");
      setName("");
      await reload();
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't add them") });
    }
  };

  const update = async (m: Member, body: Record<string, unknown>) => {
    setMsg(null);
    try {
      await api.patch(`${base(party.id)}/members/${m.id}`, body);
      await reload();
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't update") });
    }
  };

  const remove = async (m: Member) => {
    if (!window.confirm(`Remove ${m.display_name}? Their scores and votes go too.`)) return;
    try {
      await api.del(`${base(party.id)}/members/${m.id}`);
      await reload();
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't remove") });
    }
  };

  return (
    <div className="card">
      <h2>People</h2>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      <ul className="member-list">
        {party.members.map((m) => (
          <li key={m.id}>
            <span className="seat-avatar">{m.display_name.slice(0, 1).toUpperCase()}</span>
            <span className="member-name">
              {m.display_name}
              {m.id === party.me.id && <span className="muted"> (you)</span>}
              <span className="muted small">
                {" "}
                {m.role === "leader" && "· leader "}
                {m.role === "guest" && `· guest${m.expires_at ? `, ends ${relTime(m.expires_at)}` : ""} `}
                {!m.has_account && m.role !== "guest" && "· no account yet "}
                {m.email && `· ${m.email}`}
              </span>
            </span>
            {(isLeader || m.id === party.me.id) && (
              <details className="more">
                <summary aria-label={`Manage ${m.display_name}`}>•••</summary>
                <div className="menu">
                  <button
                    onClick={() => {
                      const n = window.prompt("Name", m.display_name);
                      if (n && n.trim()) void update(m, { display_name: n.trim() });
                    }}
                  >
                    Rename
                  </button>
                  {isLeader && m.has_account && m.role === "member" && (
                    <button onClick={() => update(m, { role: "leader" })}>Make leader</button>
                  )}
                  {isLeader && m.role === "leader" && m.id !== party.me.id && (
                    <button onClick={() => update(m, { role: "member" })}>Make member</button>
                  )}
                  {isLeader && !m.has_account && m.role !== "guest" && (
                    <button
                      onClick={() => {
                        const e = window.prompt(
                          `Email of ${m.display_name}'s Coterie account (they keep these scores)`,
                        );
                        if (e && e.trim()) void update(m, { claim_email: e.trim() });
                      }}
                    >
                      Link to an account
                    </button>
                  )}
                  {isLeader && m.id !== party.me.id && (
                    <button className="danger-text" onClick={() => remove(m)}>
                      Remove
                    </button>
                  )}
                </div>
              </details>
            )}
          </li>
        ))}
      </ul>
      {isLeader && (
        <form className="grid-2 add-member" onSubmit={add}>
          <div className="field">
            <label htmlFor="m-email">Add by email</label>
            <input
              id="m-email"
              type="email"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (e.target.value) setName("");
              }}
              placeholder="They need a Coterie account"
            />
          </div>
          <div className="field">
            <label htmlFor="m-name">…or just a name</label>
            <input
              id="m-name"
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (e.target.value) setEmail("");
              }}
              placeholder="You rate for them until they join"
            />
          </div>
          <div className="span-2">
            <button className="btn secondary" disabled={!email && !name.trim()}>
              Add to party
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function InvitesCard() {
  const { party, config } = useParty();
  const [invites, setInvites] = useState<Invite[]>([]);
  const [role, setRole] = useState<"guest" | "member">("guest");
  const [label, setLabel] = useState("");
  const [hours, setHours] = useState(24);
  const [created, setCreated] = useState<Invite | null>(null);
  const [copied, setCopied] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);

  const load = () =>
    api
      .get<Invite[]>(`${base(party.id)}/invites`)
      .then(setInvites)
      .catch(() => {});
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [party.id]);

  const maxHours = role === "guest" ? config.max_guest_link_hours : 24 * 90;

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setCopied(false);
    try {
      const inv = await api.post<Invite>(`${base(party.id)}/invites`, {
        role,
        label,
        expires_in_hours: Math.min(hours, maxHours),
      });
      setCreated(inv);
      setLabel("");
      void load();
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Couldn't make a link") });
    }
  };

  // This origin, so the link works however the app is reached.
  const link = (inv: Invite) =>
    inv.token ? `${window.location.origin}/join/${inv.token}` : (inv.url ?? "");

  return (
    <div className="card">
      <h2>Magic links</h2>
      <p className="muted small">
        Guests need no account: they see the rankings and join syncs until the link runs out.
        Member links add someone's account to the party.
      </p>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      {created?.token && (
        <div className="alert success new-link">
          <code>{link(created)}</code>
          <button
            className="btn small"
            type="button"
            onClick={async () => setCopied(await copyText(link(created)))}
          >
            <LuCopy aria-hidden /> {copied ? "Copied" : "Copy"}
          </button>
          <div className="muted small">Copy it now: it won't be shown again.</div>
        </div>
      )}
      <form className="grid-3" onSubmit={create}>
        <div className="field">
          <label htmlFor="i-role">For</label>
          <select
            id="i-role"
            value={role}
            onChange={(e) => setRole(e.target.value as "guest" | "member")}
          >
            <option value="guest">Guests</option>
            <option value="member">New members</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="i-hours">Works for</label>
          <select id="i-hours" value={hours} onChange={(e) => setHours(Number(e.target.value))}>
            {[3, 12, 24, 72, 168, 336, 720, 2160]
              .filter((h) => h <= maxHours)
              .map((h) => (
                <option key={h} value={h}>
                  {h < 24 ? `${h} hours` : h === 24 ? "1 day" : `${h / 24} days`}
                </option>
              ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="i-label">Label</label>
          <input
            id="i-label"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="Friday movie night"
          />
        </div>
        <div className="span-3">
          <button className="btn secondary">Make a link</button>
        </div>
      </form>
      {invites.length > 0 && (
        <ul className="invite-list">
          {invites.map((inv) => (
            <li key={inv.id} className={inv.revoked ? "revoked" : ""}>
              <span>
                <strong>{inv.label || (inv.role === "guest" ? "Guest link" : "Member link")}</strong>
                <span className="muted small">
                  {" "}
                  {inv.prefix}… · {inv.role} · used {inv.uses}
                  {inv.max_uses ? `/${inv.max_uses}` : ""} ·{" "}
                  {inv.revoked
                    ? "revoked"
                    : new Date(inv.expires_at) < new Date()
                      ? "expired"
                      : `ends ${relTime(inv.expires_at)}`}
                </span>
              </span>
              {!inv.revoked && (
                <button
                  className="btn ghost small"
                  onClick={async () => {
                    await api.del(`${base(party.id)}/invites/${inv.id}`);
                    void load();
                  }}
                >
                  Revoke
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ImportCard() {
  const { party, reload, config } = useParty();
  const [file, setFile] = useState<File | null>(null);
  const [dbId, setDbId] = useState("");
  const [preview, setPreview] = useState<ImportSummary | null>(null);
  const [done, setDone] = useState<ImportSummary | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const viaApi = !file && dbId.trim().length > 0;

  const run = async (dryRun: boolean) => {
    setMsg(null);
    setBusy(true);
    const raters = Object.fromEntries(Object.entries(mapping).filter(([, v]) => v));
    try {
      let r: ImportSummary;
      if (viaApi) {
        r = await api.post<ImportSummary>(`${base(party.id)}/import/notion-api`, {
          database_id: dbId.trim(),
          dry_run: dryRun,
          raters,
        });
      } else if (file) {
        r = await api.upload<ImportSummary>(`${base(party.id)}/import/notion`, file, {
          fields: { dry_run: String(dryRun), raters: JSON.stringify(raters) },
        });
      } else return;
      if (dryRun) {
        setPreview(r);
        setDone(null);
        setMapping(
          Object.fromEntries(r.raters.map((x) => [x.column, mapping[x.column] ?? x.member_id ?? ""])),
        );
      } else {
        setDone(r);
        setPreview(null);
        await reload();
      }
    } catch (err) {
      setMsg({ kind: "error", text: errText(err, "Import failed") });
    } finally {
      setBusy(false);
    }
  };

  const people = party.members.filter((m) => m.role !== "guest");

  return (
    <div className="card">
      <h2>Import from Notion</h2>
      <p className="muted small">
        In Notion, open your tracker and choose ••• → Export → Markdown &amp; CSV, then pick the
        CSV here (or JSON rows). Importing again updates titles in place, so it's safe to repeat.
      </p>
      {msg && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      <div className="field">
        <label className="file-pick">
          <LuUpload aria-hidden />
          <span>{file ? file.name : "Choose a CSV or JSON file"}</span>
          <input
            type="file"
            accept=".csv,.json,text/csv,application/json"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setPreview(null);
              setDone(null);
            }}
          />
        </label>
        <div className="help">Up to {config.max_import_kb} KB.</div>
      </div>
      {config.notion_api_enabled && (
        <div className="field">
          <label htmlFor="n-db">…or a Notion database link</label>
          <input
            id="n-db"
            value={dbId}
            onChange={(e) => {
              setDbId(e.target.value);
              setPreview(null);
            }}
            placeholder="https://www.notion.so/…"
            disabled={!!file}
          />
          <div className="help">Share the database with the server's Notion integration first.</div>
        </div>
      )}
      <div className="row">
        <button
          className="btn secondary"
          disabled={busy || (!file && !viaApi)}
          onClick={() => run(true)}
        >
          Preview
        </button>
      </div>

      {preview && (
        <div className="import-preview">
          <p>
            <strong>{preview.created}</strong> new, <strong>{preview.updated}</strong> updated,{" "}
            {preview.skipped} skipped ·{" "}
            {Object.entries(preview.by_status)
              .map(([k, v]) => `${v} ${k === "deck" ? "for the deck" : k}`)
              .join(", ")}
          </p>
          {preview.raters.length > 0 && (
            <>
              <h4>Whose scores are these?</h4>
              {preview.raters.map((r) => (
                <div className="field inline" key={r.column}>
                  <label htmlFor={`r-${r.column}`}>{r.column}</label>
                  <select
                    id={`r-${r.column}`}
                    value={mapping[r.column] ?? ""}
                    onChange={(e) => setMapping({ ...mapping, [r.column]: e.target.value })}
                  >
                    <option value="">New person: {r.name}</option>
                    {people.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.display_name}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </>
          )}
          {preview.warnings.length > 0 && (
            <details>
              <summary className="muted small">{preview.warnings.length} warnings</summary>
              <ul className="muted small">
                {preview.warnings.slice(0, 50).map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </details>
          )}
          <button className="btn" disabled={busy} onClick={() => run(false)}>
            {busy ? "Importing…" : `Import ${preview.created + preview.updated} titles`}
          </button>
        </div>
      )}
      {done && (
        <div className="alert success">
          Imported: {done.created} new, {done.updated} updated.
          {done.placeholders_created.length > 0 &&
            ` Added ${done.placeholders_created.join(", ")} (no account yet; link them under People).`}
        </div>
      )}
    </div>
  );
}

function DangerCard({ party }: { party: Party }) {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="card">
      <h2>Danger zone</h2>
      {error && <div className="alert error">{error}</div>}
      <button
        className="btn danger"
        onClick={async () => {
          if (window.prompt(`Type the party name to delete it and everything in it:`) !== party.name)
            return;
          try {
            await api.del(base(party.id));
            navigate("/parties");
          } catch (err) {
            setError(errText(err, "Couldn't delete"));
          }
        }}
      >
        <LuTrash2 aria-hidden /> Delete this party
      </button>
    </div>
  );
}

function LeaveCard() {
  const { party } = useParty();
  const navigate = useNavigate();
  return (
    <div className="card">
      <h2>Leave</h2>
      <button
        className="btn ghost danger-text"
        onClick={async () => {
          if (!window.confirm(`Leave ${party.name}? Your scores and votes are removed.`)) return;
          await api.del(`${base(party.id)}/members/${party.me.id}`);
          navigate("/parties");
        }}
      >
        Leave this party
      </button>
    </div>
  );
}
