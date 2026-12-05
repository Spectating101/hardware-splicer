import { importScenarioOrPcb } from './src/io/kicad';
import { addBenchSupply, chooseInputRail } from './src/io/benchSupply';
import { netRole, railVoltage } from './src/spice/powertree';
import { buildConnectivity } from './src/connectivity';
import { evaluateObjectives } from './src/verify';
import { generateProblem } from './src/scenarios/generate';
import { readFileSync } from 'node:fs';
const f = process.argv[2];
const src = readFileSync(f, 'utf8');
const names = [...new Set([...src.matchAll(/\(net \d+ "([^"]+)"\)/g)].map((m) => m[1]))];
console.log('nets', names.length, names.filter((n) => /V|VDD|VIN|VBUS|VCC|GND/i.test(n)).map((n) => `${n}:${netRole(n)}:${railVoltage(n)}`).join(' '));
const sc = importScenarioOrPcb(f.split('/').pop()!, src);
console.log('choose', JSON.stringify(chooseInputRail(sc.board)));
const b = sc.board;
const ok = addBenchSupply(b, { net: '/VIN_12V', volts: 12, assumed: false, why: 'HS-BUS-A verification.json: 12 V input trunk' }, () => b.nextId++);
console.log('supply added', ok);
sc.objectives = ['F1', 'F2', 'F3'].map((a) => ({ type: 'voltage', a, min: 11.4, max: 12.6 })) as any;
for (const s of ['fast', 'spice'] as const) { const ev = evaluateObjectives(structuredClone(b), buildConnectivity(structuredClone(b)), sc.objectives, s); console.log(s, ev.allPassed, JSON.stringify(ev.results.map((r: any) => r.detail))); }
const probs: any[] = [];
for (const seed of [1, 2, 3, 4, 5, 6, 7, 8]) {
  const t = Date.now(); const g: any = await generateProblem(sc, b, { solver: 'fast', faults: 2, seed, budgetMs: 15000 });
  probs.push(g ? { seed, ms: Date.now() - t, faults: (g.faults ?? []).map((x: any) => ({ kind: x.kind, ref: x.ref, note: String(x.note ?? x.hint ?? '').slice(0, 90) })) } : { seed, ms: Date.now() - t, result: null });
}
console.log(JSON.stringify(probs, null, 0).slice(0, 3000));
(await import('node:fs')).writeFileSync(process.argv[3], JSON.stringify({ board: 'HS-BUS-A', supply: '/VIN_12V 12 V (HS record)', objectives: sc.objectives, problems: probs }, null, 1));
