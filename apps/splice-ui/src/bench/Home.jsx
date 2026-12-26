import { PickFile } from "./Dropped.jsx";
import { HaveItLookedUp, MapList, mapAddress } from "./DeviceMap.jsx";
import { useEffect, useRef, useState } from "react";
import { cardUrl, claudeDesigner, claudeFloor, getAgents, letClaudeDesign, lookUpSalvage, outlinedUrl, startBuild } from "./buildsApi.js";
import { ago, draftSays, stands } from "./buildWords.js";
import { faceOf, families } from "./versions.js";
import { EXAMPLES } from "./buildExamples.js";
import { FittedPicture } from "./FittedPicture.jsx";
import { pictureUrl as repairPicture } from "./repairApi.js";
import "./repair.css";
import { Standing } from "./Frame.jsx";
import { Icon } from "./icons.jsx";
import { PinGlance } from "./Wiring.jsx";
import { Card, ExampleGrid, exampleCards } from "./Examples.jsx";
import { nameOf } from "./Explorer.jsx";
import { SavedProjects } from "../projectSession/SavedProjects.jsx";

const DRAFT = "hs.build.draft.v1";
const EMPTY = { goal: "", have: [{ name: "", condition: "" }], budget: "" };
const GIVES = { used_whole: "itself, used whole", drive_motors: "drive motors", drive_motors_encoded: "motors with encoders", battery_pack: "battery pack, used whole", wifi_compute: "Wi-Fi computer",
  psu_24v: "24 V supply", psu_12v: "12 V supply", charger_5v: "5 V charger", speaker_mic: "speaker and mic", lidar_2d: "laser scanner", stepper_linear: "stepper motors", dc_motor_axis: "a motor axis with an encoder",
  router_linux: "a small computer that is always on", linux_host: "a computer", power_supply_mains: "a supply fed from the wall", bump_cliff_sensors: "bump and edge sensors", heater_element: "a heater", thermal_cutoff: "a switch that opens when it gets too hot", high_power_drive: "strong drive motors", ac_motor: "a motor fed from the wall",
  servo_actuators: "servo motors", high_current_dc_12v: "a strong 12 V supply", high_current_dc_24v: "a strong 24 V supply", aluminum_frame: "aluminium frame", ups_enclosure_inverter: "a case with an inverter", industrial_controller_surplus: "a machine controller", reflow_heater_chamber: "a heated chamber", worm_gear_motor_12v: "a slow, strong 12 V motor", brushed_gearmotor_tool: "a geared motor", level_switch: "a level switch" };
