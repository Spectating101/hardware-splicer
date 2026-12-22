/** Requests to start from. Each begins with something people really have in a drawer; the words are a request, not a result. */
export const EXAMPLES = [
  { from: "A broken inkjet printer", makes: "opens and closes a curtain",
    goal: "Open and close my bedroom curtain. It slides along a rail and needs 600 mm of travel. There is a limit switch at each end. If it jams, stop the motor and beep. I start it with a push button.",
    have: [{ name: "Broken inkjet printer", condition: "powers on, ink heads clogged, carriage still moves" }] },
  { from: "Two cracked phones", makes: "become a fold-up game console",
    goal: "Make me a fold-up handheld out of two old phones. The top phone runs the games, the bottom one is a touch second screen. Around the bottom screen I want a D-pad, A, B, X and Y buttons and one analog stick, and the top phone must see them as an ordinary USB gamepad. When I close the lid, both screens go to sleep.",
    have: [{ name: "Android phone", condition: "cracked back; screen and touch work, boots" }, { name: "Android phone", condition: "dead charging port; screen and touch work, boots" }] },
  { from: "An old aquarium pump", makes: "waters plants while you are away",
    goal: "Water my balcony plants while I am away. Every 12 hours, pump water for 20 seconds. If the bucket runs dry, stop the pump and sound a buzzer.",
    have: [{ name: "Old aquarium pump", condition: "runs, a bit noisy" }] },
  { from: "A power supply and fan from a dead PC", makes: "clear solder smoke off the bench",
    goal: "Pull solder smoke away from my bench. When I press the button, the fan starts. It stops by itself after 10 minutes, or when I press the button again.",
    have: [{ name: "Old PC power supply", condition: "worked when the PC was taken apart" }, { name: "Computer fan", condition: "12 V, 120 mm" }] },
];
