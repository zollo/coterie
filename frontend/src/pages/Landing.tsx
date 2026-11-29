import { LuClapperboard, LuDices, LuListOrdered, LuTimer } from "react-icons/lu";
import { Link, Navigate } from "react-router-dom";
import Logo from "../components/Logo";
import { useAuth } from "../context/AuthContext";

const FEATURES = [
  {
    icon: <LuListOrdered aria-hidden />,
    title: "Rankings",
    text: "Everyone scores what you watched from 0 (fell asleep) to 10 (greatest of all time). TV goes season by season.",
  },
  {
    icon: <LuClapperboard aria-hidden />,
    title: "The Deck",
    text: "One shared queue for what's next. Anyone can add to it, and upvotes float the favorites up.",
  },
  {
    icon: <LuDices aria-hidden />,
    title: "Random Select",
    text: "Can't decide? Draw from the deck, or find something new on your services that nobody has seen.",
  },
  {
    icon: <LuTimer aria-hidden />,
    title: "Sync",
    text: "Everyone taps ready, a countdown rolls, and you all hit play at the same moment. Wherever you are.",
  },
];

export default function Landing() {
  const { user, guest, loading } = useAuth();
  if (!loading && user) return <Navigate to="/parties" replace />;
  if (!loading && guest) return <Navigate to={`/p/${guest.party_id}`} replace />;

  return (
    <div className="landing">
      <div className="grain" aria-hidden />
      <header className="landing-hero">
        <div className="marquee-lights" aria-hidden />
        <Logo size={88} />
        <h1 className="display">Coterie</h1>
        <p className="tagline">Rank, queue and sync movie night with your people.</p>
        <div className="row center">
          <Link to="/register" className="btn big">
            Start a party
          </Link>
          <Link to="/login" className="btn secondary big">
            Sign in
          </Link>
        </div>
      </header>
      <section className="feature-grid">
        {FEATURES.map((f) => (
          <div className="feature" key={f.title}>
            <span className="feature-icon">{f.icon}</span>
            <h3>{f.title}</h3>
            <p>{f.text}</p>
          </div>
        ))}
      </section>
      <footer className="landing-foot muted small">
        Got a magic link? Just open it. No account needed to join a sync as a guest.
      </footer>
    </div>
  );
}
