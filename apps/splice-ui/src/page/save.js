/** A board as one page, made in the browser: what ``board_page.fill`` does on a computer with HS, in the same format, so that one page reads both. */

const HTML = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#x27;" };

async function packed(bytes) {
  const zipped = new Uint8Array(await new Response(new Response(bytes).body.pipeThrough(new CompressionStream("gzip"))).arrayBuffer());
  let text = ""; for (let i = 0; i < zipped.length; i += 0x8000) text += String.fromCharCode(...zipped.subarray(i, i + 0x8000));
  return btoa(text);
}

/** The empty page with the board in it. Names in a board file are somebody else's text: none of it can end the place it stands in, or run. */
export async function fill(empty, board, model) {
  const said = JSON.stringify(board).replace(/</g, "\\u003c").replace(/[\u2028\u2029]/g, (c) => `\\u${c.charCodeAt(0).toString(16)}`);
  const put = { "HS-TITLE": String(board.title).replace(/[&<>"']/g, (c) => HTML[c]), "HS-BOARD": said, "HS-MODEL": await packed(model) };
  for (const mark of Object.keys(put)) if (empty.split(`>${mark}<`).length !== 2) throw new Error("The empty page is not as it should be.");
  return empty.replace(/>(HS-TITLE|HS-BOARD|HS-MODEL)</g, (_, mark) => `>${put[mark]}<`);
}

/** Hands ``board`` with its model (an address of a GLB) over as a file. ``empty``: where the empty page lies. */
export async function saveAsPage(board, model, empty) {
  const [page, glb] = await Promise.all([fetch(empty), fetch(model)]);
  if (!page.ok) throw new Error("The empty page could not be fetched.");
  const text = await fill(await page.text(), board, await glb.arrayBuffer());
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/html" }));
  a.download = `${board.from.replace(/\.kicad_pcb$/i, "").replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^[-.]+|[-.]+$/g, "") || "board"}.html`;
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
}
