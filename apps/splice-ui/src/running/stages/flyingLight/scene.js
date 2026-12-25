/** The flying-picture light, for the running view: its figures and the picture it throws come out of the model, each figure with where it is from (``extras.figures``); how it moves is the controller's own planner. */
import { figuresOf } from "../../kit/ask.js";
import { mount as light } from "./index.js";

export async function mount(el, { model, extras }) {
  const picture = URL.createObjectURL(new Blob([await model.parser.getDependency("bufferView", extras.picture)], { type: "image/png" }));
  const api = await light(el, { model, figures: figuresOf(extras), picture });
  return { alone: true, light: api, dispose() { URL.revokeObjectURL(picture); api.dispose(); } };
}
