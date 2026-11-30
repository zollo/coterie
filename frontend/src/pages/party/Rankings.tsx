import { useEffect, useMemo, useState } from "react";
import { LuChevronDown, LuPlus, LuSearch } from "react-icons/lu";
import { api, ApiError } from "../../api/client";
import AddEntry from "../../components/AddEntry";
import Poster from "../../components/Poster";
import { ScoreBadge, ScoreInput } from "../../components/Score";
import { serviceColor, serviceLabel } from "../../lib/services";
import { fmtScore } from "../../lib/util";
import type { Entry, Member } from "../../types";
import { base, useParty } from "./context";

type Sort = "average" | "recent" | "title" | string; // or a member id

export default function Rankings() {
  const { party, isGuest, isLeader } = useParty();
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<"all" | "movie" | "tv">("all");
  const [sort, setSort] = useState<Sort>("average");
  const [q, setQ] = useState("");
  const [showAbandoned, setShowAbandoned] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    api
      .get<Entry[]>(`${base(party.id)}/entries`)
      .then(setEntries)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Couldn't load rankings"));
  }, [party.id]);

  const members = party.members.filter((m) => m.role !== "guest");
  const names = useMemo(
    () => Object.fromEntries(party.members.map((m) => [m.id, m.display_name])),
    [party.members],
  );

  const shown = useMemo(() => {
    if (!entries) return [];
    const needle = q.trim().toLowerCase();
    const list = entries.filter(
      (e) =>
        (e.status === "watched" || (showAbandoned && e.status === "abandoned")) &&
        (kind === "all" || e.kind === kind) &&
        (!needle ||
          e.title.toLowerCase().includes(needle) ||
          e.tags.some((t) => t.toLowerCase().includes(needle))),
    );
    const scoreOf = (e: Entry): number | null =>
      sort === "average"
        ? e.average
        : (e.ratings.find((r) => r.member_id === sort)?.score ?? null);
    return [...list].sort((a, b) => {
      if (sort === "title") return a.title.localeCompare(b.title);
      if (sort === "recent") return (b.watched_on ?? "").localeCompare(a.watched_on ?? "");
      const sa = scoreOf(a);
      const sb = scoreOf(b);
      if (sa === null && sb === null) return a.title.localeCompare(b.title);
      if (sa === null) return 1;
      if (sb === null) return -1;
      return sb - sa || a.title.localeCompare(b.title);
    });
  }, [entries, kind, sort, q, showAbandoned]);

  const replace = (e: Entry) =>
    setEntries((list) => (list ? list.map((x) => (x.id === e.id ? e : x)) : list));
  const remove = (id: string) => setEntries((list) => list?.filter((x) => x.id !== id) ?? null);

  const ranked = sort !== "title" && sort !== "recent";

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
        <label className="search">
          <LuSearch aria-hidden />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search titles or tags"
            aria-label="Search"
          />
        </label>
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort by">
          <option value="average">Party average</option>
          {members.map((m) => (
            <option key={m.id} value={m.id}>
              {m.display_name}’s score
            </option>
          ))}
          <option value="recent">Recently watched</option>
          <option value="title">Title</option>
        </select>
        {!isGuest && (
          <button className="btn small" onClick={() => setAdding((a) => !a)}>
            <LuPlus aria-hidden /> Add watched
          </button>
        )}
      </div>
      {adding && (
        <AddEntry
          party={party}
          status="watched"
          onCancel={() => setAdding(false)}
          onAdded={(e) => {
            setEntries((list) => [e, ...(list ?? [])]);
            setOpen(e.id);
            setAdding(false);
          }}
        />
      )}
      {error && <div className="alert error">{error}</div>}
      {entries === null ? (
        <p className="muted">Loading…</p>
      ) : shown.length === 0 ? (
        <div className="empty">
          <p className="display small">Nothing ranked yet</p>
          <p className="muted">
            Finish a sync, add something you watched, or import your Notion tracker in Settings.
          </p>
        </div>
      ) : (
        <ol className="ranking-list">
          {shown.map((e, i) => (
            <RankRow
              key={e.id}
              entry={e}
              rank={ranked ? i + 1 : null}
              names={names}
              members={members}
              meId={party.me.id}
              open={open === e.id}
              onToggle={() => setOpen(open === e.id ? null : e.id)}
              onChange={replace}
              onDelete={remove}
              partyId={party.id}
              canEdit={!isGuest}
              canRate={!isGuest && !party.admin_view}
              isLeader={isLeader}
            />
          ))}
        </ol>
      )}
      {!isGuest && entries && entries.some((e) => e.status === "abandoned") && (
        <label className="check muted small">
          <input
            type="checkbox"
            checked={showAbandoned}
            onChange={(e) => setShowAbandoned(e.target.checked)}
          />
          Show titles we gave up on
        </label>
      )}
    </section>
  );
}

