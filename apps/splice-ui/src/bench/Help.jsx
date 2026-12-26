import text from "../../../../docs/HOW_TO_USE.md?raw";
import { MapList } from "./DeviceMap.jsx";
import { InTitle, useIde } from "./ide.jsx";
import { Markdown } from "./markdown.jsx";

/** How to use HS, on one page. The words are those of docs/HOW_TO_USE.md, so there is one text to keep true. */
export function Help({ maps }) {
  const { wide } = useIde();
  return <div className="bd-page bd-help" data-testid="help">{wide && <InTitle><h1>How to use Hardware Splicer</h1></InTitle>}<Markdown text={wide ? text.replace(/^# .*\n/, "") : text} top={0} /><MapList maps={maps} /></div>;
}
