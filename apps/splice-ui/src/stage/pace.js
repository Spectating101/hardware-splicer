/**
 * Steps down by the speed that is measured, never by the name of a card: a stage that runs badly gets a cheaper picture, one step at a time, and never climbs back, for that would flicker.
 * Adapted from Teardown (github.com/elvarofficial/teardown, sims/v8-shared/live.js), MIT License, Copyright (c) 2026 elvarofficial, Copyright (c) 2026 whaleyxbt; the whole text lies in third_party/teardown/LICENSE.
 */
export function paceOf({ steps = 2, slow = 0.034, over = 0.5, settle = 0.6 } = {}) {
  let [age, sum, n, bad, tier] = [0, 0, 0, 0, 0];
  return {
    get tier() { return tier; },
    /** One picture took ``dt`` seconds. Gives the new step when there is one, else null. Right after the start one slow stretch is enough, later it takes two, so that a single hitch changes nothing. */
    took(dt) {
      if (tier >= steps || dt > 0.4) return null; age += dt; if (age < settle) return null; sum += dt; n += 1; if (sum < over || n < 6) return null;
      bad = sum / n > slow ? bad + 1 : 0; sum = 0; n = 0; if (bad < (age < 6 ? 1 : 2)) return null; tier += 1; age = 0; bad = 0; return tier;
    },
  };
}
