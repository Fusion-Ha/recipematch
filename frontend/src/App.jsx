import { useEffect, useState } from "react";
import { fetchAllergens, fetchRecommendations } from "./api.js";
import AllergenPicker from "./components/AllergenPicker.jsx";
import IngredientInput from "./components/IngredientInput.jsx";
import ResultCard from "./components/ResultCard.jsx";

const TIME_CHOICES = [10, 15, 20, 30, 45, 60, 90, 120];

export default function App() {
  const [ingredients, setIngredients] = useState([]);
  const [maxMinutes, setMaxMinutes] = useState(30);
  const [allergenList, setAllergenList] = useState([]);
  const [selectedAllergens, setSelectedAllergens] = useState([]);
  const [response, setResponse] = useState(null); // {results, note} after a search
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchAllergens()
      .then(setAllergenList)
      .catch((problem) => setError(problem.message));
  }, []);

  async function search(event) {
    event.preventDefault();
    setError("");
    setResponse(null);
    if (ingredients.length === 0) {
      setError("Add at least one ingredient.");
      return;
    }
    setLoading(true);
    try {
      setResponse(await fetchRecommendations(ingredients, maxMinutes, selectedAllergens));
    } catch (problem) {
      setError(problem.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <h1>RecipeMatch</h1>
      <p className="intro">Tell us what you have; we suggest recipes that fit your time and allergens.</p>

      <form onSubmit={search}>
        <IngredientInput ingredients={ingredients} onChange={setIngredients} />

        <label htmlFor="time">Maximum time</label>
        <select id="time" value={maxMinutes} onChange={(event) => setMaxMinutes(Number(event.target.value))}>
          {TIME_CHOICES.map((minutes) => (
            <option key={minutes} value={minutes}>
              {minutes} minutes
            </option>
          ))}
        </select>

        <AllergenPicker allergens={allergenList} selected={selectedAllergens} onChange={setSelectedAllergens} />

        <button type="submit" className="primary" disabled={loading}>
          {loading ? "Searching…" : "Search"}
        </button>
      </form>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {response && (
        <section>
          <p className="note">{response.note}</p>
          {response.results.length === 0 ? (
            <p>
              No recipe passes your time limit and allergen rules. Try a longer time or fewer allergens. When an
              allergen is declared, recipes with an ingredient of unknown allergen status are left out for safety.
            </p>
          ) : (
            response.results.map((recipe) => <ResultCard key={recipe.id} recipe={recipe} />)
          )}
        </section>
      )}
    </main>
  );
}
