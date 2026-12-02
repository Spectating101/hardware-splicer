// Hardware Splicer driver for DEADBOARD.
// Copied to <clone>/.hs/hs_scenario.ts and run via `npx tsx .hs/hs_scenario.ts <args.json>`.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { importScenarioOrPcb } from '../src/io/kicad';
import { addBenchSupply } from '../src/io/benchSupply';
import { serializeScenario } from '../src/io/format';
import { buildConnectivity } from '../src/connectivity';
import { evaluateObjectives } from '../src/verify';
import { generateProblem } from '../src/scenarios/generate';

interface SupplyArg {
  net: string;
  volts: number;
  why?: string;
}

interface ScenarioArgs {
  pcb: string;
  title?: string;
  supply?: SupplyArg | null;
  objectives: Array<Record<string, unknown>>;
  problems?: number;
  faults?: number;
  seed?: number;
  out_dir: string;
}

function toScenarioText(sc: any): string {
  const out = serializeScenario(sc);
  return typeof out === 'string' ? out : JSON.stringify(out, null, 2);
}

async function main(): Promise<void> {
  const argsPath = process.argv[2];
  if (!argsPath) {
    throw new Error('usage: hs_scenario.ts <args.json>');
  }
  const args: ScenarioArgs = JSON.parse(readFileSync(argsPath, 'utf8'));
  const errors: string[] = [];

  mkdirSync(args.out_dir, { recursive: true });

  const pcbSrc = readFileSync(args.pcb, 'utf8');
  const scenario: any = importScenarioOrPcb(basename(args.pcb), pcbSrc);
  const board: any = scenario.board;

  if (args.supply) {
    const added = addBenchSupply(
      board,
      {
        net: String(args.supply.net),
        volts: Number(args.supply.volts),
        assumed: false,
        why: String(args.supply.why ?? 'supplied by Hardware Splicer'),
      },
      () => board.nextId++,
    );
    if (!added) {
      errors.push(`addBenchSupply failed for net ${args.supply.net}`);
    }
  }

  scenario.objectives = args.objectives ?? [];
  if (args.title) {
    scenario.meta = { ...(scenario.meta ?? {}), title: String(args.title) };
  }

  let objectivesPass = false;
  let objectiveDetails: unknown[] = [];
  try {
    // Build connectivity from the same board object passed to evaluateObjectives.
    const evalBoard = structuredClone(board);
    const ev: any = evaluateObjectives(
      evalBoard,
      buildConnectivity(evalBoard),
      scenario.objectives,
      'fast',
    );
    objectivesPass = Boolean(ev?.allPassed);
    objectiveDetails = (ev?.results ?? []).map((r: any) =>
      typeof r === 'string' ? r : (r?.detail ?? r),
    );
  } catch (err: any) {
    errors.push(`evaluateObjectives: ${String(err?.message ?? err)}`);
  }

  const baseScenarioPath = join(args.out_dir, 'scenario.pcbfix.json');
  writeFileSync(baseScenarioPath, toScenarioText(scenario), 'utf8');

  const count = Math.max(0, Number(args.problems ?? 5));
  const faults = Math.min(3, Math.max(1, Number(args.faults ?? 2)));
  const startSeed = Number(args.seed ?? 1);
  const problems: Array<{
    seed: number;
    faults: Array<{ kind: string; ref: string }>;
    file: string | null;
  }> = [];

  for (let i = 0; i < count; i++) {
    const s = startSeed + i;
    try {
      const generated: any = await generateProblem(scenario, board, {
        solver: 'fast',
        faults,
        seed: s,
        budgetMs: 15000,
      });
      if (!generated) {
        continue;
      }
      const rawFaults: any[] =
        generated.faults ?? generated.scenario?.generated?.faults ?? [];
      const faultList = rawFaults.map((x: any) => ({
        kind: String(x?.kind ?? x?.class ?? ''),
        ref: String(x?.ref ?? x?.part ?? ''),
      }));

      let problemFile: string | null = null;
      const problemScenario =
        generated.scenario ??
        (generated.board
          ? {
              ...scenario,
              board: generated.board,
              generated: { seed: s, faults: rawFaults },
            }
          : null);
      if (problemScenario) {
        problemFile = join(args.out_dir, `problem-${s}.pcbfix.json`);
        writeFileSync(problemFile, toScenarioText(problemScenario), 'utf8');
      }

      problems.push({ seed: s, faults: faultList, file: problemFile });
    } catch (err: any) {
      errors.push(`seed ${s}: ${String(err?.message ?? err)}`);
    }
  }

  const output = {
    components: Array.isArray(board?.components) ? board.components.length : 0,
    traces: Array.isArray(board?.traces) ? board.traces.length : 0,
    objectives_pass: objectivesPass,
    objective_details: objectiveDetails,
    problems,
    errors,
  };
  console.log(JSON.stringify(output));
}

main().catch((err: any) => {
  console.log(
    JSON.stringify({
      components: 0,
      traces: 0,
      objectives_pass: false,
      objective_details: [],
      problems: [],
      errors: [String(err?.message ?? err)],
    }),
  );
  process.exitCode = 1;
});