const word = (key) => GIVES[key] || key.replace(/_/g, " ");
const sentence = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1).replace(/\.$/, "")}.`;

function loadDraft() {
  try {
    const d = JSON.parse(window.localStorage.getItem(DRAFT) || "null");
    if (!d || typeof d.goal !== "string" || !Array.isArray(d.have)) return EMPTY;
    const have = d.have.filter((h) => typeof h?.name === "string").map((h) => ({ name: h.name, condition: String(h.condition || ""), ...(typeof h.kind === "string" ? { kind: h.kind } : {}), ...(h.measured && typeof h.measured === "object" ? { measured: h.measured } : {}), ...(h.mending && typeof h.mending === "object" ? { mending: h.mending } : {}) }));
    return { goal: d.goal, have: have.length ? have : EMPTY.have, budget: String(d.budget ?? ""), ...(typeof d.after === "string" ? { after: d.after } : {}) };
  } catch { return EMPTY; }
}

const OTHER = "other";
const capital = (t) => `${t[0].toUpperCase()}${t.slice(1)}`;

/** What HS takes a thing for, and the way to correct it. Where its name leaves the kind open HS asks, and says nothing about an inside. */
function WhatItIs({ is, kinds, picked, onKind }) {
  const [open, setOpen] = useState(false);
  if (!is) return null;
  const list = <select aria-label="What it is" value={picked || ""} onChange={(e) => { setOpen(false); onKind(e.target.value || null); }}>
    <option value="">{picked ? "Let HS read the name" : "Choose what it is"}</option>{kinds.map((k) => <option key={k.kind} value={k.kind}>{capital(k.say)}</option>)}</select>;
  if (is.sure) return <p>{is.kind === OTHER && !picked ? "HS has no map of such a thing. What its name says of volts and amps is read." : `${picked ? "You said this is" : "HS takes this for"} ${is.say}.`} {open ? list : <button type="button" className="bd-link" onClick={() => setOpen(true)}>{picked ? "Change" : "It is something else"}</button>}</p>;
  if (!is.choices.length) return <p>HS does not know this name. {list}</p>;
  const say = (kind) => kinds.find((k) => k.kind === kind)?.say ?? kind;
  return <div className="bd-which"><p>What is it? HS is not sure from the name.</p>
    <div role="group" aria-label="What is it?">{is.choices.filter((c) => c !== OTHER).map((c) => <button key={c} type="button" onClick={() => onKind(c)}>{capital(say(c))}</button>)}{list}</div></div>;
}

export function Salvaged({ found, kinds, picked, onKind }) {
  if (!found) return null;
  const what = <WhatItIs is={found.is} kinds={kinds} picked={picked} onKind={onKind} />;
  if (!found.match) return <div className="bd-found">{what}{found.is?.note ? <p>{found.is.note}</p> : found.is?.kind === OTHER && found.is.sure && !picked ? null : (!found.is || found.is.sure || !found.is.choices.length) && <p>{found.is?.sure && found.is.kind !== OTHER ? "HS has nothing on the inside of this one." : "HS does not know this one."} The designer is told its parts and ratings are unknown.</p>}
    {found.is?.sure && /\d/.test(found.name) && found.is.kind !== OTHER && <HaveItLookedUp name={found.name} kind={picked} />}</div>;
  const { id, name, gives, first_tests: tests, hazards, mapped, map = id } = found.match;
  const parts = Object.keys(gives);
  if (!parts.length) return <p className="bd-found is-danger"><strong>Do not take this apart.</strong> {sentence(hazards[0])}</p>;
  return (
    <div className="bd-found">
      {what}
      <p>Usually gives {parts.map(word).join(", ")}.{mapped && <> <a href={mapAddress(map)}>What is inside, and what each part needs</a></>}</p>
      {found.match.made_by && <p className="bd-hazard">{capital(found.match.made_by)}.</p>}
      {found.is?.note && <p className="bd-hazard">{found.is.note}</p>}
      <details><summary>What to test first{hazards.length ? ", and what can hurt you" : ""}</summary>
        <p className="bd-quiet">Matched to: {name}. Check it is really the same kind of thing.</p>
        <ul>{tests.map((t) => <li key={t}>{t.replace(/^\[FT-[A-Z0-9-]+\]\s*/, "")}</li>)}</ul>
        {hazards.map((h) => <p className="bd-hazard" key={h}>{sentence(h)}</p>)}
      </details>
    </div>
  );
}

/** The designers by the name a person knows, each with the account that has the most left. The same model on another account is not another choice. */
export function plainNames(designers) {
  const by = new Map();
  const better = (a, b) => (a.ready !== false) - (b.ready !== false) || (a.left ?? 50) - (b.left ?? 50);
  for (const d of designers) {
    const name = d.label.replace(/\s*\([^)]*\)\s*$/, "");
    const known = by.get(name);
    if (!known || better(d, known) > 0) by.set(name, { ...d, name });
  }
  return [...by.values()];
}

export const clock = (at) => { const t = new Date(at * 1000); const time = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }); return t.toDateString() === new Date().toDateString() ? `at ${time}` : `on ${t.toLocaleDateString("en-GB", { weekday: "long" })} at ${time}`; };

/** Claude Code on the person's own plan as a designer: off until they turn it on, with what that means said first. */
function OwnClaude({ onSet }) {
  const [at, setAt] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { const ctrl = new AbortController(); claudeDesigner(ctrl.signal).then(setAt).catch(() => { /* an engine from before this has none */ }); return () => ctrl.abort(); }, []);
  const [floor, setFloor] = useState(null); // what is being typed; the engine's own figure until then
  if (typeof at?.on !== "boolean") return null;
  const keep = () => { const n = Number(floor); if (floor == null || String(floor).trim() === "" || n === at.floor) { setFloor(null); return; }
    setError(""); claudeFloor(n).then((got) => { setAt(got); setFloor(null); }).catch((err) => setError(err.message)); };
  return <div className="bd-own-claude"><label><input type="checkbox" checked={at.on} disabled={!at.can && !at.on} onChange={(e) => { setError(""); letClaudeDesign(e.target.checked).then((got) => { setAt(got); onSet?.(); }).catch((err) => setError(err.message)); }} />Let Claude Code design too, on my own plan</label>
    {at.on && typeof at.floor === "number" && <div className="bd-floor"><label>Keep <input type="number" min={0} max={95} value={floor ?? at.floor} onChange={(e) => setFloor(e.target.value)} onBlur={keep} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); keep(); } }} aria-label="Per cent of my five hours that stay mine" />% of my five hours for me</label>
      <p>{at.rests || `${at.left}% is left now, ${at.week}% of the week.`}</p></div>}
    <p className="bd-quiet">{at.can || at.on ? at.explain : at.why}</p>{error && <p className="bd-error" role="alert">{error}</p>}</div>;
}

function Settings({ named, who, setWho, busy, live }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (e.type === "keydown" ? e.key === "Escape" : !box.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", away); document.addEventListener("keydown", away);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", away); };
  }, [open]);
  const says = (d) => (d.ready === false && d.until ? `Used up, back ${clock(d.until)}` : d.left != null ? `${d.left}% of the week left` : null);
  return (
    <div className="bd-settings" ref={box}>
      <button type="button" aria-label="Who designs it" aria-expanded={open} onClick={() => setOpen((o) => !o)}><Icon name="settings" size={16} /></button>
      {open && <div className="bd-settings-box"><fieldset disabled={busy}><legend>Who designs it</legend>
        <label><input type="radio" name="designer" checked={!who} onChange={() => setWho("")} /><span>HS picks<small>The best one that has something left</small></span></label>
        {named.map((d) => <label key={d.name}><input type="radio" name="designer" checked={who === d.id} onChange={() => setWho(d.id)} /><span>{d.name}{says(d) && <small>{says(d)}</small>}</span></label>)}</fieldset>
        {live && <OwnClaude />}</div>}
    </div>
  );
}

export const OWN = "own";
export const TOGETHER = "session"; // somebody works on it live, and the person can talk to them // the person's own agent, in place of a designer of HS

/** What is being asked for: the words, the things and what HS takes them for, kept in this browser until it is sent. */
export function useAsk({ seed, live, onStarted }) {
  const [draft, setDraft] = useState(loadDraft);
  const [found, setFound] = useState({});
  const [kinds, setKinds] = useState([]);
  const [who, setWho] = useState(TOGETHER);
  const [agents, setAgents] = useState([]); const [named, setNamed] = useState(""); // who can work on it here, and whom the person has chosen
  const [asked, setAsked] = useState(0); const askAgain = () => setAsked((n) => n + 1); // somebody was let in, or shut out
  useEffect(() => { if (!live) return undefined; const stop = new AbortController(); getAgents(stop.signal).then((got) => { if (!stop.signal.aborted) setAgents(got?.agents ?? []); }).catch(() => { /* then HS takes the first that is ready, as it says itself */ }); return () => stop.abort(); }, [live, asked]);
  const worker = agents.find((a) => a.id === named) ?? agents.find((a) => a.ready) ?? null;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [mine, setMine] = useState(null); // what the person had written before HS filled the form in
  useEffect(() => { if ((seed?.map || seed?.example) && (draft.goal.trim() || draft.have.some((h) => h.name.trim()))) setMine(draft); }, [seed]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (seed) setDraft({ goal: seed.goal || "", have: seed.have?.length ? seed.have : EMPTY.have, budget: seed.budget ? String(seed.budget) : "", ...(seed.after ? { after: seed.after } : {}) }); }, [seed]);
  useEffect(() => { try { window.localStorage.setItem(DRAFT, JSON.stringify(draft)); } catch { /* the draft is a convenience */ } }, [draft]);
  const names = draft.have.map((h) => `${h.name.trim()}\t${h.kind || ""}`).filter((n) => n.trim()).join("\n");
  useEffect(() => {
    if (!names || !live) return undefined;
    const ctrl = new AbortController();
    const wait = setTimeout(() => {
      const asked = names.split("\n");
      lookUpSalvage(asked.map((n) => n.split("\t")).map(([name, kind]) => (kind ? { name, kind } : name)), ctrl.signal)
        .then((got) => { setFound(Object.fromEntries(got.items.map((item, i) => [asked[i], item]))); setKinds(got.kinds ?? []); })
        .catch(() => { /* the lookup only helps; a design does not need it */ });
    }, 400);
    return () => { clearTimeout(wait); ctrl.abort(); };
  }, [names, live]);
  const setItem = (i, key, value) => setDraft((d) => ({ ...d, have: d.have.map((h, n) => {
    if (n !== i) return h;
    const { kind, mending, ...rest } = h; // what somebody said it is, and what mending it costs, belong to the name they said it of
    return { ...(key === "condition" ? h : key === "kind" && mending ? { ...rest, mending } : rest), ...(value == null ? {} : { [key]: value }) };
  }) }));
  const dropItem = (i) => setDraft((d) => ({ ...d, have: d.have.length > 1 ? d.have.filter((_, n) => n !== i) : EMPTY.have }));

  async function go(e, splice = null) {
    e.preventDefault();
    if (busy) return false;
    const budget = draft.budget.replace(/[,\s]/g, "");
    if (budget && !(Number(budget) > 0)) { setError("Give the budget as an amount in NT$, for example 2500."); return false; }
    setBusy(true); setError("");
    try {
      const started = await startBuild({ goal: draft.goal.trim(), have: draft.have.filter((h) => h.name.trim()),
        budget_ntd: budget ? Number(budget) : null, ...(who === TOGETHER ? { work: TOGETHER, ...(worker ? { who: worker.id } : {}) } : who ? { designer: who } : {}), ...(draft.after ? { after: draft.after } : {}), ...(splice ? { splice } : {}) });
      setDraft(EMPTY);
      onStarted(started.id, started.session_waits ?? null);
      return true;
    } catch (err) { setError(err.message); setBusy(false); return false; }
  }
  const foundOf = (h) => found[`${h.name.trim()}\t${h.kind || ""}`] ?? null;
  const putBack = mine ? () => { setDraft(mine); setMine(null); } : null;
  return { putBack, draft, setDraft, names, foundOf, kinds, who, setWho, agents, worker, setWorker: setNamed, askAgain, busy, error, setError, setItem, dropItem, go };
}

/** Who will work on it, by name, beside the button that begins it; another one is a press away. */
export function WhoWorks({ agents, worker, onWorker, onAgents, busy }) {
  const [open, setOpen] = useState(false); const field = useRef(null); useEffect(() => { if (open) field.current?.focus(); }, [open]);
  if (!agents.length) return null; const change = agents.length > 1 && !open && <button type="button" className="bd-link" disabled={busy} onClick={() => setOpen(true)}>Change</button>;
  const claude = open && agents.some((a) => a.id === "claude-code" && !a.ready) && <OwnClaude onSet={onAgents} />;
  if (open) return <div className="dk-choose"><label className="dk-who"><span>Who works on it</span><select ref={field} value={worker?.id ?? ""} disabled={busy} onChange={(e) => { onWorker(e.target.value); setOpen(false); }}>{!worker && <option value="">Nobody is ready</option>}{agents.map((a) => <option key={a.id} value={a.id} disabled={!a.ready}>{a.say}{a.ready ? "" : `: ${a.why ?? "not ready"}`}</option>)}</select></label>{claude}</div>;
  return <p className="dk-who">{worker ? <><strong>{worker.say}</strong> works on it.{worker.goes_to ? ` What you wrote here goes to it, on ${worker.goes_to}'s computers, when you begin.` : ""}</> : `Nobody can work on it now. ${agents[0].why ?? ""} The project opens and waits.`} {change}</p>;
}

