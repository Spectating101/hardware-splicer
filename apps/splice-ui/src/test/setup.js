import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// Pages are fetched when they are first opened. On a busy machine that takes longer than the second a test waits by itself.
configure({ asyncUtilTimeout: 8000 });

afterEach(() => {
  cleanup();
});

// jsdom has no ResizeObserver; components that follow their own size need one to mount.
if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}
