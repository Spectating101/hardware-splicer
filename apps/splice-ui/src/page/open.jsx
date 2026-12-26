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
import { OpenBoard } from "./OpenBoard.jsx";

createRoot(document.getElementById("root")).render(<OpenBoard />);
