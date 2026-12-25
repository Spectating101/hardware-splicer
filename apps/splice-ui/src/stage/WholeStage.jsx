import { useEffect, useMemo, useState } from "react";
import { drawnUrl, getPlayback, getSplice, stageUrl } from "../bench/buildsApi.js";
import { useMaps } from "../bench/Sheets.jsx";
import GlassStage from "./GlassStage.jsx";
import { bodiesFrom, drawnForStage } from "./made.js";

/** How a finished design came together: the things it is made of, its parts out of them, and then what it does by its own program. ``build``: {id, title}, ``made``: its files. */
export default function WholeStage({ build, made, wide, onWide }) {
  const [record, setRecord] = useState(null); const [playback, setPlayback] = useState(null); const [wrong, setWrong] = useState("");
  useEffect(() => {
    const stop = new AbortController(); setRecord(null); setPlayback(null); setWrong("");
    getSplice(build.id, stop.signal).then((r) => setRecord(r ?? {})).catch((e) => { if (!stop.signal.aborted) setWrong(e.message); });
    getPlayback(build.id, stop.signal).then(setPlayback).catch(() => { if (!stop.signal.aborted) setPlayback({ ran: false, why: "it could not be read" }); }); return () => stop.abort();
  }, [build.id]);
  const maps = useMaps((record?.devices ?? []).map((d) => d.map));
  const devices = useMemo(() => (record?.devices ?? []).filter((d) => maps[d.map]?.drawn?.glb).map((d) => ({ key: d.name, name: d.name, map: d.map, modules: maps[d.map].modules, model: drawnUrl(d.map, "glb", maps[d.map].drawn.glb), still: maps[d.map].drawn.webp && drawnUrl(d.map, "webp", maps[d.map].drawn.webp) })), [record, maps]);
  const file = drawnForStage(made); const waits = record && (record.devices ?? []).some((d) => d.map && !maps[d.map]);
  const whole = useMemo(() => (record && playback ? { name: build.title, url: stageUrl(build.id, file?.digest ?? file?.size ?? ""), bodies: bodiesFrom(record), things: Object.fromEntries((record.devices ?? []).map((d) => [d.name, d.name])), away: [], playback } : null), [record, playback, build.id, build.title, file?.digest, file?.size]);
  if (wrong) return <p className="bd-stage-note" role="alert">The design's record could not be read: {wrong}</p>;
  if (!whole || waits) return <p className="bd-stage-note">Opening what it is made of…</p>;
  return <GlassStage devices={devices} parts={NONE} rows={NONE} made={whole} begin onPick={nothing} onTake={nothing} wide={wide} onWide={onWide} />;
}
const NONE = []; const nothing = () => {};
