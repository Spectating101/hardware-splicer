/** HS is asked while the scene runs, and only what it answers is shown: whether a supply suits a contact. Nothing is kept, and no answer is made up here. */

/** The figures a model carries for its scene, without where each is from (that stays in the model). */
export const figuresOf = (extras) => Object.fromEntries(Object.entries(extras.figures ?? {}).map(([k, f]) => [k, f.is]));

/**
 * ``read(goal, have)``: HS's reading of a request (buildsApi.readWords). ``goal``: the sentence that names the need, ``device``: whose contact it is, ``by``: its name there, ``amps``: what the supply can give.
 * Gives {contact: the figures of the contact, offer(volts): {state, why, missing}}.
 */
export async function contactOf(read, { goal, device, by, amps }) {
  const look = async (volts) => {
    const { joins } = await read(goal, [{ name: device }, { name: `${volts} V ${amps} A adapter` }]);
    const need = joins?.needs?.find((n) => n.what === "power" && n.by === by); const said = need?.sources?.find((s) => s.device !== device);
    if (!need?.figures || !said) throw new Error("HS has no answer for this contact.");
    return { need, said };
  };
  const offer = async (volts) => { const { said } = await look(volts); return { state: said.state, why: said.why, missing: said.missing?.name ?? null }; };
  const { need: { figures: f, say } } = await look(12);
  return { contact: { from_v: f.v[0], to_v: f.v[1], limit_v: f.limit_v, boot_v: f.boot_min_v, amps: f.a_peak, says: say }, offer };
}
