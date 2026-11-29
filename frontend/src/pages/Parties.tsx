import { useEffect, useState, type FormEvent } from "react";
import { LuPlus, LuUsers } from "react-icons/lu";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import ServicePicker from "../components/ServicePicker";
import { serviceLabel } from "../lib/services";
import type { Party, PartySummary } from "../types";

export default function Parties() {
  const navigate = useNavigate();
  const [parties, setParties] = useState<PartySummary[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [services, setServices] = useState<string[]>(["netflix", "plex"]);
  const [plexUrl, setPlexUrl] = useState("");
  const [plexToken, setPlexToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .get<PartySummary[]>("/api/parties")
      .then((p) => {
        setParties(p);
        if (p.length === 0) setCreating(true);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Couldn't load parties"));
  }, []);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const party = await api.post<Party>("/api/parties", {
        name,
        services,
        plex_url: services.includes("plex") && plexUrl ? plexUrl : null,
        plex_token: services.includes("plex") && plexToken ? plexToken : null,
      });
      navigate(`/p/${party.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't create the party");
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="display">Your parties</h1>
          <p className="subtitle">The people you watch with.</p>
        </div>
        {!creating && (
          <button className="btn" onClick={() => setCreating(true)}>
            <LuPlus aria-hidden /> New party
          </button>
        )}
      </div>
      {error && <div className="alert error">{error}</div>}

      {creating && (
        <form className="card" onSubmit={create}>
          <h2>Start a party</h2>
          <div className="field">
            <label htmlFor="pname">Party name</label>
            <input
              id="pname"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Brittany & Joe"
              required
              maxLength={120}
              autoFocus
            />
          </div>
          <div className="field">
            <label>Where you watch</label>
            <ServicePicker value={services} onChange={setServices} />
            <div className="help">Random Select only suggests new titles from these.</div>
          </div>
          {services.includes("plex") && (
            <div className="grid-2">
              <div className="field">
                <label htmlFor="plexurl">Plex server URL</label>
                <input
                  id="plexurl"
                  type="url"
                  value={plexUrl}
                  onChange={(e) => setPlexUrl(e.target.value)}
                  placeholder="https://plex.example.com:32400"
                />
              </div>
              <div className="field">
                <label htmlFor="plextoken">Plex token</label>
                <input
                  id="plextoken"
                  type="password"
                  autoComplete="off"
                  value={plexToken}
                  onChange={(e) => setPlexToken(e.target.value)}
                  placeholder="X-Plex-Token"
                />
              </div>
              <div className="help span-2">
                Optional, and you can add it later in Settings. With it, search and “something
                new” draw from your own Plex libraries.
              </div>
            </div>
          )}
          <div className="row">
            <button className="btn" disabled={busy || !name.trim()}>
              {busy ? "Creating…" : "Create party"}
            </button>
            {parties && parties.length > 0 && (
              <button type="button" className="btn ghost" onClick={() => setCreating(false)}>
                Cancel
              </button>
            )}
          </div>
        </form>
      )}

      {parties === null ? (
        <p className="muted">Loading…</p>
      ) : (
        <div className="party-grid">
          {parties.map((p) => (
            <Link to={`/p/${p.id}`} className="party-card" key={p.id}>
              <div className="party-card-title">{p.name}</div>
              <div className="party-card-stats">
                <span>
                  <strong>{p.watched_count}</strong> ranked
                </span>
                <span>
                  <strong>{p.deck_count}</strong> on deck
                </span>
                <span>
                  <LuUsers aria-hidden /> {p.member_count}
                </span>
              </div>
              <div className="muted small">
                {p.services.map(serviceLabel).join(" · ") || "No services yet"}
              </div>
              {p.my_role === "leader" && <span className="badge gold">Leader</span>}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
