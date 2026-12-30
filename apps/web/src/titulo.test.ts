import { describe, expect, it } from "vitest";
import { TITULO_APP } from "./titulo";

describe("titulo", () => {
  it("usa o nome do app", () => {
    expect(TITULO_APP).toBe("Agentico");
  });
});
