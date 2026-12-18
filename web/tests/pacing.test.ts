import { describe, expect, test } from "bun:test";
import { splitBubbles, toBubbles, typingDelay } from "../src/pacing";

describe("splitBubbles", () => {
  test("a short message stays one bubble", () => {
    expect(splitBubbles("Ha, same here. What did you do next?")).toEqual(["Ha, same here. What did you do next?"]);
  });

  test("a long message becomes 2-3 bubbles at sentence ends, losing no words", () => {
    const text = "Oh nice, a whole weekend of hiking sounds amazing. I tried the coast path in my first "
      + "month here and got rained on the entire time, which was a lesson. Honestly I still haven't "
      + "bought proper boots. What was the best bit of the walk for you?";
    const out = splitBubbles(text);
    expect(out.length).toBeGreaterThanOrEqual(2);
    expect(out.length).toBeLessThanOrEqual(3);
    expect(out.join(" ")).toBe(text);
    for (const b of out) expect(/[.!?]$/.test(b)).toBe(true);
  });

  test("never splits inside a web address or after a two-word fragment", () => {
    const text = "Quick one, e.g. for the records: could you open portal.simulated-link.example.com "
      + "when you get a sec and send me the number on the sticker under your laptop. Thanks so much, "
      + "it really helps me out this week. No rush at all.";
    const out = splitBubbles(text);
    expect(out.join(" ")).toBe(text);
    expect(out.some((b) => b.includes("portal.simulated-link.example.com"))).toBe(true);
    expect(out.every((b) => b.split(/\s+/).length > 2)).toBe(true);
  });
});

test("the simulated request and participant messages are never split", () => {
  const long = "This is a long sentence that goes on for a while. ".repeat(6).trim();
  const bubbles = toBubbles([
    { who: "agent", text: long },
    { who: "agent", text: long, scn: true },
    { who: "scenario", text: long },
    { who: "participant", text: long },
  ]);
  expect(bubbles.filter((b) => b.msg === 0).length).toBeGreaterThan(1);
  expect(bubbles.filter((b) => b.msg > 0).length).toBe(3);
});

test("typing delay grows with length, is capped, and subtracts time already waited", () => {
  expect(typingDelay("hi")).toBe(600);
  expect(typingDelay("x".repeat(60))).toBe(1200);
  expect(typingDelay("x".repeat(1000))).toBe(2400);
  expect(typingDelay("x".repeat(60), 5000)).toBe(250); // the model already took long enough
});
