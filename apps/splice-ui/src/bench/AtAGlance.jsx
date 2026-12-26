import { Icon } from "./icons.jsx";

/** What a thing is in figures, each the way to what it counts. ``rows``: [[name, figure, tone, go]] */
export function Figures({ rows }) {
  return <ul className="ide-figures">{rows.filter(Boolean).map(([name, figure, tone, go]) => <li key={name} data-tone={tone || undefined}>{go ? <button type="button" onClick={go}><span>{name}</span><strong>{figure}</strong></button> : <div><span>{name}</span><strong>{figure}</strong></div>}</li>)}</ul>;
}

/** What one can do with it. ``items``: [[icon, name, go or address, why it cannot]] */
export function Do({ label = "What you can do", items }) {
  const rows = items.filter(Boolean); if (!rows.length) return null;
  return <div className="ide-do" role="group" aria-label={label}>{rows.map(([icon, name, go, not]) => (typeof go === "string" ? <a key={name} href={go} {...(go.startsWith("http") ? { target: "_blank", rel: "noreferrer noopener" } : { download: "" })}><Icon name={icon} size={15} />{name}</a>
    : <button key={name} type="button" disabled={!go} title={go ? undefined : not} onClick={go}><Icon name={icon} size={15} />{name}</button>))}</div>;
}

/** Puts a text into the person's hands as a file. */
export function save(name, text, type = "text/csv;charset=utf-8") {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
