// Shared components: option translation, status badges, money formatting and decimal validation.
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import km from "@/lib/locales/km.json";
import { setCurrentLang } from "@/lib/i18n";
import { isDecimal, label, money } from "@/lib/utils";
import { NativeSelect } from "@/components/ui/primitives";
import { StatusBadge } from "@/components/common";

const KM = km as Record<string, string>;
afterEach(() => { cleanup(); setCurrentLang("en"); });

describe("NativeSelect", () => {
  it("shows status codes by their label but keeps the code as the value", () => {
    setCurrentLang("km");
    render(<NativeSelect aria-label="s" defaultValue="IN_GRACE"><option value="">All</option>{["ACTIVE", "IN_GRACE"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>);
    const opts = screen.getAllByRole("option") as HTMLOptionElement[];
    expect(opts[2].value).toBe("IN_GRACE");
    expect(opts[2].textContent).toBe(KM["In grace"]);
    expect(opts[1].textContent).toBe(KM["Active"]);
    expect((screen.getByLabelText("s") as HTMLSelectElement).value).toBe("IN_GRACE");
  });
  it("leaves English options as written", () => {
    render(<NativeSelect aria-label="s"><option>ACTIVE</option><option value="x">{"Something " + "dynamic"}</option></NativeSelect>);
    const opts = screen.getAllByRole("option") as HTMLOptionElement[];
    expect(opts[0].value).toBe("ACTIVE");
    expect(opts[1].textContent).toBe("Something dynamic");
  });
});

describe("StatusBadge", () => {
  it("renders the label in the selected language and a dash when empty", () => {
    const { rerender } = render(<StatusBadge status="REDEMPTION_PAID" />);
    expect(screen.getByText("Redemption paid")).toBeTruthy();
    setCurrentLang("km");
    rerender(<StatusBadge status="REDEMPTION_PAID" />);
    expect(screen.getByText(KM["Redemption paid"])).toBeTruthy();
    rerender(<StatusBadge status={null} />);
    expect(screen.getByText("—")).toBeTruthy();
  });
});

describe("money and decimals", () => {
  it("formats with the currency's minor units and never uses floats", () => {
    expect(money("1234.5", "USD")).toMatch(/1,234\.50/);
    expect(money("-0.10", "USD")).toMatch(/^[−-]0.10/);
    expect(money(null)).toBe("—");
    expect(label("PENDING_APPROVAL")).toBe("Pending approval");
  });
  it("accepts only plain decimal strings within the allowed places", () => {
    expect(isDecimal("10.25")).toBe(true);
    expect(isDecimal("10.255")).toBe(false);
    expect(isDecimal("1e3")).toBe(false);
    expect(isDecimal("-5")).toBe(false);
    expect(isDecimal("100", 0)).toBe(true);
    expect(isDecimal("100.5", 0)).toBe(false);
  });
});
