import { useEffect, useRef } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Epitaph } from "./screens/Epitaph";
import { Graveyard } from "./screens/Graveyard";
import { Landing } from "./screens/Landing";
import { NotFound } from "./screens/NotFound";
import { Proof } from "./screens/Proof";
import { Recipe } from "./screens/Recipe";
import { Ritual } from "./screens/Ritual";
import { Zoo } from "./screens/Zoo";
import { FOCUS } from "./components/States";

const NAV = [
  { to: "/", label: "REVENANT", end: true },
  { to: "/graveyard", label: "Graveyard", end: false },
  { to: "/zoo", label: "Ghost Zoo", end: false },
] as const;

/** After a client-side navigation, move focus to the content so keyboard and screen-reader users start there. */
function useFocusOnNavigate() {
  const { pathname } = useLocation();
  const ref = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    ref.current?.focus({ preventScroll: false });
  }, [pathname]);
  return ref;
}

export function App() {
  const content = useFocusOnNavigate();
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <div className="fog" aria-hidden="true" />
      <nav aria-label="Primary" className="relative z-10 flex gap-4 p-4">
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.end}
            className={({ isActive }) =>
              `rounded px-1 text-candle-400 underline-offset-4 ${isActive ? "underline" : ""} ${FOCUS}`
            }
          >
            {n.label}
          </NavLink>
        ))}
      </nav>
      <div id="main" ref={content} tabIndex={-1}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/graveyard" element={<Graveyard />} />
          <Route path="/ritual/:id" element={<Ritual />} />
          <Route path="/tomb/:id/epitaph" element={<Epitaph />} />
          <Route path="/tomb/:id/proof" element={<Proof />} />
          <Route path="/tomb/:id/recipe" element={<Recipe />} />
          <Route path="/zoo" element={<Zoo />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </div>
    </>
  );
}
