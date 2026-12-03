import { describe, expect, it } from "vitest";
import { aed, cleanAmount, financeLink, statusClass, validAmount } from "./api";
import { parseStatement } from "./Forms";
import { renewalStage } from "../subscriptions/Subscriptions";

describe("AED amounts", () => {
  it("formats two decimals with grouping", () => {
    expect(aed("57050")).toBe("57,050.00");
    expect(aed("0.1")).toBe("0.10");
    expect(aed(null)).toBe("0.00");
  });
  it("accepts positive decimal strings with at most two decimals", () => {
    expect(validAmount("1,250.50")).toBe(true);
    expect(validAmount("0.01")).toBe(true);
    for (const bad of ["0", "-5", "1.005", "abc", "", "1e3"]) expect(validAmount(bad)).toBe(false);
    expect(cleanAmount(" 12,000.00 ")).toBe("12000.00");
  });
});

it("parses a pasted CSV bank statement", () => {
  const rows = parseStatement("Date,Description,Amount,Reference\n2026-11-03, Client receipt , 2,000.00 ,R1\n2026-11-04,Bank fee,-25");
  // The thousands comma splits the field, so amounts must be pasted without grouping.
  expect(rows[1]).toEqual({ date: "2026-11-04", description: "Bank fee", amount: "-25", reference: "" });
  expect(rows).toHaveLength(2);
});

it("maps renewal reminders to the 30/15/7/1-day windows", () => {
  expect(renewalStage(45).label).toBe("Scheduled");
  expect(renewalStage(30).label).toBe("Due within 30 days");
  expect(renewalStage(15).label).toBe("Due within 15 days");
  expect(renewalStage(7).label).toBe("Due within 7 days");
  expect(renewalStage(1).label).toBe("Due within 1 day");
  expect(renewalStage(-1).label).toBe("Expired");
});

it("builds finance links and request status styles", () => {
  expect(financeLink()).toBe("/admin/accounts");
  expect(financeLink("reports", "report=cash-flow")).toBe("/admin/accounts?view=reports&report=cash-flow");
  expect(statusClass("submitted")).toBe("warn");
  expect(statusClass("recorded")).toBe("ok");
  expect(statusClass("rejected")).toBe("bad");
});
