/** One checkbox per allergen group; `selected` holds the codes that are ticked. */
export default function AllergenPicker({ allergens, selected, onChange }) {
  function toggle(code) {
    onChange(selected.includes(code) ? selected.filter((item) => item !== code) : [...selected, code]);
  }

  return (
    <fieldset>
      <legend>Allergens to avoid</legend>
      <div className="allergens">
        {allergens.map(({ code, name }) => (
          <label key={code} className="check">
            <input type="checkbox" checked={selected.includes(code)} onChange={() => toggle(code)} />
            {name}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