/** Budget and who does the work. */
export function AskSettings({ draft, setDraft, designers, who, setWho, busy, live }) {
  const named = plainNames(designers);
  return <details className="dk-more"><summary>Budget, and how it is worked on</summary><div className="dk-ask-set"><div className="bd-inline"><label htmlFor="bd-budget">Budget, NT$ (optional)</label>
    <input id="bd-budget" inputMode="numeric" value={draft.budget} disabled={busy} onChange={(e) => setDraft((d) => ({ ...d, budget: e.target.value }))} placeholder="2500" /></div>
    <fieldset className="bd-by" disabled={busy}><legend className="sr-only">Who does the work</legend>
      <label><input type="radio" name="by" checked={who === TOGETHER} onChange={() => setWho(TOGETHER)} />Work on it here, with me</label>
      <label><input type="radio" name="by" checked={who !== OWN && who !== TOGETHER} onChange={() => setWho("")} />HS designs it alone</label>
      <label><input type="radio" name="by" checked={who === OWN} onChange={() => setWho(OWN)} />My own agent does</label></fieldset>
    {named.length > 0 && who !== OWN && who !== TOGETHER && <Settings named={named} who={who} setWho={setWho} busy={busy} live={live} />}</div></details>;
}

// a thing on somebody's table, in the words they would use
const BROKEN = [{ say: "A printer that takes no paper", name: "", kind: "inkjet printer", said: { paper_feed: "dead", carriage_axis: "works" }, words: "It switches on and the head moves, but it does not take the paper any more." }, { say: "A router that stays dark", name: "", words: "The router does not light up any more when I plug it in." },
  { say: "A phone that does not charge", name: "", words: "The phone does not charge any more. It still works until the battery is empty." }];

