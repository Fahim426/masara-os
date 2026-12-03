import { test, expect, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const dir = resolve(process.env.MASARA_SHOTS || "../.local/screenshots", "phase3");
mkdirSync(dir, { recursive: true });
const accounts = JSON.parse(readFileSync("../.local/private/test-founders.json", "utf8"));

async function login(page: Page, i = 1) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address").fill(accounts[i].email);
  await page.getByLabel("Password", { exact: true }).fill(accounts[i].password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
}
async function capture(page: Page, name: string, full = false) {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), {
      message: name + " viewport overflow",
    })
    .toBeLessThanOrEqual(0);
  await page.screenshot({ path: resolve(dir, name + ".png"), animations: "disabled", fullPage: full });
}
/** Desktop and phone captures; full pages on the phone, viewport only for dialogs. */
async function pair(page: Page, shot: string, full: boolean | "page" = "page") {
  for (const [w, h] of [
    [1440, 900],
    [390, 844],
  ]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(150);
    await capture(page, shot + "-" + w, full === "page" ? w < 800 : full);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test("delivery workflow: client → project → team → milestones → tasks → update → complete → progress → report", async ({ page }) => {
  test.setTimeout(240000);
  page.setDefaultTimeout(10000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const field = (name: string) => page.getByLabel(name, { exact: true });
  const section = (name: string | RegExp) =>
    page.getByRole("navigation", { name: "Project sections" }).getByRole("link", { name });
  const box = (name: string) => page.getByRole("textbox", { name, exact: true });
  const choice = (name: string) => page.getByRole("combobox", { name, exact: true });
  const stamp = Date.now();
  const client = "Cedar Studio (sample " + stamp + ")";
  const project = "Cedar website rebuild " + stamp;

  // 1. A CRM client to deliver for.
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("menuitem", { name: "New client" }).click();
  await field("Client name").fill(client);
  await button("Save").click();
  await expect(page.getByRole("heading", { name: client, exact: true })).toBeVisible();

  // 2. Project from the global Create menu, linked to that client with a teammate.
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("menuitem", { name: "New project" }).click();
  const form = page.getByRole("dialog", { name: "New project" });
  await expect(form).toBeVisible();
  await field("Project name").fill(project);
  await field("Find client").fill("Cedar Studio (sample " + stamp);
  await expect(form.getByRole("option", { name: client })).toHaveCount(1);
  await page.getByRole("combobox", { name: "Client", exact: true }).selectOption({ label: client });
  await field("Deadline").fill("2027-01-29");
  await field("Planned budget (AED)").fill("42000");
  await field("Estimated hours").fill("120");
  const mate = form.locator(".team-pick label").first();
  const mateName = (await mate.innerText()).trim();
  await mate.locator("input").check();
  await field("Scope and notes").fill("Discovery, design system and a five-page marketing site.");
  await pair(page, "project-form", false);
  await button("Save project").click();
  await expect(page.getByRole("heading", { name: project })).toBeVisible();
  await expect(page.getByText("Project created.")).toBeVisible();
  await expect(page.locator(".team-list").getByText(mateName)).toBeVisible();
  await expect(page.getByText("AED 42,000")).toBeVisible();

  // 3. Milestones.
  for (const [m, due] of [
    ["Discovery signed off", "2026-12-18"],
    ["Site launched", "2027-01-29"],
  ]) {
    await field("New milestone").fill(m);
    await field("Milestone due date").fill(due);
    await page.locator("form.inline-add").getByRole("button", { name: "Add" }).click();
    await expect(page.locator(".milestones").getByText(m)).toBeVisible();
  }

  // 4. Tasks: one for me (default assignee), one for the teammate.
  const tasks = ["Stakeholder interviews " + stamp, "Wireframes " + stamp, "Content inventory " + stamp];
  await section(/^Tasks/).click();
  for (const [i, title] of tasks.entries()) {
    await page.locator(".toolbar").getByRole("button", { name: "New task" }).click();
    await field("Task title").fill(title);
    if (i === 2) await choice("Assignee").selectOption({ label: mateName });
    await field("Deadline").fill("2026-12-" + (17 + i));
    await choice("Milestone").selectOption({ label: "Discovery signed off" });
    await button("Save task").click();
    // Saving opens the task; add a subtask and a comment to the first one.
    const detail = page.getByRole("dialog", { name: new RegExp(title) });
    await expect(detail).toBeVisible();
    if (i === 0) {
      await detail.getByLabel("New subtask").fill("Book interview slots");
      await detail.getByRole("region", { name: "Subtasks" }).getByRole("button", { name: "Add" }).click();
      await expect(detail.getByText("Book interview slots")).toBeVisible();
      await detail.getByLabel("New comment").fill("Client prefers mornings for interviews.");
      await detail.getByRole("button", { name: "Comment" }).click();
      await expect(detail.locator(".comments").getByText("Client prefers mornings")).toBeVisible();
      await pair(page, "task-detail", false);
      await detail.getByRole("checkbox").first().click();
      await expect(detail.getByText("1/1")).toBeVisible();
    }
    await detail.getByRole("button", { name: "Close dialog" }).click();
  }

  // 5. Board: drag one task, then use the accessible Move menu for another.
  const board = page.getByRole("region", { name: "Task board" });
  await expect(board.locator("article")).toHaveCount(3);
  await pair(page, "task-board");
  const doing = board.getByRole("region", { name: "In progress column" });
  await board.locator("article").filter({ hasText: tasks[1] }).dragTo(doing);
  await expect(doing.locator("article").filter({ hasText: tasks[1] })).toBeVisible();
  await expect(page.getByText(tasks[1] + " moved to In progress.")).toBeVisible();
  await page.getByRole("button", { name: "Move " + tasks[0] + " to status" }).click();
  await page.getByRole("menuitem", { name: "Move to Done" }).click();
  await expect(board.getByRole("region", { name: "Done column" }).locator("article").filter({ hasText: tasks[0] })).toBeVisible();
  // List layout offers a plain select per task.
  await page.getByRole("group", { name: "Task layout" }).getByRole("button", { name: "List" }).click();
  await expect(field("Status of " + tasks[1])).toHaveValue("In progress");
  await page.getByRole("group", { name: "Task layout" }).getByRole("button", { name: "Board" }).click();

  // 6. Internal meeting and a file on the project.
  await section("Overview").click();
  await button("Record meeting").click();
  await field("Meeting time (Dubai) *").fill("2026-12-03T10:30");
  await field("Discussion summary *").fill("Kick-off with the delivery team");
  await field("Decisions").fill("Weekly demo on Thursdays");
  await button("Save meeting").click();
  await expect(page.getByText("Meeting recorded.")).toBeVisible();
  await page.getByLabel("Attach file").first().setInputFiles({
    name: "brief.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("Cedar brief: five pages, bilingual."),
  });
  await expect(page.getByText("brief.txt attached.")).toBeVisible({ timeout: 60000 });
  await section("Files & meetings").click();
  await expect(page.locator(".file-list").getByText("brief.txt")).toBeVisible();
  await expect(page.locator(".meeting-list").getByText("Kick-off with the delivery team")).toBeVisible();

  // 7. Progress counts subtasks: the done subtask and the done task make 2 of 4.
  await section("Overview").click();
  await expect(page.getByText("2 of 4 tasks done")).toBeVisible();
  await expect(page.getByRole("progressbar", { name: "Project progress" })).toHaveAttribute("aria-valuenow", "50");
  await pair(page, "project-profile", true);

  // 8. My Workspace: complete a task and send the daily update in under 30 seconds.
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "My Workspace" }).click();
  await expect(page.getByRole("heading", { name: "My Workspace" })).toBeVisible();
  await page.getByRole("checkbox", { name: "Mark " + tasks[1] + " done" }).click();
  await expect(page.getByRole("checkbox", { name: "Mark " + tasks[1] + " done" })).toHaveCount(0);
  const started = Date.now();
  await box("Completed").fill("Finished stakeholder interviews and wireframes for " + project + ".");
  await box("Plan for tomorrow").fill("Start the content inventory with " + mateName + ".");
  await box("Blockers").fill("Waiting on brand assets from the client.");
  await page.getByRole("button", { name: /^(Send update|Update)$/ }).click();
  await expect(page.getByText("Update saved.")).toBeVisible();
  expect(Date.now() - started).toBeLessThan(30000);
  // Optional time logging.
  await choice("Project").click();
  await choice("Project").fill(project);
  await page.getByRole("option", { name: project }).first().click();
  await field("Hours").fill("2");
  await field("Minutes").fill("30");
  await button("Log time").click();
  await expect(page.locator(".time-list").getByText(project).first()).toBeVisible();
  await pair(page, "my-workspace");

  // 9. Progress reflects completion; data survives a full reload.
  await page.goto("/admin/projects");
  await expect(page.getByRole("link", { name: new RegExp(project) })).toBeVisible();
  await page.reload();
  await page.getByRole("link", { name: new RegExp(project) }).click();
  await expect(page.getByText("3 of 4 tasks done")).toBeVisible();
  await expect(page.getByText("2.5 h logged")).toBeVisible();
  await section("Timeline").click();
  for (const label of [/Task created/, /Milestone added/, /Meeting recorded/, /File attached/, /Time logged/])
    await expect(page.locator(".timeline").getByText(label).first()).toBeVisible();
  await capture(page, "project-timeline-1440");

  // 10. Team report for the week.
  await page.goto("/admin/projects?view=report");
  await expect(page.getByRole("region", { name: "Weekly totals" })).toBeVisible();
  await expect(page.getByText(tasks[1]).first()).toBeVisible();
  await expect(page.getByText("Waiting on brand assets from the client.").first()).toBeVisible();
  await pair(page, "weekly-report", true);
  const csv = await page.request.get("/api/erp/v1/projects/reports/weekly.csv");
  expect(csv.status()).toBe(200);
  expect(await csv.text()).toContain("Waiting on brand assets");

  // 11. Global search, reminders, the overview, the dashboard and dark mode.
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "Search workspace" }).fill("Content inventory " + stamp);
  await expect(page.getByRole("option", { name: new RegExp("Content inventory " + stamp) })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.goto("/admin/projects");
  await expect(page.getByRole("region", { name: "Project metrics" })).toBeVisible();
  await pair(page, "projects-overview");
  await page.goto("/admin/projects?view=tasks&mine=0");
  // Project data persists across runs in the test schema, so find this run's task rather than rely on page one.
  await page.getByRole("searchbox", { name: "Search tasks" }).fill(String(stamp));
  await expect(page.getByText(tasks[2]).first()).toBeVisible();
  await capture(page, "all-tasks-1440");
  await page.goto("/admin/dashboard");
  await expect(page.locator(".card").filter({ hasText: "Active projects" }).getByText(project)).toBeVisible();
  await capture(page, "dashboard-live-projects-1440", true);
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.goto("/admin/projects");
  await page.getByRole("link", { name: new RegExp(project) }).click();
  await section(/^Tasks/).click();
  await expect(page.getByRole("region", { name: "Task board" })).toBeVisible();
  await capture(page, "task-board-dark-1440");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "My Workspace" }).click();
  await expect(page.getByRole("heading", { name: "My Workspace" })).toBeVisible();
  await capture(page, "my-workspace-dark-1440", true);
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  expect(errors).toEqual([]);
});

test("teammate sees shared delivery data; budgets stay out of finance", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, 2);
  await page.goto("/admin/projects?view=activity");
  await expect(page.getByRole("heading", { name: "Team activity" })).toBeVisible();
  await capture(page, "team-activity-390", true);
  await page.goto("/admin/reports");
  await expect(page.getByRole("heading", { name: /Operational exports/ })).toBeVisible();
  await expect(page.getByText(/never revenue or expenses/)).toBeVisible();
  const csv = await page.request.get("/api/erp/v1/projects/projects.csv");
  expect(csv.status()).toBe(200);
});
