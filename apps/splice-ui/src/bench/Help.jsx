import text from "../../../../docs/HOW_TO_USE.md?raw";
import { MapList } from "./DeviceMap.jsx";
import { Markdown } from "./markdown.jsx";

/** How to use HS, on one page. The words are those of docs/HOW_TO_USE.md, so there is one text to keep true. */
export function Help({ maps }) {
  return <div className="bd-page bd-help" data-testid="help"><Markdown text={text} top={0} /><MapList maps={maps} /></div>;
}
