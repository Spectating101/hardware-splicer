import "./shell.css";
import { Icon } from "./icons.jsx";

/** The one bar of the product: it is the same on every page, and everything else is inside a project. */
export function TopBar({ here, onProjects, onExamples, onHelp, onNew, note }) {
  return (
    <header className="hs-bar">
      <button type="button" className="hs-bar-mark" aria-label="Hardware Splicer, start page" onClick={onProjects}><span aria-hidden="true">HS</span></button>
      <nav aria-label="Main">
        <button type="button" aria-current={here === "home" ? "page" : undefined} onClick={onProjects}>My projects</button>
        <button type="button" aria-current={here === "examples" ? "page" : undefined} onClick={onExamples}>Examples</button>
        {onHelp && <button type="button" aria-current={here === "help" ? "page" : undefined} onClick={onHelp}>Help</button>}
      </nav>
      {note && <span className="hs-bar-note" role="status">{note}</span>}
      <button type="button" className="hs-bar-new" onClick={onNew}><Icon name="plus" size={14} /> New</button>
    </header>
  );
}
