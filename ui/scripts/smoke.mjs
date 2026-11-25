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

const dashboardText = await page.locator("body").innerText();
console.log("url:", page.url());
console.log("title:", await page.title());
console.log("dashboard:", dashboardText.slice(0, 800));
await page.screenshot({ path: ".tmp/dashboard.png", fullPage: true });

await page.locator("aside").getByRole("link", { name: "Settings" }).click();
await page.waitForTimeout(1200);
console.log("settings:", (await page.locator("body").innerText()).slice(0, 800));
await page.screenshot({ path: ".tmp/settings.png", fullPage: true });

await page.getByRole("tab", { name: "Kill switch" }).click();
await page.waitForTimeout(1200);
console.log("kill-switch:", (await page.locator("body").innerText()).slice(0, 800));
await page.screenshot({ path: ".tmp/kill-switch.png", fullPage: true });

await page.getByRole("tab", { name: "Project profiles" }).click();
await page.getByRole("button", { name: "Add project" }).first().click();
await page.waitForTimeout(400);
await page.screenshot({ path: ".tmp/add-project.png", fullPage: true });
console.log("dialog visible:", await page.getByRole("dialog").isVisible());

console.log("console errors:", errors);
await browser.close();

if (errors.length) {
  process.exitCode = 1;
}
