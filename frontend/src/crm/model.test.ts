import { describe, expect, it } from "vitest";
import { dubaiDate, recordLink, stages, text } from "./model";
describe("CRM view data", () => {
  it("shows UTC meeting times on their Dubai calendar day", () => {
    expect(dubaiDate("2026-12-01T21:30:00+00:00")).toContain("2 Dec 2026");
    expect(dubaiDate("2026-12-01T21:30:00+00:00")).toContain("01:30");
  });
  it("keeps date-only deadlines on the selected day", () =>
    expect(dubaiDate("2026-12-01")).toBe("1 Dec 2026"));
  it("links the client and opportunity as independent records", () => {
    expect(recordLink("client", 7)).toBe("/admin/crm?client=7");
    expect(recordLink("lead", 7)).toBe("/admin/crm?lead=7");
  });
  it("preserves zero estimates and handles missing values", () => {
    expect(text({ id: 7, value: 0 }, "value")).toBe("0");
    expect(text(undefined, "value")).toBe("");
    expect(stages.slice(-2)).toEqual(["Won", "Lost"]);
  });
});
import { eventLabel, initials, openStages, relative } from "./model";
describe("CRM timeline helpers", () => {
  it("labels known and unknown events", () => {
    expect(eventLabel("lead.converted")).toBe("Converted to client");
    expect(eventLabel("custom.kind")).toBe("custom kind");
  });
  it("describes recent times relatively", () => {
    const now = Date.parse("2026-12-03T10:00:00Z");
    expect(relative("2026-12-03T09:55:00+00:00", now)).toBe("5 min ago");
    expect(relative("2026-12-03T07:00:00+00:00", now)).toBe("3 h ago");
    expect(relative("2026-12-01T10:00:00+00:00", now)).toBe("2 d ago");
  });
  it("derives initials and open stages", () => {
    expect(initials("Juniper Design (sample)")).toBe("JD");
    expect(openStages).not.toContain("Won");
    expect(openStages).toHaveLength(6);
  });
});
