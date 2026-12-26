import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import React from "react";
import { createRoot } from "react-dom/client";
import "../styles.css";
import "../bench/bench.css";
import "../bench/builds.css";
import "../bench/desk.css";
import "../bench/ide.css";
import "./page.css";
import { BoardPage } from "./BoardPage.jsx";

const text = (id) => document.getElementById(id)?.textContent ?? "";
const board = JSON.parse(text("board") || "null");
const packed = Uint8Array.from(atob(text("model").trim()), (c) => c.charCodeAt(0));
const opened = (async () => URL.createObjectURL(await new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"))).blob()))();

opened.then((model) => createRoot(document.getElementById("root")).render(<BoardPage board={board} model={model} />))
  .catch(() => { document.getElementById("root").textContent = "This browser is too old to open the board. Any browser from 2023 on can."; });
