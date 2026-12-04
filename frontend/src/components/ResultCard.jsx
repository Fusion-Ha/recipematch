/** One recommended recipe: name, time, the ingredients the user has and the ones still needed. */
export default function ResultCard({ recipe }) {
  const { name, minutes, used, missing } = recipe;
  return (
    <article className="card">
      <h3>{name}</h3>
      <p className="time">{minutes} minutes</p>
      <p>
        <strong>You have:</strong> {used.length > 0 ? used.join(", ") : "none of the listed ingredients"}
      </p>
      <p>
        <strong>You need:</strong> {missing.length > 0 ? missing.join(", ") : "nothing else"}
      </p>
    </article>
  );
}
