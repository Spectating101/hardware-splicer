import text from "../../../../docs/HOW_TO_USE.md?raw";
import { Markdown } from "./markdown.jsx";

/** How to use HS, on one page. The words are those of docs/HOW_TO_USE.md, so there is one text to keep true. */
export function Help() {
  return <div className="bd-page bd-help" data-testid="help"><Markdown text={text} top={0} /></div>;
}
