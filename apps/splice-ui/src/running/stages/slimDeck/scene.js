/** The slim deck, for the running view: its figures come from HS, asked now, and from the model itself, each with where it is from (``extras.figures``). */
import { contactOf, figuresOf } from "../../kit/ask.js";
import { mount as deck } from "./index.js";

export async function mount(el, { model, extras, ask }) {
  const { contact, offer } = await contactOf(ask, extras.contact);
  const figures = { contact, ask: offer, offers: { 12: await offer(12) }, ...figuresOf(extras) };
  const api = await deck(el, { model, figures });
  return { alone: true, deck: api, dispose: api.dispose };
}
