import { useEffect, useRef, useState } from "react";
import { LuDices, LuPlay, LuPlus } from "react-icons/lu";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import Poster from "../../components/Poster";
import { serviceLabel } from "../../lib/services";
import type { Entry, RandomResult } from "../../types";
import { base, useParty } from "./context";

const SPIN_MS = 1600;

export default function Random() {
  const { party, config } = useParty();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"deck" | "discover">("deck");
  const [kind, setKind] = useState<"any" | "movie" | "tv">("any");
  const [weighted, setWeighted] = useState(true);
  const [result, setResult] = useState<RandomResult | null>(null);
  const [spinning, setSpinning] = useState(false);
  const [reel, setReel] = useState<string>("");
  const [titles, setTitles] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState(false);
  const ticker = useRef<number | undefined>(undefined);

  useEffect(() => {
    api
      .get<Entry[]>(`${base(party.id)}/entries`)
      .then((list) => setTitles(list.map((e) => e.title)))
      .catch(() => {});
    return () => window.clearInterval(ticker.current);
  }, [party.id]);

  const canDiscover = party.plex_configured || config.tmdb_enabled;

  const spin = async () => {
    setError(null);
    setResult(null);
    setAdded(false);
    setSpinning(true);
    const pool = titles.length ? titles : ["…"];
    ticker.current = window.setInterval(
      () => setReel(pool[Math.floor(Math.random() * pool.length)]),
      70,
    );
    const started = Date.now();
    try {
      const r = await api.post<RandomResult>(`${base(party.id)}/random`, { mode, kind, weighted });
      await new Promise((res) => setTimeout(res, Math.max(0, SPIN_MS - (Date.now() - started))));
      setResult(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't pick anything");
    } finally {
      window.clearInterval(ticker.current);
      setSpinning(false);
    }
  };

  const watch = async () => {
    if (!result) return;
    setError(null);
    try {
      await api.post(
        `${base(party.id)}/sessions`,
        result.entry ? { entry_id: result.entry.id } : { candidate: result.candidate },
      );
      navigate("../sync");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't start a sync");
    }
  };

  const addToDeck = async () => {
    if (!result?.candidate) return;
    try {
      await api.post(`${base(party.id)}/entries/from-candidate`, result.candidate);
      setAdded(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add it");
    }
  };

  const pick = result?.entry ?? result?.candidate ?? null;

  return (
    <section className="random">
      <div className="random-controls card">
        <div className="segmented" role="group" aria-label="Pick from">
          <button className={mode === "deck" ? "active" : ""} onClick={() => setMode("deck")}>
            From the deck
          </button>
          <button
            className={mode === "discover" ? "active" : ""}
            onClick={() => setMode("discover")}
          >
            Something new
          </button>
        </div>
        <div className="segmented" role="group" aria-label="Kind">
          {(["any", "movie", "tv"] as const).map((k) => (
            <button key={k} className={kind === k ? "active" : ""} onClick={() => setKind(k)}>
              {k === "any" ? "Anything" : k === "movie" ? "Movie" : "TV"}
            </button>
          ))}
        </div>
        {mode === "deck" ? (
          <label className="check small">
            <input
              type="checkbox"
              checked={weighted}
              onChange={(e) => setWeighted(e.target.checked)}
            />
            Upvotes count as extra tickets
          </label>
        ) : (
          <p className="muted small">
            {canDiscover
              ? `Not on the deck and never watched, from ${
                  party.plex_configured ? "your Plex" : "TMDB"
                }${party.services.length ? ` (${party.services.map(serviceLabel).join(", ")})` : ""}.`
              : "Set up Plex in Settings (or a TMDB key on the server) to find something new."}
          </p>
        )}
      </div>

      <div className={`spotlight${spinning ? " spinning" : ""}${pick ? " revealed" : ""}`}>
        {spinning ? (
          <div className="reel-title display">{reel}</div>
        ) : pick ? (
          <div className="pick">
            <Poster title={pick.title} url={pick.poster_url} kind={pick.kind} size="lg" />
            <div className="pick-info">
              <div className="eyebrow">Tonight’s feature</div>
              <h2 className="display">{pick.title}</h2>
              <div className="rank-meta">
                {pick.year && <span>{pick.year}</span>}
                {pick.kind === "tv" && <span>TV</span>}
                {pick.service && <span>{serviceLabel(pick.service)}</span>}
                {pick.runtime_minutes && <span>{pick.runtime_minutes} min</span>}
              </div>
              {result?.candidate?.overview && <p className="notes">{result.candidate.overview}</p>}
              {result?.entry?.notes && <p className="notes">{result.entry.notes}</p>}
              <p className="muted small">Drawn from {result?.pool_size} titles.</p>
              <div className="row">
                <button className="btn big" onClick={watch}>
                  <LuPlay aria-hidden /> Watch it now
                </button>
                {result?.candidate && (
                  <button className="btn secondary" onClick={addToDeck} disabled={added}>
                    <LuPlus aria-hidden /> {added ? "On the deck" : "Add to deck"}
                  </button>
                )}
              </div>
            </div>
          </div>
        ) : (
          <div className="muted">Pull the lever.</div>
        )}
      </div>

      {error && <div className="alert error">{error}</div>}
      <div className="row center">
        <button
          className="btn big lever"
          onClick={spin}
          disabled={spinning || (mode === "discover" && !canDiscover)}
        >
          <LuDices aria-hidden /> {pick ? "Spin again" : "Pick for us"}
        </button>
      </div>
    </section>
  );
}
