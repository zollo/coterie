import { describe, expect, it } from "vitest";
// Vite's ?raw import reads the backend file as text (tests run from the repo checkout).
import catalog from "../../../backend/app/services/catalog.py?raw";
import { SERVICES } from "./services";

describe("services", () => {
  it("mirrors the backend catalog", () => {
    const keys = [...catalog.matchAll(/Service\("([a-z]+)", "([^"]+)"/g)].map((m) => [m[1], m[2]]);
    expect(SERVICES.map((s) => [s.key, s.label])).toEqual(keys);
  });
});
