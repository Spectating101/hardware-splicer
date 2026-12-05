import { describe, expect, it, vi } from "vitest";
import { createTweens, easeInOutCubic, easeOutCubic } from "./machineMotion.js";

describe("createTweens", () => {
  it("reaches `to` exactly and calls onDone once", () => {
    const tweens = createTweens();
    const values = [];
    const onDone = vi.fn();

    tweens.add({
      duration: 1,
      from: 2,
      to: 10,
      onUpdate: (v) => values.push(v),
      onDone,
    });

    expect(tweens.active).toBe(true);
    tweens.tick(0.5);
    expect(onDone).not.toHaveBeenCalled();

    tweens.tick(0.6);
    expect(values.at(-1)).toBe(10);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(tweens.active).toBe(false);

    tweens.tick(1);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("follows the ease for mid-way values", () => {
    const tweens = createTweens();
    let outVal = null;
    let inOutVal = null;

    tweens.add({
      duration: 2,
      from: 10,
      to: 20,
      ease: easeOutCubic,
      onUpdate: (v) => {
        outVal = v;
      },
    });
    tweens.add({
      duration: 2,
      from: 0,
      to: 100,
      ease: easeInOutCubic,
      onUpdate: (v) => {
        inOutVal = v;
      },
    });

    tweens.tick(0.5);
    expect(outVal).toBeCloseTo(10 + 10 * easeOutCubic(0.25), 10);
    expect(inOutVal).toBeCloseTo(100 * easeInOutCubic(0.25), 10);

    tweens.tick(0.5);
    expect(outVal).toBeCloseTo(10 + 10 * easeOutCubic(0.5), 10);
    expect(inOutVal).toBeCloseTo(100 * easeInOutCubic(0.5), 10);
  });

  it("finish() jumps to the end and completes", () => {
    const tweens = createTweens();
    let value = 0;
    const onDone = vi.fn();

    tweens.add({
      duration: 2,
      from: 0,
      to: 5,
      onUpdate: (v) => {
        value = v;
      },
      onDone,
    });

    tweens.tick(0.2);
    expect(value).toBeLessThan(5);

    tweens.finish();
    expect(value).toBe(5);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(tweens.active).toBe(false);

    tweens.tick(2);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("clear() drops tweens without calling onDone", () => {
    const tweens = createTweens();
    const onUpdate = vi.fn();
    const onDone = vi.fn();

    tweens.add({
      duration: 1,
      from: 0,
      to: 1,
      onUpdate,
      onDone,
    });

    tweens.tick(0.25);
    tweens.clear();

    expect(tweens.active).toBe(false);
    tweens.tick(2);
    expect(onUpdate).toHaveBeenCalledTimes(1);
    expect(onDone).not.toHaveBeenCalled();
  });

  it("completes a duration of 0 on the next tick", () => {
    const tweens = createTweens();
    const onUpdate = vi.fn();
    const onDone = vi.fn();

    tweens.add({
      duration: 0,
      from: 0,
      to: 7,
      onUpdate,
      onDone,
    });

    expect(onUpdate).not.toHaveBeenCalled();
    expect(onDone).not.toHaveBeenCalled();

    tweens.tick(0);
    expect(onUpdate).toHaveBeenCalledWith(7);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(tweens.active).toBe(false);
  });
});
