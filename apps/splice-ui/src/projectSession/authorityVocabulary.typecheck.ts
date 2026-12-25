// Compile-time guard, checked by `npm run typecheck`: approval words outside the backend's own
// vocabulary are type errors. If this line stops being an error, someone has widened a state
// union to include a readiness or approval claim; that is a bug, not progress.
import type { TransitionKind } from "./checkTransition";

// @ts-expect-error a check transition is not a grade
export const transitionGood: TransitionKind = "good";
