/** What one hears of a part that runs by HS's answer: the hum of its motor, higher the faster it goes, and the knock at the end of its way. Nothing else on the stage makes a sound. */
export const pitch = (share) => 70 + 330 * Math.min(1.5, Math.max(0, share)); // hertz; ``share``: of the speed it has on the supply HS reckoned with
export const loudness = (share, amps) => (share < 0.01 ? (amps > 0.05 ? 0.012 : 0) : 0.02 + 0.03 * Math.min(1, share)); // held fast it only buzzes softly

/** Silent until somebody turns it on, for a browser gives sound only after a press. Gives {on(yes), hear({share, amps}), knock(), dispose()}. */
export function sound(Audio = globalThis.AudioContext) {
  let ear = null; let hum = null; let out = null; let open = false;
  const begin = () => {
    ear = new Audio(); out = ear.createGain(); out.gain.value = 0; const low = ear.createBiquadFilter(); low.type = "lowpass"; low.frequency.value = 900; low.connect(out); out.connect(ear.destination);
    hum = [["sawtooth", 1], ["triangle", 2.01]].map(([type, times]) => { const o = ear.createOscillator(); o.type = type; o.frequency.value = 70 * times; o.connect(low); o.start(); return { o, times }; });
  };
  return {
    on(yes) { open = yes; if (yes && !ear && Audio) begin(); if (!yes && out) out.gain.setTargetAtTime(0, ear.currentTime, 0.03); },
    hear({ share = 0, amps = 0 }) { if (!open || !ear) return; const t = ear.currentTime; out.gain.setTargetAtTime(loudness(share, amps), t, 0.04); for (const { o, times } of hum) o.frequency.setTargetAtTime(pitch(share) * times, t, 0.05); },
    knock() {
      if (!open || !ear) return; const t = ear.currentTime; const o = ear.createOscillator(); const g = ear.createGain(); o.frequency.setValueAtTime(190, t); o.frequency.exponentialRampToValueAtTime(55, t + 0.09);
      g.gain.setValueAtTime(0.28, t); g.gain.exponentialRampToValueAtTime(0.0008, t + 0.16); o.connect(g); g.connect(ear.destination); o.start(t); o.stop(t + 0.18);
    },
    dispose() { open = false; ear?.close?.(); ear = null; },
  };
}
