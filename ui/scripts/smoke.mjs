import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const baseUrl = process.env.UI_BASE_URL || "http://127.0.0.1:5173";
const smokeEmail = process.env.SMOKE_EMAIL;
const smokePassword = process.env.SMOKE_PASSWORD;
const suffix = Date.now();
const generatedEmail = `smoke-${suffix}@example.com`;
const generatedPassword = "correct-horse-battery-staple";
const email = smokeEmail || generatedEmail;
const password = smokePassword || generatedPassword;

mkdirSync(".tmp", { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1600, height: 1100 } });
const errors = [];

function isExpectedAuthProbe(text) {
  return text.includes("Failed to load resource") && text.includes("401");
}

page.on("console", (message) => {
  if (message.type() === "error" && !isExpectedAuthProbe(message.text())) {
    errors.push(message.text());
  }
});
page.on("pageerror", (error) => errors.push(error.message));

await page.goto(`${baseUrl}/dashboard`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(1200);
const defaultTheme = await page.evaluate(() => ({
  preset: document.documentElement.dataset.theme,
  dark: document.documentElement.classList.contains("dark"),
  storedPreset: window.localStorage.getItem("opsflow-theme-preset"),
  storedMode: window.localStorage.getItem("opsflow-theme"),
}));
console.log("default theme:", defaultTheme);
if (defaultTheme.preset !== "cobalt-command" || !defaultTheme.dark) {
  errors.push(
    `Expected Cobalt Command dark default, got ${JSON.stringify(defaultTheme)}`,
  );
}
console.log("unauthenticated url:", page.url());
console.log("login visible:", await page.getByRole("heading", { name: /Sign in to Mission Control/i }).isVisible());
await page.screenshot({ path: ".tmp/login.png", fullPage: true });

if (smokeEmail && smokePassword) {
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
} else {
  await page.getByRole("link", { name: "Create a workspace" }).click();
  await page.waitForTimeout(300);
  await page.locator("#signup-name").fill("Smoke Test");
  await page.locator("#signup-company").fill(`Smoke ${suffix}`);
  await page.locator("#signup-email").fill(email);
  await page.locator("#signup-password").fill(password);
  await page.locator("#signup-confirm").fill(password);
  await page.getByRole("button", { name: "Create workspace" }).click();
}
await page.waitForTimeout(2200);
console.log("authenticated url:", page.url());
console.log("dashboard:", (await page.locator("body").innerText()).slice(0, 800));
if (page.url().includes("/onboarding")) {
  await page.screenshot({ path: ".tmp/onboarding.png", fullPage: true });
} else {
  await page.screenshot({ path: ".tmp/dashboard.png", fullPage: true });
}

await page.locator("aside").getByRole("link", { name: "Incidents" }).click();
await page.waitForTimeout(1000);
console.log("incidents:", (await page.locator("body").innerText()).slice(0, 700));
await page.screenshot({ path: ".tmp/incidents.png", fullPage: true });

const rows = page.locator("tbody tr");
if ((await rows.count()) > 0) {
  await rows.first().click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: ".tmp/incident-preview.png", fullPage: false });
  await page.getByRole("link", { name: "Open incident workspace" }).click();
  await page.waitForTimeout(900);
  await page.screenshot({ path: ".tmp/incident-detail.png", fullPage: true });
  await page.getByRole("tab", { name: /Patch/ }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: ".tmp/incident-patch.png", fullPage: true });
}

await page.locator("aside").getByRole("link", { name: "Approvals" }).click();
await page.waitForTimeout(800);
await page.screenshot({ path: ".tmp/approvals.png", fullPage: true });

await page.locator("aside").getByRole("link", { name: "Projects" }).click();
await page.waitForTimeout(800);
await page.screenshot({ path: ".tmp/projects.png", fullPage: true });
await page.getByRole("button", { name: "Add project" }).first().click();
await page.waitForTimeout(300);
console.log("project dialog:", await page.getByRole("dialog").isVisible());
await page.screenshot({ path: ".tmp/add-project.png", fullPage: false });
await page.getByRole("button", { name: "Cancel" }).click().catch(() => {});
await page.keyboard.press("Escape");

await page.locator("aside").getByRole("link", { name: "Settings" }).click();
await page.waitForTimeout(800);
await page.screenshot({ path: ".tmp/settings.png", fullPage: true });
await page.getByRole("tab", { name: "System health" }).click();
await page.waitForTimeout(400);
await page.screenshot({ path: ".tmp/settings-health.png", fullPage: true });

await page.keyboard.press("Control+k");
await page.waitForTimeout(300);
console.log("command palette:", await page.getByRole("dialog").isVisible());
await page.screenshot({ path: ".tmp/command-palette.png", fullPage: false });
await page.keyboard.press("Escape");

if (smokeEmail && smokePassword) {
  await page.locator("aside").getByRole("button", { name: "Sign out" }).click();
  await page.waitForTimeout(600);
  console.log("logout url:", page.url());
}

console.log("console errors:", errors);
await browser.close();

if (errors.length) {
  process.exitCode = 1;
}