/** The other way in: a thing one has that does not work, or that one wants to understand. */
function Mend({ live, repairs, onRepair, onOpenRepair, onTake }) {
  return <section className="bd-begin" aria-labelledby="bd-mend-title"><h2 id="bd-mend-title">What is broken, or what do you want to understand?</h2>
    <button type="button" className="bd-begin-field" disabled={!live} onClick={() => onRepair()}>Add photographs from any side, and say what it does not do</button>
    {onTake && <PickFile onTake={onTake}>Open a circuit board file</PickFile>}
    <div className="bd-try" role="group" aria-label="Start from something that does not work"><span>Or start from</span>
      {BROKEN.map((x) => <button key={x.say} type="button" disabled={!live} onClick={() => onRepair({ want: "repair", ...x })}>{x.say}</button>)}</div>
    {repairs?.length > 0 && <ul className="bd-mended" aria-label="On your table">{repairs.slice(0, 4).map((r) => <li key={r.id}><button type="button" onClick={() => onOpenRepair(r.id)}>{r.first ? <img src={repairPicture(r.id, r.first, { side: 120 })} alt="" /> : <Icon name={r.board ? "board" : "mend"} size={18} />}<span>{nameOf(r)}<small>{r.going ? "Being looked at" : ago(r.changed_at)}</small></span></button></li>)}</ul>}</section>;
}

