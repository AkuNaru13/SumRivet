import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { resolve } from "node:path";

test.use({ viewport: { width: 360, height: 800 } });

test("interrupted reads, unsaved policy, corrections and export history", async ({
  page,
}) => {
  test.setTimeout(90000);
  const root = resolve(import.meta.dirname, "..");
  const server = spawn(
    resolve(root, ".venv", "Scripts", "python.exe"),
    ["-m", "tests.browser_server"],
    { cwd: root, stdio: ["pipe", "pipe", "inherit"] },
  );
  const exited = once(server, "exit");
  try {
    const [data] = await Promise.race([
      once(server.stdout, "data"),
      exited.then(() => {
        throw Error("Synthetic launcher closed");
      }),
    ]);
    const [port, token] = String(data).trim().split(" ");
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const failOnce = (path: string) =>
      page.route(
        "**/api/v1/" + path,
        (route) =>
          route.fulfill({
            status: 503,
            json: { message: "Synthetic interruption" },
          }),
        { times: 1 },
      );
    await failOnce("settings");
    await failOnce("policies");
    await page.goto("http://127.0.0.1:" + port + "/#" + token);
    await button("Preview login").click();
    await button("Settings").click();
    await expect(page.getByLabel(/Rounding tolerance/)).toBeDisabled();
    await button("Retry settings").click({ timeout: 5000 });
    await expect(page.getByLabel(/Rounding tolerance/)).toHaveValue("0.00");
    await button("Retry policies").click();
    await button("Add rule").click();
    await page.getByLabel("Invoice total (INR)").fill("1200");
    page.once("dialog", (dialog) => dialog.dismiss());
    await button("Workspace").click();
    await expect(page.getByLabel("Invoice total (INR)")).toHaveValue("1200");
    page.once("dialog", (dialog) => dialog.accept());
    await button("Workspace").click();
    await failOnce("jobs/*");
    let uploads = 0;
    page.on("request", (req) => {
      if (req.url().endsWith("/sample")) uploads++;
    });
    await button("Review sample").click();
    await expect(page.locator("#total")).toBeVisible({ timeout: 18000 });
    expect(uploads).toBe(1);
    await button("Validate invoice").click();
    await expect(page.locator(".results")).toBeVisible();
    await page.locator("#total").fill("1121.00");
    let reads = 0,
      edits = 0;
    await page.route("**/api/v1/documents/*", (route) => {
      if (route.request().method() === "GET") reads++;
      if (route.request().method() === "PATCH") edits++;
      return route.continue();
    });
    await failOnce("documents/*/validate");
    await button("Save & validate").first().click();
    await expect(page.getByText(/Revision 2/)).toBeVisible();
    await expect(page.getByRole("alert")).toContainText(
      "Synthetic interruption",
    );
    await expect(button("Export report")).toHaveCount(0);
    await button("Validate invoice").click();
    await expect(button("Export report")).toBeVisible();
    expect([edits, reads]).toEqual([1, 0]);
    await failOnce("documents/*/exports");
    await page.getByText("Export history", { exact: true }).click();
    await expect(button("Retry history")).toBeVisible();
    await expect(page.getByText("No exports yet.")).toHaveCount(0);
    await button("Retry history").click();
    await expect(page.getByText("No exports yet.")).toBeVisible();
    await button("Export report").click();
    const download = page.waitForEvent("download");
    await button("Save unencrypted").click();
    expect((await download).suggestedFilename()).toMatch(/r2\.pdf$/);
    await expect(page.getByText(/^PDF ·/)).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(360);
  } finally {
    if (server.exitCode === null) server.stdin.end("stop\n");
    await exited;
  }
});
