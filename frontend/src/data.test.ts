import { describe, expect, it } from "vitest";
import { amount, compact, currentNav, destinations, nav, pages, role, type User } from "./data";

it("formats AED without losing fils at dashboard scale", () =>
  expect(amount("18600.25")).toBe("18,600.25"));
it("formats compact AED figures", () => expect(compact(154900)).toBe("154.9K"));

describe("navigation model", () => {
  it("lists the eleven approved modules in order", () =>
    expect(pages).toEqual([
      "Overview",
      "CRM & Sales",
      "Quotations",
      "Projects",
      "My Workspace",
      "Invoices",
      "Finance",
      "Subscriptions & Renewals",
      "Documents",
      "Reports & Analytics",
      "Settings",
    ]));
  it("excludes unapproved modules", () => {
    for (const banned of ["procurement", "inventory", "payroll", "hr"])
      expect(destinations(banned).map((d) => d.key)).toEqual([]);
  });
  it("searches modules and their sub-views case independently", () => {
    expect(destinations(" PROJ ").map((d) => d.key)).toEqual(["projects"]);
    expect(destinations("pipeline").map((d) => d.key)).toEqual(["crm"]);
  });
  it("handles no matches", () => expect(destinations("mango")).toEqual([]));
  it("labels unimplemented modules as planned", () => {
    const live = nav.filter((n) => n.status === "live").map((n) => n.key);
    expect(live).toEqual(["dashboard", "crm", "quotations", "projects", "workspace", "invoices", "accounts", "subscriptions", "reports", "settings"]);
    expect(nav.find((n) => n.key === "documents")?.status).toBe("planned");
    expect(destinations("reconcil").map((d) => d.key)).toEqual([]);
    expect(destinations("expense requests").map((d) => d.key)).toEqual(["accounts"]);
  });
  it("resolves the current module from the path", () => {
    expect(currentNav("/admin/crm").key).toBe("crm");
    expect(currentNav("/admin/").key).toBe("dashboard");
    expect(currentNav("/admin/unknown").key).toBe("dashboard");
  });
});

it("separates administration from financial authority", () => {
  const base: User = {
    id: 2,
    name: "Amir",
    email: "amir@masara.test",
    csrf: "",
    admin: true,
    founder: true,
    canReadFinance: true,
    canWriteFinance: false,
  };
  expect(role(base)).toBe("Founder · Administrator");
  expect(role({ ...base, admin: false, canWriteFinance: true })).toBe("Finance founder");
});
