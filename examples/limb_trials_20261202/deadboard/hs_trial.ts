// HS trial: import HS boards into Deadboard, report what it understood, and generate fault problems on them.
import { importScenarioOrPcb } from './src/io/kicad';
import { buildConnectivity } from './src/connectivity';
import { netRole, railVoltage } from './src/spice/powertree';
import { evaluateObjectives, verifyScenario } from './src/verify';
import { generateProblem } from './src/scenarios/generate';
import { readFileSync, writeFileSync } from 'node:fs';
const files = process.argv.slice(2, -1), out = process.argv[process.argv.length - 1];
const report: any[] = [];
for (const f of files) {
  const t0 = Date.now(); const row: any = { file: f.split('/projects/').pop()?.split('/examples/').pop() };
  try {
    const sc = importScenarioOrPcb(f.split('/').pop()!, readFileSync(f, 'utf8'));
    const b = sc.board; const conn = buildConnectivity(b);
    const extra = process.env.HS_OBJECTIVES ? JSON.parse(process.env.HS_OBJECTIVES) : null;
    if (extra && f.includes('hs_bus_a')) sc.objectives = extra;
    row.supply = (sc as any).bench ?? (sc as any).board?.supply ?? (sc as any).supply ?? null;
        row.import_ms = Date.now() - t0;
    row.components = b.components.length; row.traces = b.traces.length;
    row.objectives = sc.objectives.length; row.objective_kinds = sc.objectives.map((o: any) => o.kind ?? o.type ?? Object.keys(o)[0]).slice(0, 12);
    row.bench = (sc as any).bench ?? (sc as any).supply ?? null;
    row.supply_rails = (sc.objectives as any[]).map((o) => o.net ?? o.rail).filter(Boolean).slice(0, 12);
    for (const solver of ['fast', 'spice'] as const) {
      try { const ev = evaluateObjectives(structuredClone(b), buildConnectivity(structuredClone(b)), sc.objectives, solver); row[`passes_${solver}`] = ev.allPassed; row[`overloads_${solver}`] = ev.overloads.length; } catch (e: any) { row[`passes_${solver}`] = `error: ${String(e.message ?? e).slice(0, 120)}`; }
    }
    row.problems = [];
    for (const seed of [1, 2, 3, 4, 5]) {
      const g0 = Date.now();
      try {
        const g: any = await generateProblem(sc, b, { solver: 'fast', faults: 2, seed, budgetMs: 15000 });
        row.problems.push(g ? { seed, ms: Date.now() - g0, faults: (g.faults ?? g.scenario?.generated?.faults ?? []).map((x: any) => `${x.kind ?? x.class}:${x.ref ?? x.part ?? ''}`) } : { seed, ms: Date.now() - g0, result: null });
      } catch (e: any) { row.problems.push({ seed, error: String(e.message ?? e).slice(0, 160) }); }
    }
  } catch (e: any) { row.error = String(e.stack ?? e).slice(0, 700); }
  report.push(row); console.log(JSON.stringify(row).slice(0, 900));
}
writeFileSync(out, JSON.stringify({ tool: 'deadboard (git HEAD)', report }, null, 1));
