import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import Account from "./pages/Account";
import Admin from "./pages/Admin";
import Integrations from "./pages/Integrations";
import Join from "./pages/Join";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Parties from "./pages/Parties";
import Register from "./pages/Register";
import Deck from "./pages/party/Deck";
import PartyLayout from "./pages/party/PartyLayout";
import Random from "./pages/party/Random";
import Rankings from "./pages/party/Rankings";
import Settings from "./pages/party/Settings";
import Sync from "./pages/party/Sync";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/join/:token" element={<Join />} />

      <Route
        element={
          <ProtectedRoute allowGuest>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route path="/p/:partyId" element={<PartyLayout />}>
          <Route index element={<Navigate to="rankings" replace />} />
          <Route path="rankings" element={<Rankings />} />
          <Route path="deck" element={<Deck />} />
          <Route path="random" element={<Random />} />
          <Route path="sync" element={<Sync />} />
          <Route path="settings" element={<Settings />} />
        </Route>
      </Route>

      <Route
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route path="/parties" element={<Parties />} />
        <Route path="/account" element={<Account />} />
        <Route path="/integrations" element={<Integrations />} />
        <Route path="/admin" element={<Admin />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
