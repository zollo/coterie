import { describe, expect, it } from "vitest";
import { entryLabel, fmtScore, scoreTier } from "./util";

describe("util", () => {
  it("formats scores", () => {
    expect(fmtScore(null)).toBe("—");
    expect(fmtScore(8)).toBe("8");
    expect(fmtScore(7.5)).toBe("7.5");
    expect(fmtScore(9.25)).toBe("9.25");
  });
  it("labels seasons", () => {
    expect(entryLabel({ title: "Paradise", kind: "tv", season: 2 })).toBe("Paradise · Season 2");
    expect(entryLabel({ title: "Paradise", kind: "tv", season: null })).toBe("Paradise · Series");
    expect(entryLabel({ title: "Her", kind: "movie", season: null })).toBe("Her");
  });
  it("tiers", () => {
    expect(scoreTier(0)).toBe("low");
    expect(scoreTier(9.5)).toBe("top");
    expect(scoreTier(undefined)).toBe("none");
  });
});

describe("safeNext", () => {
  it("only follows local paths", async () => {
    const { safeNext } = await import("./util");
    expect(safeNext("/p/123/deck")).toBe("/p/123/deck");
    expect(safeNext("//evil.example")).toBe("/parties");
    expect(safeNext("https://evil.example")).toBe("/parties");
    expect(safeNext(null)).toBe("/parties");
  });
});
