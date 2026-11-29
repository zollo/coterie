import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import { SERVICES } from "../lib/services";
import type { Candidate, Entry, EntryKind, EntryStatus, Party } from "../types";
import Poster from "./Poster";

// Add a title to the party: type a name, optionally pick a match from Plex/TMDB.
export default function AddEntry({
  party,
  status,
  onAdded,
  onCancel,
}: {
  party: Party;
  status: EntryStatus;
  onAdded: (e: Entry) => void;
  onCancel?: () => void;
}) {
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<EntryKind>("movie");
  const [season, setSeason] = useState("");
  const [year, setYear] = useState("");
  const [service, setService] = useState("");
  const [tags, setTags] = useState("");
  const [picked, setPicked] = useState<Candidate | null>(null);
  const [results, setResults] = useState<Candidate[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    window.clearTimeout(timer.current);
    const q = title.trim();
    if (q.length < 2 || picked?.title === title) {
      setResults([]);
      return;
    }
    timer.current = window.setTimeout(() => {
      api
        .get<{ results: Candidate[] }>(`/api/parties/${party.id}/search?q=${encodeURIComponent(q)}`)
        .then((r) => setResults(r.results.slice(0, 8)))
        .catch(() => setResults([]));
    }, 350);
    return () => window.clearTimeout(timer.current);
  }, [title, party.id, picked]);

  const pick = (c: Candidate) => {
    setPicked(c);
    setTitle(c.title);
    setKind(c.kind);
    setYear(c.year ? String(c.year) : "");
    if (c.service) setService(c.service);
    setResults([]);
  };

  const needsSeason = kind === "tv" && !party.allow_series_ratings;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const entry = await api.post<Entry>(`/api/parties/${party.id}/entries`, {
        kind,
        title: title.trim(),
        status,
        year: year ? Number(year) : null,
        season: kind === "tv" && season ? Number(season) : null,
        service: service || null,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        poster_url: picked?.poster_url ?? null,
        tmdb_id: picked?.tmdb_id ?? null,
        plex_key: picked?.plex_key ?? null,
        runtime_minutes: picked?.runtime_minutes ?? null,
      });
      onAdded(entry);
      setTitle("");
      setSeason("");
      setYear("");
      setTags("");
      setPicked(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add it");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card add-entry" onSubmit={submit}>
      {error && <div className="alert error">{error}</div>}
      <div className="segmented" role="group" aria-label="Kind">
        {(["movie", "tv"] as const).map((k) => (
          <button
            key={k}
            type="button"
            className={kind === k ? "active" : ""}
            onClick={() => setKind(k)}
          >
            {k === "movie" ? "Movie" : "TV show"}
          </button>
        ))}
      </div>
      <div className="field typeahead">
        <label htmlFor="add-title">Title</label>
        <input
          id="add-title"
          value={title}
          onChange={(e) => {
            setTitle(e.target.value);
            if (picked && e.target.value !== picked.title) setPicked(null);
          }}
          placeholder={kind === "movie" ? "Weapons" : "Severance"}
          required
          autoComplete="off"
          autoFocus
        />
        {results.length > 0 && (
          <ul className="typeahead-list" role="listbox">
            {results.map((c, i) => (
              <li key={`${c.source}-${c.tmdb_id ?? c.plex_key ?? i}`}>
                <button type="button" onClick={() => pick(c)}>
                  <Poster title={c.title} url={c.poster_url} kind={c.kind} size="sm" />
                  <span>
                    <strong>{c.title}</strong>
                    <span className="muted small">
                      {" "}
                      {c.year ?? ""} · {c.kind === "tv" ? "TV" : "Movie"} ·{" "}
                      {c.source === "plex" ? "on your Plex" : "TMDB"}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="grid-3">
        {kind === "tv" && (
          <div className="field">
            <label htmlFor="add-season">Season{needsSeason ? "" : " (optional)"}</label>
            <input
              id="add-season"
              type="number"
              min={1}
              max={100}
              value={season}
              onChange={(e) => setSeason(e.target.value)}
              required={needsSeason}
            />
          </div>
        )}
        <div className="field">
          <label htmlFor="add-year">Year</label>
          <input
            id="add-year"
            type="number"
            min={1870}
            max={2100}
            value={year}
            onChange={(e) => setYear(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="add-service">Service</label>
          <select id="add-service" value={service} onChange={(e) => setService(e.target.value)}>
            <option value="">—</option>
            {SERVICES.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="field">
        <label htmlFor="add-tags">Tags</label>
        <input
          id="add-tags"
          value={tags}
          onChange={(e) => setTags(e.target.value)}
          placeholder="Sci-Fi, Thriller"
        />
      </div>
      <div className="row">
        <button className="btn" disabled={busy || !title.trim()}>
          {busy ? "Adding…" : status === "deck" ? "Add to the deck" : "Add to rankings"}
        </button>
        {onCancel && (
          <button type="button" className="btn ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
