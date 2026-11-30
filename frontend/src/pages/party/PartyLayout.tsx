import { useCallback, useEffect, useState } from "react";
import { LuClapperboard, LuDices, LuListOrdered, LuSettings, LuTimer } from "react-icons/lu";
import { NavLink, Outlet, useParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type { Party, PublicConfig, SyncSession } from "../../types";
import { base, type PartyCtx } from "./context";

const DEFAULT_CONFIG: PublicConfig = {
  tmdb_enabled: false,
  notion_api_enabled: false,
  plex_shared: false,
  registration_enabled: true,
  max_import_kb: 2048,
  max_guest_link_hours: 336,
};

export default function PartyLayout() {
  const { partyId = "" } = useParams();
  const [party, setParty] = useState<Party | null>(null);
  const [config, setConfig] = useState<PublicConfig>(DEFAULT_CONFIG);
  const [error, setError] = useState<string | null>(null);
  const [syncOpen, setSyncOpen] = useState(false);

  const reload = useCallback(async () => {
    try {
      setParty(await api.get<Party>(base(partyId)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load this party");
    }
  }, [partyId]);

  useEffect(() => {
    setParty(null);
    setError(null);
    void reload();
    api.get<PublicConfig>("/api/config").then(setConfig).catch(() => {});
  }, [reload]);

  // Light up the Sync tab while a sync is open, so nobody misses it.
  useEffect(() => {
    let stop = false;
    const check = () =>
      api
        .get<SyncSession | null>(`${base(partyId)}/sessions/current`)
        .then((s) => !stop && setSyncOpen(!!s))
        .catch(() => {});
    void check();
    const t = window.setInterval(check, 15000);
    return () => {
      stop = true;
      window.clearInterval(t);
    };
  }, [partyId]);

  if (error) return <div className="page"><div className="alert error">{error}</div></div>;
  if (!party) return <div className="center-screen muted">Loading…</div>;

  const isGuest = party.me.role === "guest";
  // Admins can manage any party, as if they led it.
  const isLeader = party.me.role === "leader" || party.can_manage;
  const tabs = [
    { to: "rankings", label: "Rankings", icon: <LuListOrdered aria-hidden /> },
    ...(isGuest
      ? []
      : [
          { to: "deck", label: "Deck", icon: <LuClapperboard aria-hidden /> },
          { to: "random", label: "Random", icon: <LuDices aria-hidden /> },
        ]),
    { to: "sync", label: "Sync", icon: <LuTimer aria-hidden />, live: syncOpen },
    ...(isGuest ? [] : [{ to: "settings", label: "Settings", icon: <LuSettings aria-hidden /> }]),
  ];
  const ctx: PartyCtx = { party, config, reload, isLeader, isGuest };

  return (
    <div className="page wide">
      <header className="party-head">
        <div className="eyebrow">Now showing</div>
        <h1 className="display marquee-title">{party.name}</h1>
      </header>
      {party.admin_view && (
        <div className="alert info">
          You're managing this party as an admin. You can change anything here, but you aren't
          a member, so you can't score, vote or join a sync.
        </div>
      )}
      <nav className="party-tabs" aria-label="Party">
        {tabs.map((t) => (
          <NavLink key={t.to} to={t.to}>
            {t.icon}
            <span>{t.label}</span>
            {"live" in t && t.live && <span className="live-dot" aria-label="open" />}
          </NavLink>
        ))}
      </nav>
      <Outlet context={ctx} />
    </div>
  );
}
