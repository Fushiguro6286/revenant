import { Link, Route, Routes, useParams } from "react-router-dom";
import { Epitaph } from "./screens/Epitaph";
import { Graveyard } from "./screens/Graveyard";
import { Landing } from "./screens/Landing";
import { Proof } from "./screens/Proof";
import { Recipe } from "./screens/Recipe";
import { Ritual } from "./screens/Ritual";
import { Zoo } from "./screens/Zoo";

function Placeholder({ name }: { name: string }) {
  const params = useParams();
  const suffix = Object.values(params).join(" / ");
  return (
    <main className="relative z-10 p-8">
      <h1 className="font-display text-2xl text-candle-400">{name}</h1>
      {suffix && <p className="font-mono text-bone-300">{suffix}</p>}
      <p className="mt-4 text-bone-300">Screen arrives in a later task.</p>
    </main>
  );
}

export function App() {
  return (
    <>
      <div className="fog" aria-hidden="true" />
      <nav className="relative z-10 flex gap-4 p-4 text-candle-400">
        <Link to="/">REVENANT</Link>
        <Link to="/graveyard">Graveyard</Link>
        <Link to="/zoo">Ghost Zoo</Link>
      </nav>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/graveyard" element={<Graveyard />} />
        <Route path="/ritual/:id" element={<Ritual />} />
        <Route path="/tomb/:id/epitaph" element={<Epitaph />} />
        <Route path="/tomb/:id/proof" element={<Proof />} />
        <Route path="/tomb/:id/recipe" element={<Recipe />} />
        <Route path="/zoo" element={<Zoo />} />
        <Route path="*" element={<Placeholder name="Not found" />} />
      </Routes>
    </>
  );
}