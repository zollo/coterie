import type { ReactNode } from "react";
import { LuBot, LuClapperboard, LuShield, LuUser } from "react-icons/lu";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import Logo from "./Logo";

const TABS: { to: string; label: string; icon: ReactNode }[] = [
  { to: "/parties", label: "Parties", icon: <LuClapperboard aria-hidden /> },
  { to: "/integrations", label: "AI tools", icon: <LuBot aria-hidden /> },
  { to: "/account", label: "Account", icon: <LuUser aria-hidden /> },
];

export default function Layout() {
  const { user, guest, logout } = useAuth();
  const navigate = useNavigate();
  const tabs = guest
    ? []
    : user?.is_admin
      ? [...TABS, { to: "/admin", label: "Admin", icon: <LuShield aria-hidden /> }]
      : TABS;

  return (
    <>
      <div className="grain" aria-hidden />
      <nav className="app-nav">
        <NavLink to={guest ? `/p/${guest.party_id}` : "/parties"} className="brand">
          <Logo size={30} />
          <span className="wordmark">Coterie</span>
        </NavLink>
        <div className="links">
          {tabs.map((t) => (
            <NavLink key={t.to} to={t.to}>
              {t.label}
            </NavLink>
          ))}
        </div>
        <div className="spacer" />
        <span className="user">
          {user?.display_name || user?.email}
          {guest && `${guest.name} · guest`}
        </span>
        <button
          className="btn secondary small"
          onClick={() => {
            logout();
            navigate(guest ? "/" : "/login");
          }}
        >
          {guest ? "Leave" : "Sign out"}
        </button>
      </nav>
      <Outlet />
      {tabs.length > 0 && (
        <nav className="tabbar" aria-label="Main">
          {tabs.map((t) => (
            <NavLink key={t.to} to={t.to}>
              <span className="ico">{t.icon}</span>
              {t.label}
            </NavLink>
          ))}
        </nav>
      )}
    </>
  );
}
