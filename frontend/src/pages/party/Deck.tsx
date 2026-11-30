import { useEffect, useMemo, useState } from "react";
import { LuArrowBigUp, LuPlay, LuPlus } from "react-icons/lu";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import AddEntry from "../../components/AddEntry";
import Poster from "../../components/Poster";
import { serviceColor, serviceLabel } from "../../lib/services";
import type { Entry, VoteResult } from "../../types";
import { base, useParty } from "./context";

export default function Deck() {
  const { party } = useParty();
  const navigate = useNavigate();
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [kind, setKind] = useState<"all" | "movie" | "tv">("all");

  useEffect(() => {
    api
      .get<Entry[]>(`${base(party.id)}/entries?status=deck`)
      .then(setEntries)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Couldn't load the deck"));
  }, [party.id]);

  const shown = useMemo(
    () =>
      (entries ?? [])
        .filter((e) => kind === "all" || e.kind === kind)
        .sort((a, b) => b.votes - a.votes || b.created_at.localeCompare(a.created_at)),
    [entries, kind],
  );

  const patch = (id: string, change: Partial<Entry>) =>
    setEntries((list) => list?.map((e) => (e.id === id ? { ...e, ...change } : e)) ?? null);
  const drop = (id: string) => setEntries((list) => list?.filter((e) => e.id !== id) ?? null);

  const act = async (fn: () => Promise<void>) => {
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    }
  };

  const vote = (e: Entry) =>
    act(async () => {
      const url = `${base(party.id)}/entries/${e.id}/vote`;
      const r = e.voted ? await api.del<VoteResult>(url) : await api.put<VoteResult>(url);
      patch(e.id, r);
    });

  const sync = (e: Entry) =>
    act(async () => {
      await api.post(`${base(party.id)}/sessions`, { entry_id: e.id });
      navigate("../sync");
    });

  return (
    <section>
      <div className="toolbar">
        <div className="segmented" role="group" aria-label="Kind">
          {(["all", "movie", "tv"] as const).map((k) => (
            <button key={k} className={kind === k ? "active" : ""} onClick={() => setKind(k)}>
              {k === "all" ? "All" : k === "movie" ? "Movies" : "TV"}
            </button>
          ))}
        </div>
        <div className="spacer" />
        <button className="btn small" onClick={() => setAdding((a) => !a)}>
          <LuPlus aria-hidden /> Add to deck
        </button>
      </div>
      {adding && (
        <AddEntry
          party={party}
          status="deck"
          onCancel={() => setAdding(false)}
          onAdded={(e) => {
            setEntries((list) => [e, ...(list ?? [])]);
            setAdding(false);
          }}
        />
      )}
      {error && <div className="alert error">{error}</div>}
      {entries === null ? (
        <p className="muted">Loading…</p>
      ) : shown.length === 0 ? (
        <div className="empty">
          <p className="display small">The deck is empty</p>
          <p className="muted">Add what you want to watch next, then upvote your favorites.</p>
        </div>
      ) : (
        <div className="deck-grid">
          {shown.map((e) => (
            <article className="deck-card" key={e.id}>
              <Poster title={e.title} url={e.poster_url} kind={e.kind} season={e.season} />
              <div className="deck-body">
                <h3>
                  {e.title}
                  {e.kind === "tv" && e.season && <span className="muted"> · S{e.season}</span>}
                </h3>
                <div className="rank-meta">
                  {e.year && <span>{e.year}</span>}
                  {e.runtime_minutes && <span>{e.runtime_minutes} min</span>}
                  {e.service && (
                    <span className="svc" style={{ ["--svc" as string]: serviceColor(e.service) }}>
                      {serviceLabel(e.service)}
                    </span>
                  )}
                  {e.release_date && new Date(e.release_date) > new Date() && (
                    <span className="badge gold">Out {e.release_date}</span>
                  )}
                </div>
                {e.notes && <p className="notes clamp">{e.notes}</p>}
                <div className="deck-actions">
                  <button
                    className={`vote${e.voted ? " on" : ""}`}
                    disabled={party.admin_view}
                    onClick={() => vote(e)}
                    aria-pressed={e.voted}
                    aria-label={e.voted ? "Remove your upvote" : "Upvote"}
                  >
                    <LuArrowBigUp aria-hidden /> {e.votes}
                  </button>
                  <button
                    className="btn small"
                    disabled={party.admin_view}
                    onClick={() => sync(e)}
                  >
                    <LuPlay aria-hidden /> Watch now
                  </button>
                  <details className="more">
                    <summary aria-label="More">•••</summary>
                    <div className="menu">
                      <button
                        onClick={() =>
                          act(async () => {
                            await api.patch(`${base(party.id)}/entries/${e.id}`, {
                              status: "watched",
                            });
                            drop(e.id);
                          })
                        }
                      >
                        Already watched it
                      </button>
                      <button
                        className="danger-text"
                        onClick={() =>
                          act(async () => {
                            if (!window.confirm(`Take “${e.title}” off the deck?`)) return;
                            await api.del(`${base(party.id)}/entries/${e.id}`);
                            drop(e.id);
                          })
                        }
                      >
                        Remove
                      </button>
                    </div>
                  </details>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