/** The way in: the same project screen, still empty. There is one place where a project is described, and it is the place it is worked on. */
function Begin({ live, waits, onNew }) {
  return <section className="bd-begin"><h1>What do you want to build?</h1>
    <button type="button" className="bd-begin-field" disabled={!live} onClick={() => onNew()}>Say what it should do and what you have, broken or not</button>
    {!live && !waits && <p className="bd-quiet">Start hs-serve to design something.</p>}
    <div className="bd-try" role="group" aria-label="Start from something people throw away"><span>Or start from</span>
      {EXAMPLES.map((x) => <button key={x.from} type="button" disabled={!live} title={`${x.from} ${x.makes}`} onClick={() => onNew({ goal: x.goal, have: x.have, example: true })}>{x.from}</button>)}</div></section>;
}

const counted = (names) => [...new Set(names)].map((n) => { const k = names.filter((m) => m === n).length; return k > 1 ? `${k} × ${n}` : n; }).join(", ");
const FIRST = 8;
const SAYS = { working: "It is being designed now.", asking: "It is waiting for you: it cannot be built as it was written." };
const kindOf = (b) => (b.kept ? null : b.status?.kind ?? (b.state === "running" ? "working" : b.stage === "question" ? "asking" : null));
const LIVE = ["asking", "working", "waiting"];

