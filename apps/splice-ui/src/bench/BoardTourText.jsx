/** Phones and machines without WebGL: the same tour as text. */
export function BoardTourText({ tour }) {
  if (!tour) return null;
  return (
    <div className="wb-tour-text">
      <p className="wb-tour-what">{tour.summary}</p>
      {(tour.stops ?? []).map((s) => (
        <section key={s.id}>
          <h3>{s.title}</h3>
          <p className="wb-tour-what">{s.what}</p>
          {s.why && <p className="wb-tour-why"><span>Why this way</span>{s.why}</p>}
        </section>
      ))}
    </div>
  );
}
