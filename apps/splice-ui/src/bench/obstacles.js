/**
 * What stands between a draft and a finished design, for a person. HS's own failure lines are written for the designer
 * that has to correct them; here they are sorted into a few plain groups, and the instructions to the designer are left off.
 */
const GROUPS = [
  ["prices", "Prices and parts list", "to look up again", /^(price|bom|kit)\b/],
  ["program", "The program", "to correct", /^(controller\.sketch|behaviour|firmware|sketch)\b/],
  ["shape", "Shape and 3D model", "to correct", /^(form|model|enclosure|hinge|step|cad|fit|print|poses?)\b/],
  ["circuit", "Circuit and power", "to correct", /^(ecad|erc|drc|board|schematic|cable|harness|power|ngspice|circuit|thermal|surge|controller|function|net|pour)\b/],
  ["own", "Your own things", "to settle", /^(own|owned|salvage|donor)\b/],
  ["other", "Other checks", "to correct", /./],
];

const TAILS = [
  /[.;:]\s+(?:if a body has it|change the form, or say|say which body|say what the machine acts on|use hs_|draw (?:it|every|each)|give each the|hs tests what the client|hs cannot tell|make design\/|give size_mm|give the product's own|round it by).*$/i,
  /\s*\([^()]*(?:hs_[a-z]|machine\.json|vacuously)[^()]*\)/gi,
  /\s+in machine\.json(?:\s+[a-z_]+\.[a-z_.]+)?/gi,
];

const PRICE = [
  [/link was made up/, () => "The shop link was invented. No such product exists."],
  [/the link is dead/, () => "The shop page is gone."],
  [/no product at the link/, () => "The link leads to no product."],
  [/only .*(search|list of products|front page)/, () => "The link opens a shop, not this product."],
  [/bare chip/, () => "The link is for the bare chip, not a ready module with it."],
  [/another kind of thing/, () => "The link is for something else."],
  [/the price is (NT\$[\d.,]+), but (\S+) asks (NT\$[\d.,]+)/, (m) => `The design says ${m[1]}, ${m[2]} asks ${m[3].replace(/\.$/, "")}.`],
];

// what a line about one part says, and what it means to a person
const PART = [
  [/^it is in the parts list(?: and moves the machine)?, but nothing in the model shows it/, "Not drawn in the 3D model."],
  [/^only a plain box in the model/, "Drawn as a plain box, not in its real shape."],
  [/^say which body shows it/, "HS cannot tell which shape in the model is this part."],
];

const PAPERS = { "assembly.md": "the building steps", "test_procedure.md": "what to measure first", "electrical/power_path.cir": "the circuit of its supply", "machine.json": "the parts list" };
const WHOLE = [
  [/^kit: missing required deliverables: (.+)$/, (m) => `Not made yet: ${m[1].split(/,\s*/).map((f) => PAPERS[f] ?? f).join(", ")}.`],
  [/form\.md is missing/, "It is not written down which real product this follows, and why this form was chosen."],
  [/^form\.benchmark: name the one product/, "It does not name the real product it follows."],
  [/^model: say what the machine acts on/, "The 3D model does not show what the machine works on."],
];

// a file or a part number at the start keeps its own letters
const sentence = (t = "") => { const s = t.trim().replace(/[.;:,]+$/, ""); return !s ? "" : `${/^\S*[_./\d]/.test(s) ? s : `${s[0].toUpperCase()}${s.slice(1)}`}.`; };

/** Why a price does not hold, short. What HS wrote itself stays where none of the known reasons fits. */
export function whyPrice(why = "") {
  for (const [re, says] of PRICE) { const m = re.exec(why); if (m) return says(m); }
  return sentence(why.replace(/; HS cannot tell.*$/, ""));
}

function plain(text) {
  const head = /^([a-z_]+(?:\.[a-z_*]+)*)(?:\sline #\d+)?:\s+/i.exec(text);
  let t = head ? text.slice(head[0].length) : text;
  if (/^form\b/.test(text)) t = t.split(/;\s/)[0]; // the measure; the comparisons after it are in Beside real products
  for (const re of TAILS) t = t.replace(re, "");
  if (t.split("(").length > t.split(")").length) t = t.slice(0, t.lastIndexOf("("));
  if (head && /^missing\b/.test(t)) return sentence(`${head[1].split(".").pop().replace(/_(mm|g|w|v|c|ntd)$/, "").replace(/_/g, " ")} not given`);
  return sentence(t) || sentence(text);
}

function read(line) {
  const at = /\s*\((https?:\/\/[^\s)]+)\)\s*$/.exec(line);
  const text = at ? line.slice(0, at.index) : line;
  const link = at?.[1] ?? null;
  const cut = (name) => name.replace(/\.{3}$/, "…");
  const price = /^price:\s+(.+?):\s+((?:the (?:link|price)|there is|HS |no ).*)$/.exec(text);
  // a link that leads nowhere is no use to a person; one with another price on it is
  if (price) return { name: cut(price[1]), says: whyPrice(price[2]), link: price[2].startsWith("the price") ? link : null };
  const whole = WHOLE.find(([re]) => re.test(text));
  if (whole) return { name: null, says: typeof whole[1] === "function" ? whole[1](whole[0].exec(text)) : whole[1], link };
  const part = /^model:\s+(.+?):\s+((?:it is in|only a plain|say which).*)$/.exec(text);
  const says = part && PART.find(([re]) => re.test(part[2]));
  if (says) return { name: cut(part[1]), says: says[1], link };
  const rule = /^behaviour\s+r\d+\s+"(.+?)":\s+(?:does it:\s+)?(.*)$/.exec(text);
  if (rule) return { name: rule[1], says: sentence(rule[2]), link };
  const bom = /^bom\s+([^:#]+):\s+(.*)$/.exec(text);
  if (bom) return { name: bom[1], says: sentence(bom[2]), link };
  return { name: null, says: plain(text), link };
}

/** [{key, title, count, todo, items: [{name, says, link, more}]}], the groups in the order a person would take them. */
export function obstacles(failures = []) {
  const lines = failures.map((f) => (typeof f === "string" ? f : JSON.stringify(f)));
  const real = lines.filter((f) => !/^the acceptance suite exited with code/.test(f));
  if (!real.length) return lines.length ? [{ key: "other", title: "Other checks", todo: "to correct", count: 1, items: [{ name: null, says: "The full test run ended with an error before it could say what is wrong.", link: null, more: 0 }] }] : [];
  const drawn = real.some((f) => /^model: there is no 3D model/.test(f));
  const by = new Map();
  for (const line of real) {
    if (drawn && /^enclosure: missing/.test(line)) continue; // the same thing said twice
    const [key, title, todo] = GROUPS.find(([, , , re]) => re.test(line));
    if (!by.has(key)) by.set(key, { key, title, todo, count: 0, items: [] });
    const group = by.get(key);
    const item = read(line);
    group.count += 1;
    // five blocks of the same file with the same fault are one thing to correct
    const same = !item.name && group.items.find((o) => !o.name && o.says.replace(/\d+/g, "") === item.says.replace(/\d+/g, ""));
    if (same) same.more += 1; else group.items.push({ ...item, more: 0 });
  }
  return GROUPS.map(([key]) => by.get(key)).filter(Boolean);
}