/** What is going on right now, and what waits for the person, their part first. Absent when there is nothing to say. */
function Now({ builds, onOpen }) {
  const rows = builds.map((b) => [kindOf(b), b]).filter(([k, b]) => LIVE.includes(k) && !(k === "asking" && builds.some((o) => o.after === b.id)))
    .sort((a, b) => LIVE.indexOf(a[0]) - LIVE.indexOf(b[0]));
  if (!rows.length) return null;
  return <ul className="bd-now" aria-label="Going on now">{rows.map(([kind, b]) => <li key={b.id}><button type="button" onClick={() => onOpen(b.id)}>
    <span className={`bd-standing is-${{ working: "running", asking: "problems", waiting: "unknown" }[kind]}`} /><span><strong>{b.title}</strong><span>{b.status?.says ?? SAYS[kind]}</span></span>
    <time>{ago(b.started_at)}</time><Icon name="chevron" size={14} /></button></li>)}</ul>;
}

function DraftRow({ face, newest, tries, onOpen }) {
  return (
    <li><button type="button" onClick={() => onOpen(face.id)}>
      <span className="bd-draft-look">{face.picture ? <FittedPicture src={cardUrl(face.id, face.picture)} alt="" /> : <Icon name="file" size={16} />}</span>
      <span className="bd-draft-name"><strong>{face.title}</strong><span>{[tries > 1 && `${tries} tries`, draftSays(face)].filter(Boolean).join(". ")}</span></span>
      <time>{ago(newest.started_at)}</time></button></li>
  );
}

