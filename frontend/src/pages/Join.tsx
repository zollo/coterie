import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, setToken } from "../api/client";
import Logo from "../components/Logo";
import { useAuth } from "../context/AuthContext";
import { relTime } from "../lib/util";
import type { GuestSession, InvitePreview } from "../types";

// A magic link: guests pick a name and they're in; member links add your account.
export default function Join() {
  const { token = "" } = useParams();
  const { user, loading, setGuest, logout } = useAuth();
  const navigate = useNavigate();
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .get<InvitePreview>(`/api/invites/${encodeURIComponent(token)}`)
      .then(setPreview)
      .catch((err) => setError(err instanceof ApiError ? err.message : "This link doesn't work"));
  }, [token]);

  const joinGuest = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      // A guest pass is only used while signed out.
      if (user) {
        logout();
        setToken(null);
      }
      const g = await api.post<GuestSession>(`/api/invites/${encodeURIComponent(token)}/accept`, {
        display_name: name.trim(),
      });
      setGuest({
        token: g.access_token,
        party_id: g.party_id,
        expires_at: g.expires_at,
        name: g.member.display_name,
      });
      navigate(`/p/${g.party_id}/sync`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't join");
      setBusy(false);
    }
  };

  const joinMember = async () => {
    setError(null);
    setBusy(true);
    try {
      const r = await api.post<{ party_id: string }>(
        `/api/invites/${encodeURIComponent(token)}/accept`,
        {},
      );
      navigate(`/p/${r.party_id}`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't join");
      setBusy(false);
    }
  };

  const next = encodeURIComponent(`/join/${token}`);

  return (
    <div className="center-screen brand-backdrop">
      <div className="grain" aria-hidden />
      <div className="card ticket" style={{ width: "100%", maxWidth: 440 }}>
        <Link to="/" className="brand" style={{ marginBottom: 8 }}>
          <Logo size={36} />
          <span className="wordmark">Coterie</span>
        </Link>
        {error && <div className="alert error">{error}</div>}
        {!preview && !error && <p className="muted">Checking your ticket…</p>}
        {preview && (
          <>
            <div className="eyebrow">You're invited to</div>
            <h1 className="display">{preview.party_name}</h1>
            {!preview.valid ? (
              <div className="alert error">{preview.reason ?? "This link no longer works."}</div>
            ) : preview.role === "guest" ? (
              <form onSubmit={joinGuest}>
                <p className="muted small">
                  Join as a guest to see the rankings and sync up for movie night. No account
                  needed; your pass ends {relTime(preview.expires_at)}.
                </p>
                <div className="field">
                  <label htmlFor="gname">Your name</label>
                  <input
                    id="gname"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                    maxLength={80}
                    autoFocus
                  />
                </div>
                {user && (
                  <p className="muted small">
                    You're signed in as {user.display_name}; joining as a guest signs you out on
                    this device.
                  </p>
                )}
                <button className="btn block" disabled={busy || !name.trim()}>
                  {busy ? "Joining…" : "Take your seat"}
                </button>
              </form>
            ) : loading ? null : user ? (
              <>
                <p className="muted small">Join with your account, {user.display_name}.</p>
                <button className="btn block" disabled={busy} onClick={joinMember}>
                  {busy ? "Joining…" : "Join the party"}
                </button>
              </>
            ) : (
              <>
                <p className="muted small">Sign in or make an account to join.</p>
                <div className="row">
                  <Link className="btn" to={`/register?next=${next}`}>
                    Create an account
                  </Link>
                  <Link className="btn secondary" to={`/login?next=${next}`}>
                    Sign in
                  </Link>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
