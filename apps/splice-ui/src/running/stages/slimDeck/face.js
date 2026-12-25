// The words and buttons round the picture, and how they look. Everything is held inside .deck, so the page fits into any box.
export const CSS = `
.deck{--ink:#e9edf4;--dim:#8d96a6;--line:rgba(255,255,255,.1);--bar:rgba(16,18,23,.82);position:relative;width:100%;height:100%;overflow:hidden;background:#040506;color:var(--ink);font:13px/1.35 "Inter","Segoe UI",system-ui,sans-serif;container:deck/inline-size}
@keyframes deck-up{from{opacity:0}}
.deck *{box-sizing:border-box}
.deck canvas{animation:deck-up .7s ease-out both;position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;outline:none}
@media(prefers-reduced-motion:reduce){.deck canvas{animation:none}}
.deck #over{position:absolute;inset:0;pointer-events:none}.deck #over svg{position:absolute;inset:0;width:100%;height:100%}
.deck .lab{position:absolute;left:0;top:0;white-space:nowrap;font-size:12.5px;font-weight:500;color:#dfe6f0;text-shadow:0 0 6px #000,0 0 2px #000;will-change:transform}
.deck .lab small{display:block;font-weight:400;font-size:11.5px;color:#a3adbd}
.deck .call{position:absolute;left:0;top:0;white-space:nowrap;font-weight:600;font-size:15px;padding:5px 11px 6px;border-radius:7px;background:rgba(9,10,13,.78);will-change:transform,opacity}
.deck .call small{display:block;font-weight:400;font-size:12.5px;color:#c3cad6}
.deck [hidden]{display:none}
.deck #bar{position:absolute;left:50%;bottom:30px;transform:translateX(-50%);display:flex;align-items:center;gap:16px;padding:9px 14px;background:var(--bar);border:1px solid var(--line);border-radius:11px;width:max-content;max-width:calc(100% - 20px)}
.deck #bar .g{display:flex;align-items:center;gap:3px}.deck #bar .col{display:flex;flex-direction:column;gap:5px}
.deck button{font:inherit;color:var(--ink);background:none;border:0;border-radius:6px;padding:5px 9px;cursor:pointer;white-space:nowrap}
.deck button:hover{background:rgba(255,255,255,.1)}.deck button:focus-visible,.deck input:focus-visible{outline:2px solid #7cc4ff;outline-offset:1px}
.deck button[aria-pressed=true]{background:#e9edf4;color:#0b0d11}
.deck #pause{min-width:62px;text-align:left}
.deck input[type=range]{width:88px;accent-color:#e9edf4;height:18px;margin:0}
.deck #sp{color:var(--dim);min-width:34px;font-variant-numeric:tabular-nums}
.deck .cell{display:grid;grid-template-columns:auto auto;gap:0 7px;align-items:baseline;border-radius:6px;padding:3px 9px;background:rgba(255,138,36,.4);transition:background .15s;font-variant-numeric:tabular-nums;min-width:112px}
.deck .cell.bad{background:#d92d22}.deck .cell.off{background:rgba(255,255,255,.1)}.deck .cell b{font-weight:600;text-align:right}
.deck #key{display:flex;gap:12px;color:#aab3c2;font-size:11.5px}.deck #key span::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:5px;background:var(--k)}
.deck #edge{position:absolute;left:0;right:0;bottom:8px;text-align:center;font-size:11.5px;color:#7f8898;padding:0 12px}
.deck #hint{transition:opacity .4s;position:absolute;left:18px;top:14px;color:#8d96a6;font-size:12.5px;pointer-events:none}.deck #hint b{color:#e9edf4;font-weight:600;font-size:14px;display:block}
@container deck (max-width:1020px){.deck #bar{flex-wrap:wrap;justify-content:center;gap:4px 12px;bottom:44px}.deck #key,.deck #speed,.deck #sp{display:none}.deck #bar .col:last-child{flex-direction:row}}
@container deck (max-width:620px){.deck #bar{gap:4px 8px;padding:7px 8px;width:calc(100% - 16px);bottom:64px}.deck #bar .g,.deck #bar .col{display:contents}.deck #bar #views{display:none}.deck #pause{min-width:0}.deck .cell{min-width:0;padding:3px 7px}.deck button{padding:8px 9px}.deck #edge{font-size:10.5px}.deck .lab{font-size:11px}.deck .lab small{display:none}.deck .call{font-size:13px}}
`;
export const html = (f) => `<canvas id="c" tabindex="0" aria-label="The slim deck, running. Type to send letters from the lower half to the upper one."></canvas>
<div id="over"><svg id="lines"></svg></div>
<div id="hint"><b>Slim deck</b><span>Two old phones, one hinge. Type on it: try 12v, or any volts. The wheel pulls it apart.</span></div>
<div id="bar">
 <div class="g"><button id="pause">Pause</button><input id="speed" type="range" min="0.2" max="2.5" step="0.1" value="1" aria-label="Speed"><span id="sp">1.0x</span></div>
 <div class="col"><div class="g" style="gap:6px"><div class="cell" title="Example charge: the voltage printed on the pack"><span>Upper</span><b id="v1">${f.pack_v} V</b></div><div class="cell" title="Example charge: the voltage printed on the pack"><span>Lower</span><b id="v0">${f.pack_v} V</b></div>
 <button id="shut">Shut</button><button id="v12">12 V</button><button id="apart">Apart</button><button id="cams">Cameras</button></div>
 <div id="key"><span style="--k:#ff8a24">Battery</span><span style="--k:#35e08a">Charging, ${f.charge_v} V</span><span style="--k:#4aa8ff">Your letters</span><span style="--k:#ff3b30">Would destroy it</span></div></div>
 <div class="col"><div class="g" id="views"><button data-v="whole">Whole</button><button data-v="front">Front</button><button data-v="back">Back</button><button data-v="side">Side</button><button data-v="top">Top</button></div>
 <div class="g"><button id="names" aria-pressed="false">Names</button><button id="casing" aria-pressed="true">Casing</button><button id="sound" aria-pressed="false">Sound</button></div></div>
</div>
<div id="edge">Calculated: ${f.shut_mm} mm. Known: ${f.contact.from_v} to ${f.contact.limit_v} V, ${f.charge_v} V, what fits by voltage. ${f.pack_v} V is an example, off the pack's label. Assumed: ${f.contact.amps} A, the ways inside the board. Only look: speed, glow, sparks. Not built yet.</div>`;
