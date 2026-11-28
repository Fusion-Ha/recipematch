import { useState } from "react";

/** Type one ingredient at a time; each one becomes a chip that a click removes. */
export default function IngredientInput({ ingredients, onChange }) {
  const [text, setText] = useState("");

  function add() {
    const name = text.trim();
    if (name && !ingredients.includes(name)) onChange([...ingredients, name]);
    setText("");
  }

  function onKeyDown(event) {
    if (event.key === "Enter") {
      event.preventDefault(); // Enter adds a chip; it must not submit the form
      add();
    }
  }

  return (
    <div>
      <label htmlFor="ingredient">Ingredients you have</label>
      <div className="row">
        <input
          id="ingredient"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder="e.g. chicken breast"
        />
        <button type="button" onClick={add}>
          Add
        </button>
      </div>
      <ul className="chips">
        {ingredients.map((name) => (
          <li key={name}>
            <button
              type="button"
              className="chip"
              onClick={() => onChange(ingredients.filter((item) => item !== name))}
              aria-label={`Remove ${name}`}
            >
              {name} ×
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
