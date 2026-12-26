import { Edge, Tabs, useKept } from "./ide.jsx";
import { Icon } from "./icons.jsx";

/**
 * The work and what stands round it: the work itself, under it a dock of tables one keeps an eye on, beside it the inspector. Every edge can be moved,
 * and stays where it was put. ``dock``: {tabs: [[key, name, count, tone]], at, onPick, body, tall}; ``strip``: a line under everything that is always there.
 */
export function Bay({ work, dock, side, sideName = "Inspector", strip, className = "", ...rest }) {
  const [right, setRight] = useKept("hs.ide.right", 340);
  const [flat, setFlat] = useKept("hs.ide.dock", 206);
  const [high, setHigh] = useKept("hs.ide.dock.tall", 330); // a long list keeps a height of its own
  const [low, setLow] = dock?.tall ? [high, setHigh] : [flat, setFlat];
  const [shut, setShut] = useKept("hs.ide.dock.shut", false);
  return (
    <div className={`ide-bay ${className}`} style={{ "--right": `${right}px`, "--dock": `${low}px` }} {...rest}>
      <div className="ide-left">
        <div className="ide-work">{work}</div>
        {dock && <>{!shut && <Edge label="Height of the dock" size={low} onSize={setLow} min={96} max={560} grow={-1} across />}
          <section className="ide-dock" data-shut={shut || undefined} aria-label="Dock"><Tabs label="Dock" tabs={dock.tabs} at={shut ? null : dock.at} onPick={(k) => { setShut(false); dock.onPick(k); }}>
            <button type="button" className="ide-icon" aria-label={shut ? "Open the dock" : "Close the dock"} aria-expanded={!shut} onClick={() => setShut(!shut)}><Icon name="down" size={14} className={shut ? "is-up" : ""} /></button></Tabs>
            {!shut && <div className="ide-dock-body" role="tabpanel" aria-label={dock.tabs.find(([k]) => k === dock.at)?.[1]} tabIndex={0}>{dock.body}</div>}</section></>}
        {strip}
      </div>
      {side && <><Edge label="Width of the inspector" size={right} onSize={setRight} min={260} max={620} grow={-1} /><section className="ide-inspect bd-side" aria-label={sideName}>{side}</section></>}
    </div>
  );
}
