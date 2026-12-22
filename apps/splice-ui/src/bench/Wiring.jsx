/** Which part goes to which pin, from the design's own declaration. Nothing here is guessed: a pin whose direction or
    level the design does not say is listed without one. */
const GROUPS = [
  ["in", "low", "The board reads these. Each one pulls its pin to GND."],
  ["in", "high", "The board reads these. Each one lets its pin go high."],
  ["in", "voltage", "The board measures the voltage on these."],
  ["in", null, "The board reads these."],
  ["out", "high", "The board switches these. On when the pin is high."],
  ["out", "low", "The board switches these. On when the pin is low."],
  [null, null, "Also connected."],
];
const cap = (t) => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const by = (a, b) => (/^A/.test(a.pin) - /^A/.test(b.pin)) || Number(a.pin.replace("A", "")) - Number(b.pin.replace("A", ""));

function Wire({ way, colour }) {
  return (
    <svg className={`bd-wire is-${way || "either"}`} data-colour={colour || undefined} viewBox="0 0 64 12" aria-hidden="true" focusable="false">
      <path className="bd-wire-edge" d="M0 6H64" /><path d="M0 6H64" />
      {way && <path className="bd-wire-way" d={way === "in" ? "M38 1.5 30 6l8 4.5z" : "M28 1.5 36 6l-8 4.5z"} />}
    </svg>
  );
}

/** The first pins of a design, small: what a card shows where there is no picture. */
export function PinGlance({ pins }) {
  return <ul className="bd-glance" aria-hidden="true">{[...pins].sort(by).map((p) => <li key={`${p.pin} ${p.what}`}><b>{p.pin}</b><Wire way={p.way} /><span>{cap(p.what)}</span></li>)}</ul>;
}

function Board({ controller: c, several }) {
  const groups = GROUPS.map(([way, on, says]) => ({ says, way, pins: c.pins.filter((p) => (p.way ?? null) === way && (p.on ?? null) === on).sort(by) })).filter((g) => g.pins.length);
  return (
    <table className="bd-pins">
      <caption>{several ? `${cap(c.name)}: ${c.board}` : c.board}</caption>
      <thead className="sr-only"><tr><th scope="col">Pin</th><th scope="col">Direction</th><th scope="col">What it is for</th></tr></thead>
      {groups.map((g) => (
        <tbody key={g.says}>
          <tr className="bd-pins-group"><td /><th scope="rowgroup" colSpan={2}>{g.says}</th></tr>
          {g.pins.map((p) => (
            <tr key={`${p.pin} ${p.signal}`}>
              <th scope="row">{p.pin}{p.also && <small>{p.also}</small>}</th>
              <td className="bd-pins-wire"><Wire way={p.way} colour={p.to?.colour} /><span className="sr-only">{p.way === "in" ? "into the board" : p.way === "out" ? "out of the board" : ""}</span></td>
              <td>{cap(p.what)}{p.to && <small>{[p.to.part, p.to.terminal && `terminal ${p.to.terminal}`, p.to.colour && `${p.to.colour} wire`].filter(Boolean).join(", ")}</small>}</td>
            </tr>))}
        </tbody>))}
      {c.tells?.length > 0 && <tbody><tr className="bd-pins-group"><td /><th scope="rowgroup" colSpan={2}>Over its cable, not a pin.</th></tr>
        <tr><th scope="row">USB</th><td className="bd-pins-wire"><Wire way="out" /><span className="sr-only">out of the board</span></td>
          <td><details><summary>{c.tells.length === 1 ? cap(c.tells[0]) : `${c.tells.length} things it tells the phone or computer`}</summary>
            <ul>{c.tells.map((t) => <li key={t}>{cap(t)}</li>)}</ul></details></td></tr></tbody>}
    </table>
  );
}

export function Wiring({ wiring, hasBoard }) {
  if (!wiring?.controllers?.length) return null;
  const { controllers, wires } = wiring;
  return (
    <section className="bd-wiring" id="bd-wiring" aria-labelledby="bd-wiring-title">
      <h3 id="bd-wiring-title">Wiring</h3>
      <p className="bd-quiet">Which part goes to which pin, as the design declares it. {hasBoard ? "The design has its own circuit board, so follow its schematic for what the board already joins."
        : wires.length ? "Power and ground are in the full list of wires." : "Power and ground are in the steps below."}</p>
      {controllers.map((c) => <Board key={c.name} controller={c} several={controllers.length > 1} />)}
      {wires.length > 0 && <details className="bd-wires"><summary>Every wire, one by one ({wires.length})</summary>
        <div className="wb-table-scroll"><table className="wb-table"><thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Wire</th></tr></thead>
          <tbody>{wires.map((w, i) => <tr key={i}>{[w.from, w.to].map((e, n) => <td key={n}>{e.part}<small>{e.terminal}</small></td>)}
            <td>{w.colour ? <span className="bd-wire-name"><Wire colour={w.colour} />{w.colour}</span> : "any"}</td></tr>)}</tbody></table></div></details>}
    </section>
  );
}