function RankRow({
  entry: e,
  rank,
  names,
  members,
  meId,
  open,
  onToggle,
  onChange,
  onDelete,
  partyId,
  canEdit,
  canRate,
  isLeader,
}: {
  entry: Entry;
  rank: number | null;
  names: Record<string, string>;
  members: Member[];
  meId: string;
  open: boolean;
  onToggle: () => void;
  onChange: (e: Entry) => void;
  onDelete: (id: string) => void;
  partyId: string;
  canEdit: boolean;
  canRate: boolean;
  isLeader: boolean;
}) {
  const [error, setError] = useState<string | null>(null);
  const url = `${base(partyId)}/entries/${e.id}`;

  const run = async (fn: () => Promise<Entry | void>) => {
    setError(null);
    try {
      const r = await fn();
      if (r) onChange(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    }
  };

  const placeholders = members.filter((m) => !m.has_account && m.id !== meId);

  return (
    <li className={`rank-row${open ? " open" : ""}${e.status === "abandoned" ? " abandoned" : ""}`}>
      <button className="rank-main" onClick={onToggle} aria-expanded={open}>
        <span className="rank-num">{rank ?? ""}</span>
        <Poster title={e.title} url={e.poster_url} kind={e.kind} season={e.season} size="sm" />
        <span className="rank-info">
          <span className="rank-title">
            {e.title}
            {e.kind === "tv" && (
              <span className="muted"> · {e.season ? `Season ${e.season}` : "Series"}</span>
            )}
          </span>
          <span className="rank-meta">
            {e.year && <span>{e.year}</span>}
            {e.service && (
              <span className="svc" style={{ ["--svc" as string]: serviceColor(e.service) }}>
                {serviceLabel(e.service)}
              </span>
            )}
            {e.status === "abandoned" && <span className="badge">Gave up</span>}
            {e.tags.slice(0, 3).map((t) => (
              <span key={t} className="tag">
                {t}
              </span>
            ))}
          </span>
          <span className="rank-scores">
            {e.ratings.map((r) => (
              <span key={r.member_id} className="who">
                {names[r.member_id] ?? "?"} <strong>{fmtScore(r.score)}</strong>
              </span>
            ))}
          </span>
        </span>
        <ScoreBadge score={e.average} big />
        <LuChevronDown className="chev" aria-hidden />
      </button>
      {open && (
        <div className="rank-detail">
          {error && <div className="alert error">{error}</div>}
          {e.notes && <p className="notes">{e.notes}</p>}
          {canRate && (
            <>
              <h4>Your score</h4>
              <ScoreInput
                value={e.my_score}
                onSave={(score) => run(() => api.put<Entry>(`${url}/ratings/me`, { score }))}
                onClear={() => run(() => api.del<Entry>(`${url}/ratings/me`))}
              />
            </>
          )}
          {isLeader &&
            placeholders.map((m) => (
              <div key={m.id}>
                <h4>
                  {m.display_name}’s score <span className="muted small">(no account yet)</span>
                </h4>
                <ScoreInput
                  value={e.ratings.find((r) => r.member_id === m.id)?.score ?? null}
                  onSave={(score) =>
                    run(() => api.put<Entry>(`${url}/ratings/${m.id}`, { score }))
                  }
                />
              </div>
            ))}
          {canEdit && (
            <div className="row detail-actions">
              {e.status === "watched" ? (
                <button
                  className="btn ghost small"
                  onClick={() => run(() => api.patch<Entry>(url, { status: "abandoned" }))}
                >
                  We gave up on it
                </button>
              ) : (
                <button
                  className="btn ghost small"
                  onClick={() => run(() => api.patch<Entry>(url, { status: "watched" }))}
                >
                  Actually, we finished it
                </button>
              )}
              <button
                className="btn ghost small"
                onClick={() => run(() => api.patch<Entry>(url, { status: "deck" }))}
              >
                Back to the deck
              </button>
              <button
                className="btn ghost small danger-text"
                onClick={() =>
                  run(async () => {
                    if (!window.confirm(`Remove “${e.title}” and everyone's scores?`)) return;
                    await api.del(url);
                    onDelete(e.id);
                  })
                }
              >
                Remove
              </button>
            </div>
          )}
          {e.watched_on && <p className="muted small">Watched {e.watched_on}</p>}
        </div>
      )}
    </li>
  );
}
