import { describe, expect, it } from "vitest";
import { obstacles } from "./obstacles.js";

const only = (line) => obstacles([line])[0].items[0];

describe("what stands in the way", () => {
  it("sorts HS's failure lines into a few groups a person can take one at a time", () => {
    const groups = obstacles(["model: there is no 3D model of the machine: make design/cad/assembly.step with hs_machine_model", "price: Reed switch: the link is dead: the page does not exist (404) (https://shop.example/1)",
      "enclosure: missing *assembly*.step artifact (cannot verify 0-overlap / 0-loose fit vacuously)", "controller.sketch: a.ino line 3: this code is switched off", "the acceptance suite exited with code 1"]);
    expect(groups.map((g) => [g.title, g.count])).toEqual([["Prices and parts list", 1], ["The program", 1], ["Shape and 3D model", 1]]);
    expect(groups[2].items[0].says).toBe("There is no 3D model of the machine.");
  });

  it("says why a price does not hold, with the part and the link apart", () => {
    expect(only("price: Cat6 cable, 0.5 m (link): the link was made up: no product has the number DCAC85-XYZ, which ends in a filler (https://shop.example/x)"))
      .toEqual({ name: "Cat6 cable, 0.5 m (link)", says: "The shop link was invented. No such product exists.", link: null, more: 0 });
    // HS does not know whether this one was invented, so neither does the page
    expect(only("price: Pro Micro: there is no product at the link: Ruten knows no listing; HS cannot tell whether it was made up or is long gone (https://shop.example/y)").says).toBe("The link leads to no product.");
    expect(only("price: Buzzer: the price is NT$25, but LCSC asks NT$8.73 for \"YUEXIN\" (https://shop.example/z)")).toMatchObject({ says: "The design says NT$25, LCSC asks NT$8.73.", link: "https://shop.example/z" });
  });

  it("leaves the instructions to the designer off, and says the same fault once", () => {
    expect(only("form.thickness: 36.1 mm thick, 1.3 times as thick as the RG35XXSP. Change the form, or say why in machine.json form.reasons.thickness").says).toBe("36.1 mm thick, 1.3 times as thick as the RG35XXSP.");
    expect(only("model: Silicone tube (8 mm): it is in the parts list, but nothing in the model shows it; if a body has it under another name, say which in model.shows in machine.json")).toMatchObject({ name: "Silicone tube (8 mm)", says: "Not drawn in the 3D model." });
    const [program] = obstacles(["controller.sketch: a.ino lines 1-4: this code is switched off", "controller.sketch: a.ino lines 9-12: this code is switched off"]);
    expect(program).toMatchObject({ count: 2, items: [{ more: 1 }] });
  });

  it("still says something when all it has is that the run ended", () => {
    expect(obstacles(["the acceptance suite exited with code 1"])[0].items[0].says).toMatch(/ended with an error/);
    expect(obstacles([])).toEqual([]);
  });
});
