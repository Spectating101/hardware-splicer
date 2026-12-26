import { Icon } from "./icons.jsx";
import { READS } from "./projectLinks.js";

const last = (p) => p.split("/").pop();

/** The papers of a project, one press from the work; everything else it is made of is one page further. */
export function FileTree({ files = [], docs = [], at, onRead, onAll }) {
  const names = new Map(docs.map((d) => [d.path, d.name]));
  const reads = files.filter((f) => READS.test(f.path) && (names.has(f.path) || f.kind === "document")).sort((a, b) => names.has(b.path) - names.has(a.path)).slice(0, 12);
  if (!files.length) return null;
  return <section className="ide-files" aria-label="Files"><h2>Files<small>{files.length}</small></h2><ul>
    {reads.map((f) => <li key={f.path}><button type="button" className="ide-row" aria-current={f.path === at ? "true" : undefined} title={f.path} onClick={() => onRead?.(f.path)}><Icon name="file" size={14} /><span>{names.get(f.path) ?? last(f.path)}</span></button></li>)}
    <li><button type="button" className="ide-row" onClick={onAll}><Icon name="projects" size={14} /><span>All files</span></button></li></ul></section>;
}
