import { createContext, useContext } from "react";

export const DeskContext = createContext(null);

/** The parts a finding is about, each one press away. Nothing where the page has no model beside it. */
export function About({ says }) {
  const desk = useContext(DeskContext);
  const fault = desk?.faults.find((f) => f.says === says);
  const on = (fault?.on ?? []).map((k) => desk.model.devices.find((d) => d.key === k) ?? desk.model.parts.find((p) => p.key === k)).filter(Boolean);
  if (!on.length) return null;
  return <span className="dk-about">On: {on.map((x, i) => <span key={x.key}><button type="button" className="bd-link" onClick={(e) => { e.stopPropagation(); desk.pick(x.key); }}>{x.name.length > 48 ? x.name.split(",")[0] : x.name}</button>{i < on.length - 1 && ", "}</span>)}</span>;
}
