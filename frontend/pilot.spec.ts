import { test, expect, type Locator } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { resolve } from "node:path";

test.use({
  hasTouch: true,
  viewport: { width: 320, height: 740 },
  reducedMotion: "reduce",
});

test("pilot keyboard, touch, live results and local-only browser traffic", async ({
  page,
}) => {
  test.setTimeout(90000);
  const root = resolve(import.meta.dirname, "..");
  const server = spawn(
    resolve(root, ".venv", "Scripts", "python.exe"),
    ["-m", "tests.browser_server", "--retained"],
    { cwd: root, stdio: ["pipe", "pipe", "inherit"] },
  );
  const exited = once(server, "exit");
  try {
    const [data] = await Promise.race([
      once(server.stdout, "data"),
      exited.then(() => {
        throw Error("Local launcher stopped");
      }),
    ]);
    const [port, token] = String(data).trim().split(" ");
    const origin = "http://127.0.0.1:" + port;
    let external = 0;
    await page.route("**/*", (route) => {
      const url = new URL(route.request().url());
      if (url.origin === origin) return route.continue();
      external++;
      return route.abort();
    });
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    async function tabTo(target: Locator) {
      await expect(target).toBeVisible({ timeout: 15000 });
      for (let i = 0; i < 100; i++) {
        if (await target.evaluate((el) => el === document.activeElement))
          return;
        await page.keyboard.press("Tab");
      }
      throw Error("Could not reach " + target + " by keyboard");
    }
    await page.goto(origin + "/#" + token);
    await tabTo(button("Preview login"));
    expect(page.url()).toBe(origin + "/");
    await page.keyboard.press("Enter");
    await tabTo(button("Close session"));
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAccessibleDescription(/Unsaved changes/);
    await expect(
      dialog.getByRole("button", { name: "Keep working" }),
    ).toBeFocused();
    for (const key of ["Tab", "Tab", "Shift+Tab", "Shift+Tab"]) {
      await page.keyboard.press(key);
      await expect
        .poll(() => dialog.evaluate((d) => d.contains(document.activeElement)))
        .toBe(true);
    }
    await page.keyboard.press("Escape");
    await expect(button("Close session")).toBeFocused();
    await button("Settings").tap();
    const health = page.getByRole("region", { name: "Session health" });
    await button("Check health").tap();
    await expect(health.getByRole("status")).toContainText("Checks passed");
    await health.getByText("Encrypted backup and recovery").tap();
    await health.getByText("Recent request summaries").tap();
    await tabTo(health.getByRole("list", { name: "Latest requests first" }));
    await page.keyboard.press("End");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await button("Workspace").tap();
    await tabTo(button("Review sample"));
    await page.keyboard.press("Enter");
    await tabTo(button("Validate invoice"));
    await page.keyboard.press("Enter");
    const results = page.locator(".results");
    await expect(results).toBeFocused();
    await expect(results).toHaveAttribute("aria-live", "polite");
    await expect(results.locator(".amount-check strong")).toHaveText([
      "1,121.00",
      "1,131.00",
      "+10.00",
    ]);
    expect(await results.ariaSnapshot()).toContain("1,131.00");
    await button("View source").tap();
    await expect(page.locator("#original")).toBeFocused();
    await button("Back to field").tap();
    await expect(page.locator("#total")).toBeFocused();
    await page.evaluate(() => {
      sessionStorage.validUntil = String(Date.now() + 60000);
    });
    await page.route(
      "**/api/v1/settings",
      (route) => route.fulfill({ status: 503 }),
      { times: 1 },
    );
    await button("Stay signed in").tap();
    await expect(page.getByText(/Could not extend the session/)).toBeVisible();
    await expect(page.locator("#total")).toBeVisible();
    await button("Stay signed in").tap();
    await expect(button("Stay signed in")).toHaveCount(0);
    await page.evaluate(() => {
      sessionStorage.validUntil = String(Date.now() - 1);
    });
    await expect(page.getByText(/Session expired/)).toBeVisible();
    await expect(page.locator("#original, #editor")).toHaveCount(0);
    expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
    await page.reload();
    await expect(
      page.getByText(/Open SumRivet from the local launcher/),
    ).toBeVisible();
    expect(external).toBe(0);
  } finally {
    if (server.exitCode === null) server.stdin.end("stop\n");
    await exited;
  }
});
