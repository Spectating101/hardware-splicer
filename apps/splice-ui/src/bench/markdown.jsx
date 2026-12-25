/**
 * A small Markdown reader for the kit documents a design ships (wiring, parameters, sequences, test procedures).
 * It builds React elements, never HTML strings: headings, paragraphs, lists, tables, fenced code, `code`, **bold**, *slanted*,
 * links and pictures.
 * Anything else stays as its text.
 */

const MARKS = /(\*\*(?:[^*]|\*(?!\*))+\*\*|`[^`]+`|!?\[[^\]]*\]\((?:[^()\s]|\([^()\s]*\))+(?:\s+"[^"]*")?\)|(?<![\w*])\*[^\s*](?:[^*]*[^\s*])?\*(?![\w*]))/g;
const LINK = /^(!?)\[([^\]]*)\]\((\S+?)(?:\s+"[^"]*")?\)$/;

/** The words of a line without its marks. */
export const plainText = (text) => text.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[*`]/g, "");

/** ``links(href)`` gives the attributes of a link, or null where there is nothing to open; without it only web links are links.
    ``links.words(text)``, where given, finds what plain words name: a list of texts and of {says, to}. */
const web = (href) => (/^https?:\/\//i.test(href) ? { href, target: "_blank", rel: "noreferrer noopener" } : null);

/** A piece of plain text, with what it names made into something to press. */
export function named(text, links, key = "w") {
  if (!links?.words) return [text];
  return links.words(text).map((w, i) => (typeof w === "string" ? w : w.to.href ? <a key={`${key}${i}`} {...w.to}>{w.says}</a>
    : <button key={`${key}${i}`} type="button" className="bd-link" {...w.to}>{w.says}</button>));
}

function inline(text, keyBase, links = web) {
  const out = [];
  let last = 0;
  let k = 0;
  for (const m of text.matchAll(MARKS)) {
    if (m.index > last) out.push(...named(text.slice(last, m.index), links, `${keyBase}t${k}`));
    const tok = m[0];
    const key = `${keyBase}-${k++}`;
    const link = LINK.exec(tok);
    if (link) {
      const { picture, ...to } = links(link[3]) ?? {};
      if (link[1]) out.push(picture ? <a key={key} className="wb-md-picture" {...to}><img src={picture} alt={link[2]} loading="lazy" /></a> : link[2]);
      else out.push(to.href ? <a key={key} {...to}>{inline(link[2], `${key}l`, links)}</a> : <span key={key}>{inline(link[2], `${key}l`, links)}</span>);
    } else if (tok.startsWith("`")) {
      const { picture: _picture, ...to } = (/^[\w./-]+\.\w+$/.test(tok.slice(1, -1)) && links !== web && links(tok.slice(1, -1))) || {};
      out.push(to.href ? <a key={key} {...to}><code>{tok.slice(1, -1)}</code></a> : <code key={key}>{tok.slice(1, -1)}</code>);
    } else if (tok.startsWith("**")) out.push(<strong key={key}>{inline(tok.slice(2, -2), `${key}b`, links)}</strong>);
    else out.push(<em key={key}>{inline(tok.slice(1, -1), `${key}e`, links)}</em>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(...named(text.slice(last), links, `${keyBase}e`));
  return out;
}

const cells = (line) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
const isRule = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);

export function parseMarkdown(src) {
  src = String(src ?? "").replace(/(```[\s\S]*?(?:```|$))|<!--[\s\S]*?-->/g, (_, code) => code ?? ""); // a design marks its figures with comments; they are for HS
  const lines = String(src ?? "").replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i += 1; continue; }
    if (line.startsWith("```")) {
      const body = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith("```")) body.push(lines[i++]);
      i += 1;
      blocks.push({ type: "code", text: body.join("\n") });
      continue;
    }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { blocks.push({ type: "rule" }); i += 1; continue; }
    const h = /^(#{1,6})\s+(.*)$/.exec(line);
    if (h) { blocks.push({ type: "heading", level: h[1].length, text: h[2] }); i += 1; continue; }
    if (line.trim().startsWith("|") && i + 1 < lines.length && isRule(lines[i + 1])) {
      const head = cells(line);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++]));
      blocks.push({ type: "table", head, rows });
      continue;
    }
    const li = /^\s*([-*]|\d+[.)])\s+/;
    if (li.test(line)) {
      const ordered = /^\s*\d/.test(line);
      const items = [];
      const deep = line.search(/\S/);
      // an item runs on over indented lines; an unindented line that is not an item ends the list. A list set further in belongs to its item
      while (i < lines.length && lines[i].trim() && (li.test(lines[i]) || /^\s/.test(lines[i]))) {
        const at = lines[i].search(/\S/);
        if (li.test(lines[i]) && items.length && at > deep + 1) {
          const inner = [];
          while (i < lines.length && lines[i].trim() && lines[i].search(/\S/) > deep + 1) inner.push(lines[i++].slice(at));
          const last = items[items.length - 1];
          items[items.length - 1] = { text: last.text ?? last, inside: [...(last.inside ?? []), ...parseMarkdown(inner.join("\n"))] };
          continue;
        }
        if (li.test(lines[i])) items.push(lines[i].replace(li, ""));
        else if (items[items.length - 1].inside) items[items.length - 1].inside.push({ type: "para", text: lines[i].trim() });
        else items[items.length - 1] += ` ${lines[i].trim()}`;
        i += 1;
      }
      blocks.push({ type: "list", ordered, ...(ordered ? { start: Number(/\d+/.exec(line)[0]) } : {}), items });
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\s*([-*]|\d+[.)])\s|\s*(-{3,}|\*{3,}|_{3,})\s*$)/.test(lines[i])
      && !(lines[i].trim().startsWith("|") && i + 1 < lines.length && isRule(lines[i + 1]))) para.push(lines[i++].trim());
    blocks.push({ type: "para", text: para.join(" ") });
  }
  return blocks;
}

function Blocks({ blocks, links, top }) {
  const inside = (t, key) => inline(t, key, links);
  return blocks.map((b, n) => {
    if (b.type === "heading") {
      const Tag = `h${Math.min(6, b.level + top)}`;
      return <Tag key={n} data-block={n}>{inside(b.text, n)}</Tag>;
    }
    if (b.type === "rule") return <hr key={n} />;
    if (b.type === "code") return <pre key={n} className="wb-md-code"><code>{b.text}</code></pre>;
    if (b.type === "table") {
      return (
        <div key={n} className="wb-md-table">
          <table className="wb-table">
            <thead><tr>{b.head.map((c, k) => <th key={k}>{inside(c, `${n}h${k}`)}</th>)}</tr></thead>
            <tbody>{b.rows.map((r, rk) => <tr key={rk}>{r.map((c, k) => <td key={k}>{inside(c, `${n}r${rk}c${k}`)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      );
    }
    if (b.type === "list") {
      const Tag = b.ordered ? "ol" : "ul";
      return <Tag key={n} start={b.ordered && b.start !== 1 ? b.start : undefined}>{b.items.map((it, k) => <li key={k}>{inside(it.text ?? it, `${n}i${k}`)}
        {it.inside && <Blocks blocks={it.inside} links={links} top={top} />}</li>)}</Tag>;
    }
    return <p key={n}>{inside(b.text, n)}</p>;
  });
}

/** ``top`` is how many levels a document's own headings go down by, to sit under those of the page it is read on. */
export function Markdown({ text, className = "", links, top = 2 }) {
  return <div className={`wb-md ${className}`}><Blocks blocks={parseMarkdown(text)} links={links} top={top} /></div>;
}
