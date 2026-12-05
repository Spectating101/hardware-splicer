export function easeInOutCubic(t) {
  const x = Math.max(0, Math.min(1, t));
  return x < 0.5 ? 4 * x * x * x : 1 - ((-2 * x + 2) ** 3) / 2;
}

export function easeOutCubic(t) {
  const x = Math.max(0, Math.min(1, t));
  return 1 - (1 - x) ** 3;
}

export function createTweens() {
  const items = [];

  return {
    add({ duration = 0, from = 0, to = 1, ease = easeInOutCubic, onUpdate, onDone } = {}) {
      const item = {
        duration,
        from,
        to,
        ease,
        onUpdate,
        onDone,
        elapsed: 0,
      };
      items.push(item);
      return {
        remove() {
          const idx = items.indexOf(item);
          if (idx !== -1) items.splice(idx, 1);
        },
      };
    },

    tick(dt) {
      if (!items.length) return;
      const step = Math.max(0, dt || 0);
      const batch = items.slice();
      for (let i = 0; i < batch.length; i++) {
        const tw = batch[i];
        const idx = items.indexOf(tw);
        if (idx === -1) continue;
        if (tw.duration <= 0) {
          items.splice(idx, 1);
          tw.onUpdate?.(tw.to);
          tw.onDone?.();
          continue;
        }
        tw.elapsed += step;
        if (tw.elapsed >= tw.duration) {
          items.splice(idx, 1);
          tw.onUpdate?.(tw.to);
          tw.onDone?.();
        } else {
          const k = tw.ease(tw.elapsed / tw.duration);
          tw.onUpdate?.(tw.from + (tw.to - tw.from) * k);
        }
      }
    },

    clear() {
      items.length = 0;
    },

    finish() {
      const batch = items.splice(0, items.length);
      for (let i = 0; i < batch.length; i++) {
        const tw = batch[i];
        tw.onUpdate?.(tw.to);
        tw.onDone?.();
      }
    },

    get active() {
      return items.length > 0;
    },
  };
}
