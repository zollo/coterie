import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

// Signed-in users only. With `allowGuest`, a guest pass works too.
export default function ProtectedRoute({
  children,
  allowGuest = false,
}: {
  children: ReactNode;
  allowGuest?: boolean;
}) {
  const { user, guest, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="center-screen muted">Loading…</div>;
  if (user || (allowGuest && guest)) return <>{children}</>;
  if (guest) return <Navigate to={`/p/${guest.party_id}`} replace />;
  const next = encodeURIComponent(location.pathname + location.search);
  return <Navigate to={`/login?next=${next}`} replace />;
}
