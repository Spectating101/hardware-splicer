import { Markdown } from "./markdown.jsx";
import { reviewed } from "./buildWords.js";
import { reviewInWords } from "./reviewWords.js";

const NOW = { mended: "Mended, says a later reader", "still there": "Still there", "worked on": "The designer says it is mended; nobody has looked", "not named again": "Worked on, and not named by the next reader", open: "Open" };

/** The serious faults known in this version, each in one sentence with the reader's own words behind it, then what became of those found before. */
export function Faults({ reading, words = false }) {
  const { open = [], earlier = [], known } = reading;
  const more = (known ?? 0) - open.length;
  return (
    <>
      {open.length > 0 && <ol className="bd-faults">{open.map((f) => <li key={f.says}>{words && f.more ? <details><summary>{f.says}</summary><Markdown text={f.more} /></details> : f.says}
        {f.is === "worked on" && <small>{NOW[f.is]}.</small>}</li>)}</ol>}
      {more > 0 && open.length > 0 && <p className="bd-quiet">And {more} more that HS could not read out of the answer.</p>}
      {earlier.length > 0 && <details className="bd-fold"><summary>Found in versions before this one <span className="bd-n">{earlier.length}</span></summary>
        <ul className="bd-faults">{earlier.map((f) => <li key={f.says}>{f.says}<small>{NOW[f.is] ?? f.is}.</small></li>)}</ul></details>}
    </>
  );
}

/** What second readers said of the design as it is now. They can be wrong, and so can the design. */
export function SecondReader({ build }) {
  const { reading } = build;
  const is = reviewed(build);
  const review = build.result?.review;
  if (!reading?.readings) return <section><h3>Second reader</h3><p>{reading?.says ?? (is === "unread" ? "A second reader was asked, but it did not read the design. Treat it as not reviewed." : "Nobody has read this design a second time. HS's tests only find what they look for.")}</p></section>;
  return (
    <section className={reading.known ? "bd-wrong" : undefined}>
      <h3>{reading.known ? `Known in this version: ${reading.known} serious ${reading.known === 1 ? "fault" : "faults"}` : reading.of_this ? "The second reader found nothing that stops it" : "Read before it was changed"}</h3>
      <p>{reading.says}</p>
      <Faults reading={reading} words />
      {!reading.open.length && review?.text && <details><summary>What it said</summary><Markdown text={reviewInWords(review.text)} /></details>}
      <p className="bd-quiet">{reading.by ? `Read by ${reading.by}, not by a person. ` : "Read by a model, not by a person. "}It can be wrong. Check each point before you build.</p>
    </section>
  );
}

const ANSWER = { salvage: "The designer would make it from what you have", buy: "The designer would buy one finished", build: "The designer would build it" }; // an opinion: HS's own is under Worth
const DOES = { all: "Does the job", part: "Does a part of the job", none: "Does not do it" };
const ntd = (n) => `NT$${Math.round(n).toLocaleString("en-US")}`;

/** The finished products somebody looked at instead of building this. HS saw page and price; what it does is the word of whoever designed this. ``now``: what the
 * parts list comes to with its delivery, once there is one. Then that is what building costs, and the first guess stands beside it as what it was. */
export function BuyInstead({ answer, now = null }) {
  if (!answer?.found?.length && !answer?.answer) return null;
  return <section data-testid="buy-instead"><h3>{ANSWER[answer.answer] ?? "Or buy it finished"}</h3>{answer.need && <p>What it is for: {answer.need}</p>}
    {now != null && <p><strong>Building it costs {ntd(now)} with delivery, as the parts list counts it.</strong>{answer.build_ntd ? ` The first guess was ${ntd(answer.build_ntd)}.` : ""}</p>}
    {answer.says && (now == null ? <p>{answer.says}</p> : <p className="bd-quiet">Said before there was a parts list: {answer.says}</p>)}<ul className="bd-missing">{answer.found.map((f) => <li key={f.link ?? f.item}>
    <strong>{f.link ? <a href={f.link} target="_blank" rel="noreferrer">{f.item}</a> : f.item}{f.ntd ? `, ${ntd(f.ntd + (f.delivery_ntd ?? 0))}${f.delivery_ntd ? " with delivery" : ""}` : ""}.</strong>{" "}
    <span>{DOES[f.does] ?? "What it does is not said"}{f.lacks ? `. It lacks: ${f.lacks.replace(/\.$/, "")}` : ""}.{f.seen ? "" : ` HS has not seen it: ${f.why}.`}</span></li>)}</ul>
    {now == null && answer.build_ntd && <p>Building it: about {ntd(answer.build_ntd)}, a rough count{answer.build_counts ? ` (${answer.build_counts.replace(/\.$/, "")})` : ""}.</p>}
    <p className="bd-quiet">What it does is the word of whoever designed this. You decide.</p></section>;
}

/** What a design still lacks, though HS's own tests found nothing: each point with what to do about it. */
export function StillOpen({ points = [] }) {
  if (!points.length) return null;
  const upper = (t) => t.replace(/^./, (c) => c.toUpperCase());
  return <section className={points.some((p) => p.blocks) ? "bd-wrong" : undefined}><h3>{points.some((p) => p.blocks) ? "What is missing" : "Good to know before you buy"}</h3>
    <ul className="bd-missing">{points.map((p) => <li key={p.says}><strong>{upper(p.says)}.</strong> <span>{p.next}</span></li>)}</ul></section>;
}
