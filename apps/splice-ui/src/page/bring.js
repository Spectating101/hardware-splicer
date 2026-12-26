/** What somebody may bring: a file from their computer or a link to one, and what is said where it cannot be a board. */

export const MOST = 25_000_000; // bytes: what is larger takes a browser minutes, and more memory than it gets
const OTHER = {
  kicad_sch: "That is the schematic. Take the board beside it: its name ends in .kicad_pcb.",
  kicad_pro: "That is the project file. Take the board beside it: its name ends in .kicad_pcb.",
  sch: "That is a schematic. Take the board beside it: its name ends in .kicad_pcb.",
  zip: "That is a packed folder. Unpack it and take the file that ends in .kicad_pcb.",
  brd: "That is a board of Eagle or of a very old KiCad. Open it in KiCad, save it, and bring the .kicad_pcb file.",
  pcbdoc: "That is an Altium board. Open it in KiCad, save it, and bring the .kicad_pcb file.",
};
/** An error whose words are for the person in front of the page. */
export class Plain extends Error {}
const large = (bytes) => `This board is ${Math.round(bytes / 1e6)} MB. This page opens boards of up to ${MOST / 1e6} MB.`;

/** Why a file is not opened, or "". Said before it is read. */
export function refused({ name, size }) {
  const end = /\.([^.]+)$/.exec(name)?.[1].toLowerCase();
  if (end !== "kicad_pcb") return OTHER[end] ?? (/^g(br|tl|bl|to|bo|ts|bs|ko)$|^drl$/.test(end ?? "") ? "That is a file for the factory: it has the copper, but not the parts. Bring the .kicad_pcb file." : "That is not a KiCad board. The name of a board ends in .kicad_pcb.");
  return !size ? "This file is empty." : size > MOST ? large(size) : "";
}

/** Where a board of a link lies: {url, host, name}, or {failed}. A page of GitHub that shows a file stands for the file. */
export function addressOf(text) {
  let u = null; const said = String(text ?? "").trim();
  try { u = new URL(/^[\w-]+(\.[\w-]+)+\//.test(said) ? `https://${said}` : said); } catch { return { failed: "That is not a link." }; }
  if (u.protocol !== "https:" || u.username || u.password) return { failed: "The link has to begin with https://" };
  const shown = u.hostname === "github.com" && /^\/([^/]+\/[^/]+)\/(?:blob|raw)\/(.+)$/.exec(u.pathname);
  if (shown) u = new URL(`https://raw.githubusercontent.com/${shown[1]}/${shown[2]}`);
  if (!/\.kicad_pcb$/i.test(u.pathname)) return { failed: "The link has to lead to a file that ends in .kicad_pcb." };
  u.hash = "";
  let name = u.pathname.split("/").at(-1); try { name = decodeURIComponent(name); } catch { /* it stays as it is written */ }
  return { url: u.href, host: u.hostname, name };
}

/** The bytes of a board that lies at ``address``. No more than MOST of them are taken, whatever the other side says. */
export async function fetched({ url, host }, signal, get = fetch) {
  let res;
  try { res = await get(url, { signal, credentials: "omit", referrerPolicy: "no-referrer" }); } catch (err) {
    if (signal?.aborted) throw err;
    throw new Plain(`${host} cannot be reached, or does not let other pages read its files. Download the board and drop it here.`);
  }
  if (!res.ok) throw new Plain(res.status === 404 ? `There is no such file at ${host}.` : `${host} did not give the file (${res.status}).`);
  if (Number(res.headers.get("content-length")) > MOST) { res.body?.cancel(); throw new Plain(large(Number(res.headers.get("content-length")))); }
  const from = res.body.getReader(); const pieces = []; let got = 0;
  for (;;) {
    const { done, value } = await from.read(); if (done) break;
    got += value.length; if (got > MOST) { from.cancel(); throw new Plain(`This board is larger than ${MOST / 1e6} MB, which is the most this page opens.`); }
    pieces.push(value);
  }
  const all = new Uint8Array(got); let at = 0; for (const p of pieces) { all.set(p, at); at += p.length; }
  return all.buffer;
}
