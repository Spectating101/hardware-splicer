// IBM Plex, self-hosted (Latin subset): no third-party request on page load, and it works offline.
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-sans/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";

import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";

// HS was updated while this page stood open: the old pieces are gone, so it is loaded anew, once. What was typed is kept in the browser.
window.addEventListener("vite:preloadError", (e) => { const at = Number(window.sessionStorage.getItem("hs.reloaded") || 0); if (Date.now() - at < 60000) return; window.sessionStorage.setItem("hs.reloaded", String(Date.now())); e.preventDefault(); window.location.reload(); });

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
