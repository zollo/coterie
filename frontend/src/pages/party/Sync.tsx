import { useCallback, useEffect, useRef, useState } from "react";
import { LuCheck, LuPlay, LuRotateCcw, LuX } from "react-icons/lu";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import Poster from "../../components/Poster";
import { serviceLabel } from "../../lib/services";
import type { Entry, SyncSession } from "../../types";
import { base, useParty } from "./context";

const HEARTBEAT_MS = 2000;
const IDLE_POLL_MS = 4000;

// A short beep for the last seconds of the countdown (no audio files needed).
function beep(freq: number, ms = 120) {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = freq;
    gain.gain.value = 0.08;
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + ms / 1000);
    osc.onended = () => void ctx.close();
  } catch {
    /* no audio */
  }
}

// An admin managing a party they aren't in has no seat to sync from.
export default function Sync() {
  const { party } = useParty();
  if (party.admin_view) {
    return (
      <section className="sync">
        <p className="muted">Join this party to take part in a sync.</p>
      </section>
    );
  }
  return <SyncRoom />;
}

function SyncRoom() {
  const { party, isGuest } = useParty();
  const [session, setSession] = useState<SyncSession | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deck, setDeck] = useState<Entry[]>([]);
  const [choice, setChoice] = useState("");
  const [now, setNow] = useState(Date.now());
  const offset = useRef(0); // server clock minus ours
  const readyRef = useRef(ready);
  readyRef.current = ready;
  const lastBeep = useRef<number | null>(null);

  const lastState = useRef<string | null>(null);
  const apply = useCallback((s: SyncSession | null, sentAt: number) => {
    if (s) {
      const rtt = Date.now() - sentAt;
      offset.current = new Date(s.server_now).getTime() + rtt / 2 - Date.now();
      // Someone hit "sync again": everybody starts un-ready.
      if (lastState.current === "playing" && s.state === "lobby") {
        readyRef.current = false;
        setReady(false);
      }
      lastState.current = s.state;
    }
    setSession(s);
    setLoaded(true);
  }, []);

  const open = session && ["lobby", "countdown", "playing"].includes(session.state);
  const sessionId = open ? session.id : null;

  // No sync open (or it ended): look for one every few seconds.
  useEffect(() => {
    if (sessionId) return;
    let stop = false;
    const look = () => {
      const t = Date.now();
      api
        .get<SyncSession | null>(`${base(party.id)}/sessions/current`)
        .then((s) => {
          if (stop) return;
          if (s) {
            setReady(false);
            apply(s, t);
          } else {
            setLoaded(true);
          }
        })
        .catch(() => setLoaded(true));
    };
    look();
    const timer = window.setInterval(look, IDLE_POLL_MS);
    return () => {
      stop = true;
      window.clearInterval(timer);
    };
  }, [sessionId, party.id, apply]);

  // In a sync: heartbeat with our ready flag.
  const beat = useCallback(
    async (id: string, r: boolean) => {
      const t = Date.now();
      try {
        const s = await api.post<SyncSession>(`${base(party.id)}/sessions/${id}/presence`, {
          ready: r,
        });
        apply(s, t);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) setSession(null);
      }
    },
    [party.id, apply],
  );

  useEffect(() => {
    if (!sessionId) return;
    void beat(sessionId, readyRef.current);
    const timer = window.setInterval(() => void beat(sessionId, readyRef.current), HEARTBEAT_MS);
    return () => window.clearInterval(timer);
  }, [sessionId, beat]);

  // Leave the lobby when we navigate away (otherwise we'd time out in ~12s anyway).
  useEffect(() => {
    if (!sessionId) return;
    return () => {
      void api.post(`${base(party.id)}/sessions/${sessionId}/leave`).catch(() => {});
    };
  }, [sessionId, party.id]);

  // A fast clock while counting down.
  const counting = session?.state === "countdown" || session?.state === "playing";
  useEffect(() => {
    if (!counting) return;
    let raf = 0;
    const tick = () => {
      setNow(Date.now());
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [counting]);

  useEffect(() => {
    if (isGuest) return;
    api
      .get<Entry[]>(`${base(party.id)}/entries?status=deck`)
      .then((list) => {
        const sorted = [...list].sort((a, b) => b.votes - a.votes);
        setDeck(sorted);
        if (sorted.length) setChoice((c) => c || sorted[0].id);
      })
      .catch(() => {});
  }, [party.id, isGuest, sessionId]);

  const act = async (fn: () => Promise<SyncSession | null | void>) => {
    setError(null);
    const t = Date.now();
    try {
      const s = await fn();
      if (s !== undefined) apply(s, t);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    }
  };

  const toggleReady = () => {
    if (!session) return;
    const next = !ready;
    setReady(next);
    void beat(session.id, next);
  };

  const playAt = session?.play_at ? new Date(session.play_at).getTime() : null;
  const serverNow = now + offset.current;
  const remaining = playAt !== null ? Math.max(0, playAt - serverNow) : null;
  const go = session?.state === "playing" || (session?.state === "countdown" && remaining === 0);
  const secs = remaining !== null ? Math.ceil(remaining / 1000) : null;

  useEffect(() => {
    if (session?.state !== "countdown" || secs === null) {
      lastBeep.current = null;
      return;
    }
    if (secs !== lastBeep.current && secs <= 3) {
      lastBeep.current = secs;
      if (secs === 0) {
        beep(880, 400);
        navigator.vibrate?.(300);
      } else beep(440);
    }
  }, [secs, session?.state]);

  if (!loaded) return <p className="muted">Loading…</p>;

  // ----------------------------------------------------------- nothing open
  if (!session || !open) {
    const ended = session && (session.state === "finished" || session.state === "cancelled");
    return (
      <section className="sync">
        {ended && session.state === "finished" && session.entry && (
          <div className="card sync-done">
            <p className="display small">That’s a wrap</p>
            <p>
              How was <strong>{session.entry.title}</strong>?{" "}
              {!isGuest && <Link to="../rankings">Score it in the rankings.</Link>}
            </p>
          </div>
        )}
        {error && <div className="alert error">{error}</div>}
        {isGuest ? (
          <div className="empty">
            <p className="display small">Waiting for the party</p>
            <p className="muted">When someone starts a sync it shows up here.</p>
          </div>
        ) : (
          <div className="card">
            <h2>Start a sync</h2>
            <p className="muted small">
              Everyone opens this page and taps ready. When the whole room is ready, a{" "}
              {party.countdown_seconds}-second countdown rolls and you all press play together.
            </p>
            {deck.length === 0 ? (
              <p className="muted">
                The deck is empty. <Link to="../deck">Add something</Link> or{" "}
                <Link to="../random">pick something new</Link>.
              </p>
            ) : (
              <div className="row">
                <select
                  value={choice}
                  onChange={(e) => setChoice(e.target.value)}
                  aria-label="What are we watching?"
                >
                  {deck.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.title}
                      {e.kind === "tv" && e.season ? ` · S${e.season}` : ""}
                      {e.votes ? ` (${e.votes}▲)` : ""}
                    </option>
                  ))}
                </select>
                <button
                  className="btn"
                  disabled={!choice}
                  onClick={() =>
                    act(async () => {
                      setReady(false);
                      return api.post<SyncSession>(`${base(party.id)}/sessions`, {
                        entry_id: choice,
                      });
                    })
                  }
                >
                  Open the lobby
                </button>
              </div>
            )}
          </div>
        )}
      </section>
    );
  }

  // ----------------------------------------------------------- open session
  const e = session.entry;
  const active = session.participants.filter((p) => p.active);
  const readyCount = active.filter((p) => p.ready).length;

  return (
    <section className={`sync state-${go ? "go" : session.state}`}>
      {error && <div className="alert error">{error}</div>}
      <div className="sync-stage">
        {e && (
          <div className="sync-feature">
            <Poster title={e.title} url={e.poster_url} kind={e.kind} season={e.season} size="lg" />
            <div>
              <div className="eyebrow">Feature presentation</div>
              <h2 className="display">{e.title}</h2>
              <div className="rank-meta">
                {e.kind === "tv" && e.season && <span>Season {e.season}</span>}
                {e.year && <span>{e.year}</span>}
                {e.service && <span>on {serviceLabel(e.service)}</span>}
              </div>
            </div>
          </div>
        )}

        <div className="countdown" aria-live="assertive">
          {go ? (
            <div className="press-play">
              <LuPlay aria-hidden />
              <span className="display">Press play</span>
            </div>
          ) : session.state === "countdown" ? (
            <span key={secs} className="count-num display">
              {secs}
            </span>
          ) : (
            <span className="count-wait">
              {readyCount} of {active.length} ready
            </span>
          )}
        </div>

        {session.state === "lobby" && (
          <button className={`ready-btn${ready ? " on" : ""}`} onClick={toggleReady}>
            {ready ? (
              <>
                <LuCheck aria-hidden /> I’m ready
              </>
            ) : (
              "Tap when you’re ready"
            )}
          </button>
        )}
        {session.state === "countdown" && !go && (
          <button className="btn secondary" onClick={toggleReady}>
            Wait, not yet!
          </button>
        )}
      </div>

      <ul className="seats" aria-label="Who's here">
        {session.participants.map((p) => (
          <li
            key={p.member_id}
            className={`seat${p.ready ? " ready" : ""}${p.active ? "" : " away"}`}
            title={p.active ? (p.ready ? "Ready" : "Not ready") : "Away"}
          >
            <span className="seat-avatar">{p.display_name.slice(0, 1).toUpperCase()}</span>
            <span className="seat-name">{p.display_name}</span>
            <span className="seat-state">
              {!p.active ? "away" : p.ready ? "ready" : "not ready"}
            </span>
          </li>
        ))}
      </ul>

      {!isGuest && (
        <div className="row center sync-admin">
          {session.state === "playing" && (
            <>
              <button
                className="btn"
                onClick={() =>
                  act(() =>
                    api.post<SyncSession>(`${base(party.id)}/sessions/${session.id}/finish`, {
                      mark_watched: true,
                    }),
                  )
                }
              >
                <LuCheck aria-hidden /> We finished it
              </button>
              <button
                className="btn secondary"
                onClick={() =>
                  act(async () => {
                    setReady(false);
                    return api.post<SyncSession>(
                      `${base(party.id)}/sessions/${session.id}/reset`,
                    );
                  })
                }
              >
                <LuRotateCcw aria-hidden /> Sync again (after a pause)
              </button>
            </>
          )}
          <button
            className="btn ghost"
            onClick={() =>
              act(() => api.post<SyncSession>(`${base(party.id)}/sessions/${session.id}/cancel`))
            }
          >
            <LuX aria-hidden /> Call it off
          </button>
        </div>
      )}
    </section>
  );
}
