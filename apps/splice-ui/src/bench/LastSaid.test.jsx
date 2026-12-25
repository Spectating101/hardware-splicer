import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { LastSaid } from "./Talk.jsx";
import { BuyInstead } from "./Reading.jsx";

const said = { by: "agent", kind: "say", at: 100, text: "It comes to roughly NT$400." };

it("puts what was said before the design changed below what is so now, with what it comes to today", () => {
  const session = (more = []) => ({ state: "resting", who: { say: "Ann" }, says: [said, ...more] });
  const { container, rerender } = render(<LastSaid session={session()} />);
  expect(container).toHaveTextContent("roughly NT$400");
  expect(container).not.toHaveTextContent("has changed since");
  const later = session([{ by: "agent", kind: "file", at: 200 }]);
  rerender(<LastSaid session={later} />);
  expect(container).toBeEmptyDOMElement();
  rerender(<LastSaid old session={later} now={854} />);
  expect(container).toHaveTextContent("The design has changed since this was said. It now comes to NT$854 with delivery.");
});

it("counts by the parts list once there is one, and names the first guess as what it was", () => {
  const answer = { answer: "salvage", need: "Steady shots", says: "It comes to roughly NT$400.", found: [], build_ntd: 400 };
  const { rerender } = render(<BuyInstead answer={answer} />);
  expect(screen.getByTestId("buy-instead")).toHaveTextContent("Building it: about NT$400, a rough count.");
  rerender(<BuyInstead answer={answer} now={854} />);
  expect(screen.getByTestId("buy-instead")).toHaveTextContent("Building it costs NT$854 with delivery, as the parts list counts it. The first guess was NT$400.");
  expect(screen.getByTestId("buy-instead")).toHaveTextContent("Said before there was a parts list: It comes to roughly NT$400.");
  expect(screen.getByTestId("buy-instead")).not.toHaveTextContent("a rough count");
});
