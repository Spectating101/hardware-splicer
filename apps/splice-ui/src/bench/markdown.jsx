/**
 * A small Markdown reader for the kit documents a design ships (wiring, parameters, sequences, test procedures).
 * It builds React elements, never HTML strings: headings, paragraphs, lists, tables, fenced code, `code` and **bold**.
 * Anything else stays as its text.
 */

function inline(text, keyBase) {
  const out = [];
  const re = /(\*\*(?:[^*]|\*(?!\*))+\*\*|`[^`]+`)/g;
  let last = 0;
  let m;
  let k = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    out.push(tok.startsWith("`")
      ? <code key={`${keyBase}-${k++}`}>{tok.slice(1, -1)}</code>
      : <strong key={`${keyBase}-${k++}`}>{inline(tok.slice(2, -2), `${keyBase}-${k}b`)}</strong>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const cells = (line) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
const isRule = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);

export function parseMarkdown(src) {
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
      // an item runs on over indented lines; an unindented line that is not an item ends the list
      while (i < lines.length && lines[i].trim() && (li.test(lines[i]) || /^\s/.test(lines[i]))) {
        if (li.test(lines[i])) items.push(lines[i].replace(li, ""));
        else items[items.length - 1] += ` ${lines[i].trim()}`;
        i += 1;
      }
      blocks.push({ type: "list", ordered, items });
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\s*([-*]|\d+[.)])\s|\s*(-{3,}|\*{3,}|_{3,})\s*$)/.test(lines[i])
      && !(lines[i].trim().startsWith("|") && i + 1 < lines.length && isRule(lines[i + 1]))) para.push(lines[i++].trim());
    blocks.push({ type: "para", text: para.join(" ") });
  }
  return blocks;
}

export function Markdown({ text, className = "" }) {
  const blocks = parseMarkdown(text);
  return (
    <div className={`wb-md ${className}`}>
      {blocks.map((b, n) => {
        if (b.type === "heading") {
          const Tag = `h${Math.min(6, b.level + 2)}`;
          return <Tag key={n}>{inline(b.text, n)}</Tag>;
        }
        if (b.type === "rule") return <hr key={n} />;
        if (b.type === "code") return <pre key={n} className="wb-md-code"><code>{b.text}</code></pre>;
        if (b.type === "table") {
          return (
            <div key={n} className="wb-md-table">
              <table className="wb-table">
                <thead><tr>{b.head.map((c, k) => <th key={k}>{inline(c, `${n}h${k}`)}</th>)}</tr></thead>
                <tbody>{b.rows.map((r, rk) => <tr key={rk}>{r.map((c, k) => <td key={k}>{inline(c, `${n}r${rk}c${k}`)}</td>)}</tr>)}</tbody>
              </table>
            </div>
          );
        }
        if (b.type === "list") {
          const Tag = b.ordered ? "ol" : "ul";
          return <Tag key={n}>{b.items.map((it, k) => <li key={k}>{inline(it, `${n}i${k}`)}</li>)}</Tag>;
        }
        return <p key={n}>{inline(b.text, n)}</p>;
      })}
    </div>
  );
}
