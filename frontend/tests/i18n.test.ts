// Interface and server-text translation (FR-DOC-010).
import { describe, expect, it } from "vitest";
import km from "@/lib/locales/km.json";
import kmServer from "@/lib/locales/km-server.json";
import { localName, setCurrentLang, t, ts } from "@/lib/i18n";

describe("t()", () => {
  it("returns English unchanged and Khmer when selected", () => {
    expect(t("Customers", undefined, "en")).toBe("Customers");
    expect(t("Customers", undefined, "km")).toBe((km as Record<string, string>)["Customers"]);
  });
  it("fills placeholders in both languages and falls back to English for unknown text", () => {
    expect(t("Next {n} days", { n: 7 }, "en")).toBe("Next 7 days");
    expect(t("Next {n} days", { n: 7 }, "km")).toContain("7");
    expect(t("A sentence nobody translated", undefined, "km")).toBe("A sentence nobody translated");
  });
});

describe("ts() for server messages", () => {
  it("is a no-op in English", () => {
    setCurrentLang("en");
    expect(ts("Contract is REDEEMED")).toBe("Contract is REDEEMED");
  });
  it("matches templates, keeps the values and shows status codes by their label", () => {
    expect(ts("Payment exceeds the outstanding balance of 512.50", "km")).toContain("512.50");
    expect(ts("Payment exceeds the outstanding balance of 512.50", "km")).not.toContain("exceeds");
    const status = ts("Contract is REDEEMED", "km");
    expect(status).toContain((km as Record<string, string>)["Redeemed"]);
    expect(status).not.toContain("REDEEMED");
  });
  it("translates nested calculation explanations and reason lists", () => {
    const e = ts("Accrued interest 2026-11-01 → 2026-11-29: 500.00 × 0.03 (monthly) × 28 days ÷ 30 = 14.0000 → 14.00", "km");
    expect(e).toMatch(/500\.00 × 0\.03/);
    expect(e).not.toMatch(/monthly|days|Accrued/);
    const r = ts("Not eligible for forfeiture review: Past grace end (2026-12-01); No payment in the last 14 day(s)", "km");
    expect(r).toContain("2026-12-01");
    expect(r).not.toMatch(/Past grace|No payment/);
  });
  it("keeps every placeholder of every server template", () => {
    for (const [en, kh] of Object.entries(kmServer as Record<string, string>)) {
      const n = en.split("{}").length - 1;
      const used = new Set([...kh.matchAll(/\{(\d+)\}/g)].map((m) => Number(m[1])));
      expect([...used].sort(), en).toEqual([...Array(n).keys()]);
    }
  });
  it("leaves unknown text and empty values alone", () => {
    expect(ts("Something the catalogue does not know", "km")).toBe("Something the catalogue does not know");
    expect(ts(null, "km")).toBe("");
  });
});

describe("localName()", () => {
  it("uses the Khmer name only when Khmer is selected and present", () => {
    expect(localName("Main Branch", "សាខាធំ", "km")).toBe("សាខាធំ");
    expect(localName("Main Branch", null, "km")).toBe("Main Branch");
    expect(localName("Main Branch", "សាខាធំ", "en")).toBe("Main Branch");
  });
});

describe("catalogue", () => {
  it("has no empty translations", () => {
    for (const cat of [km, kmServer] as Record<string, string>[]) for (const [k, v] of Object.entries(cat)) expect(v.trim(), k).not.toBe("");
  });
});