function MyProjects({ builds, saved, onOpen, onOpenSaved }) {
  const [every, setEvery] = useState(false);
  // one card a request, whatever number of designs it took, in the order the engine gives them
  const order = new Map(builds.map((b, i) => [b.id, i]));
  const first = (g) => Math.min(...g.versions.map((b) => order.get(b.id)));
  const groups = families(builds).map((versions) => ({ versions, face: faceOf(versions), newest: versions[versions.length - 1] })).sort((a, b) => first(a) - first(b));
  const cards = groups.filter(({ face }) => stands(face));
  // what is on its way stands above already; an earlier try of the same request is a draft of its own
  const drafts = groups.filter(({ face }) => !stands(face)).map((g) => ({ ...g, versions: g.versions.filter((b) => !LIVE.includes(kindOf(b))) })).filter((g) => g.versions.length)
    .map((g) => ({ ...g, face: faceOf(g.versions), newest: g.versions[g.versions.length - 1] }));
  const fresh = drafts.filter(({ face }) => !face.fold);
  const older = drafts.filter(({ face }) => face.fold);
  const rows = (list) => <ul>{list.map(({ versions, face, newest }) => <DraftRow key={face.id} face={face} newest={newest} tries={versions.length} onOpen={onOpen} />)}</ul>;
  const listed = every ? cards : cards.slice(0, FIRST);
  if (!groups.length && !saved?.length) return null; // nothing was made yet: the ways to begin stand above
  return (
    <section className="bd-list" id="my-projects" aria-labelledby="bd-list-title">
      <h2 id="bd-list-title">My projects</h2>
      {!cards.length && <p className="bd-quiet">{drafts.length ? "None is finished yet. The drafts are below." : "What you design shows up here."}</p>}
      {listed.length > 0 && <ul className="bd-cards is-mine">{listed.map(({ versions, face, newest }) => <li key={face.id}>
        <Card fitted whole={Boolean(face.kept)} title={face.title} outlined={face.outlined ? outlinedUrl(face.id, face.outlined) : null} picture={face.picture ? cardUrl(face.id, face.picture) : null} drawing={!face.outlined && !face.picture && face.pins?.length > 0}
          look={face.pins?.length ? <PinGlance pins={face.pins} /> : undefined}
          line={face.kept ? face.summary : [face.have?.length > 0 && `From ${counted(face.have)}`, versions.length > 1 && `${versions.length} versions`].filter(Boolean).join(" · ") || null}
          foot={<><Standing of={face} /><time>{ago(newest.started_at)}</time></>} onOpen={() => onOpen(face.id)} /></li>)}</ul>}
      {cards.length > FIRST && !every && <button type="button" className="bd-link" onClick={() => setEvery(true)}>Show all {cards.length}</button>}
      {fresh.length > 0 && <div className="bd-drafts"><h3>Drafts that are not finished</h3>{rows(fresh)}</div>}
      {older.length > 0 && <details className="bd-drafts" open={!cards.length && !fresh.length || undefined}><summary>{older.length === 1 ? "1 older draft" : `${older.length} older drafts`}</summary>{rows(older)}</details>}
      {saved?.length > 0 && <><h3>From the older project workspace</h3><SavedProjects projects={saved} onOpen={onOpenSaved} /></>}
    </section>
  );
}

/** The start page: one question, what was made before, and what others asked for. */
export function Home({ engine, maps, list, saved, repairs, error, jobs, boards, onRepair, onOpenRepair, onNew, onOpen, onOpenSaved, onExample, onExamples, onTools, onTake }) {
  const live = engine === "connected";
  const cards = exampleCards({ jobs, boards });
  return (
    <div className="bd-page bd-home" data-testid="home">
      {onRepair ? <div className="rp-ways"><Begin live={live} waits={engine === "connecting"} onNew={onNew} /><Mend live={live} repairs={repairs} onRepair={onRepair} onOpenRepair={onOpenRepair} onTake={onTake} /></div> : <Begin live={live} waits={engine === "connecting"} onNew={onNew} />}
      {error && <p className="bd-error" role="alert">{error}</p>}
      {live && <Now builds={list.builds} onOpen={onOpen} />}
      {live && <MyProjects builds={list.builds} saved={saved} onOpen={onOpen} onOpenSaved={onOpenSaved} />}
      {live && maps?.length > 0 && <MapList maps={maps} />}
      <section className="bd-list" aria-labelledby="bd-ex-title">
        <div className="bd-list-head"><h2 id="bd-ex-title">Examples</h2><button type="button" className="bd-link" onClick={onExamples}>All {cards.length} examples</button></div>
        <ExampleGrid cards={cards.slice(0, 4)} onOpen={onExample} />
      </section>
      <p className="bd-quiet bd-home-foot">Have a circuit file from somewhere else? <button type="button" className="bd-link" onClick={onTools}>Open it with the expert tools</button></p>
    </div>
  );
}
