// Calls to the RecipeMatch API. In development Vite forwards these paths to the FastAPI server.

/** Read the response body as JSON, or return an empty object when there is none. */
async function readJson(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

/** Turn the API's error body into one readable sentence. */
function errorMessage(body, status) {
  const detail = body.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    // FastAPI validation errors: one entry per invalid field, each with a "msg".
    return detail.map((item) => item.msg).join("; ");
  }
  return `The server answered with an error (${status}).`;
}

/** The 14 allergen groups as [{code, name}]. */
export async function fetchAllergens() {
  const response = await fetch("/allergens");
  if (!response.ok) throw new Error("Could not load the allergen list.");
  return response.json();
}

/** The top recipes for the user's ingredients: {results, note}. Throws Error(message) when the
 *  input is invalid or the server cannot be reached. */
export async function fetchRecommendations(ingredients, maxMinutes, allergens) {
  let response;
  try {
    response = await fetch("/recommend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ingredients, max_minutes: maxMinutes, allergens }),
    });
  } catch {
    throw new Error("Cannot reach the RecipeMatch server. Is it running?");
  }
  const body = await readJson(response);
  if (!response.ok) throw new Error(errorMessage(body, response.status));
  return body;
}
