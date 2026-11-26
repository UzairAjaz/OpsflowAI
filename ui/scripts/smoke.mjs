import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const baseUrl = process.env.UI_BASE_URL || "http://127.0.0.1:5173";
mkdirSync(".tmp", { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
const errors = [];

page.on("console", (message) => {
  if (message.type() === "error") errors.push(message.text());
});
page.on("pageerror", (error) => errors.push(error.message));

await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(3500);

console.log("url:", page.url());
console.log("title:", await page.title());
console.log("dashboard:", (await page.locator("body").innerText()).slice(0, 700));
await page.screenshot({ path: ".tmp/dashboard.png", fullPage: true });

await page.locator("aside").getByRole("link", { name: "Settings" }).click();
await page.waitForTimeout(1000);
await page.screenshot({ path: ".tmp/settings.png", fullPage: true });

await page.getByRole("tab", { name: "Kill switch" }).click();
await page.waitForTimeout(800);
await page.screenshot({ path: ".tmp/kill-switch.png", fullPage: true });

await page.getByRole("tab", { name: "Project profiles" }).click();
await page.getByRole("button", { name: "Add project" }).first().click();
await page.waitForTimeout(300);
console.log("dialog visible:", await page.getByRole("dialog").isVisible());
await page.screenshot({ path: ".tmp/add-project.png", fullPage: true });
await page.getByRole("button", { name: "Cancel" }).click();
await page.waitForTimeout(300);

await page.locator("aside").getByRole("link", { name: "Incidents" }).click();
await page.waitForTimeout(1200);
console.log("incidents:", (await page.locator("body").innerText()).slice(0, 900));
await page.screenshot({ path: ".tmp/incidents.png", fullPage: true });

const search = page.getByLabel("Search incidents");
await search.fill("ZeroDivision");
await page.waitForTimeout(900);
console.log("filtered rows:", await page.locator("tbody tr").count());
await search.fill("");
await page.waitForTimeout(900);

const rows = page.locator("tbody tr");
const rowCount = await rows.count();
console.log("incident rows:", rowCount);
if (rowCount > 0) {
  await rows.first().click();
  await page.waitForTimeout(1200);
  console.log("detail url:", page.url());
  console.log("detail:", (await page.locator("body").innerText()).slice(0, 1000));
  await page.screenshot({ path: ".tmp/incident-detail.png", fullPage: true });

  await page.getByRole("tab", { name: "Timeline" }).click();
  await page.waitForTimeout(400);
  console.log("timeline:", (await page.locator("body").innerText()).slice(0, 900));
  await page.screenshot({ path: ".tmp/incident-timeline.png", fullPage: true });

  await page.getByRole("tab", { name: "Patch" }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: ".tmp/incident-patch.png", fullPage: true });

  await page.getByRole("tab", { name: "Verification" }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: ".tmp/incident-verification.png", fullPage: true });
}

await page.locator("aside").getByRole("link", { name: "Approvals" }).click();
await page.waitForTimeout(1000);
console.log("approvals:", (await page.locator("body").innerText()).slice(0, 900));
await page.screenshot({ path: ".tmp/approvals.png", fullPage: true });

console.log("console errors:", errors);
await browser.close();

if (errors.length) {
  process.exitCode = 1;
}
