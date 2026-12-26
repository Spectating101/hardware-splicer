// @vitest-environment node
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { licencesOf, OWN, packageOf } from "../../licences.js";

const lib = (name) => resolve(import.meta.dirname, "../../node_modules", name);

describe("what a page hands on with the libraries in it", () => {
  it("knows which library a file of the build came out of", () => {
    expect(packageOf("/a/node_modules/three/build/three.module.js")).toBe("/a/node_modules/three");
    expect(packageOf("\0/a/node_modules/react/index.js?commonjs-module")).toBe("/a/node_modules/react");
    expect(packageOf("/a/node_modules/@fontsource/ibm-plex-sans/latin-400.css")).toBe("/a/node_modules/@fontsource/ibm-plex-sans");
    expect(packageOf("/a/node_modules/x/node_modules/y/i.js")).toBe("/a/node_modules/x/node_modules/y");
    expect(packageOf("/a/src/page/open.jsx")).toBe(null);
  });

  it("gives each library once, with its licence word for word", () => {
    const said = licencesOf([join(lib("three"), "build/three.module.js"), join(lib("three"), "examples/jsm/loaders/GLTFLoader.js"), join(lib("@fontsource/ibm-plex-sans"), "latin-400.css"), "/own/file.js"]);
    expect(said.match(/^three \d/gm)).toHaveLength(1);
    expect(said).toMatch(/three\.js authors/i); expect(said).toContain("Permission is hereby granted"); expect(said).toContain("SIL Open Font License");
  });

  it("names HS itself and the code it took over by hand", () => {
    expect(OWN).toContain("Hardware-Splicer contributors"); expect(OWN).toContain("Copyright (c) 2026 elvarofficial");
  });

  it("stops at a library that brings no licence", () => {
    const at = mkdtempSync(join(tmpdir(), "hs-lic-")); const dir = join(at, "node_modules/bare"); mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "package.json"), '{"name":"bare","version":"1.0.0"}');
    expect(() => licencesOf([join(dir, "index.js")])).toThrow(/bare comes without its licence/);
    rmSync(at, { recursive: true }); expect(existsSync(at)).toBe(false);
  });
});
