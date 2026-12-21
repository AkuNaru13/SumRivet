import { test, expect } from "@playwright/test";
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "..");
const python = resolve(root, ".venv", "Scripts", "python.exe");

test.use({ colorScheme: "light" });
test("local synthetic review", async ({ page }) => {
  test.setTimeout(90000);
  const server = spawn(python, ["-m", "tests.browser_server"], {
    cwd: root,
    stdio: ["pipe", "pipe", "inherit"],
  });
  let base = "";
  try {
    const data = await Promise.race([
      once(server.stdout, "data"),
      once(server, "exit").then(() => {
        throw Error("launcher failed");
      }),
    ]);
    const [port, secret] = String(data[0]).trim().split(" ");
    const token = secret;
    base = "http://127.0.0.1:" + port;
    await page.setViewportSize({ width: 1280, height: 900 });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    const dataCalls: string[] = [];
    page.on("request", (req) => {
      if (/\/(documents|settings)$/.test(req.url())) dataCalls.push(req.url());
    });
    await page.goto(base + "/#" + token);
    await expect(page).toHaveTitle("SumRivet · Local review");
    const icon = page.locator('link[rel="icon"][type="image/svg+xml"]');
    await expect(icon).toHaveAttribute(
      "href",
      /^\/assets\/sumrivet-[\w-]+\.svg$/,
    );
    const favicon = await page.request.get(
      base + (await icon.getAttribute("href")),
    );
    expect(favicon.status()).toBe(200);
    expect(favicon.headers()["content-type"]).toContain("image/svg+xml");
    expect(await favicon.body()).toEqual(
      await readFile(resolve(root, "docs/brand/sumrivet.svg")),
    );
    await icon.evaluate(async (link: HTMLLinkElement) => {
      const image = new Image(16, 16);
      image.src = link.href;
      await image.decode();
    });
    await expect(page.locator(".brand:visible")).toHaveText("SumRivet");
    await expect(page.locator(".rivet-mark:visible")).toHaveCount(1);
    const paintIds = await page
      .locator(".rivet-mark defs [id]")
      .evaluateAll((nodes) => nodes.map((n) => n.id));
    expect(paintIds.length).toBeGreaterThan(0);
    expect(new Set(paintIds).size).toBe(paintIds.length);
    await expect(page.getByLabel("Local account")).not.toBeEditable();
    const meridian = page.locator(".meridians path").first();
    await expect(meridian).toHaveCSS("animation-name", "turn");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await expect(meridian).toHaveCSS("animation-name", "none");
    await expect(page.locator(".satellites")).toHaveCSS(
      "animation-name",
      "none",
    );
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.screenshot({
      path: "../.tmp/login.png",
      animations: "disabled",
      fullPage: true,
    });
    await page.setViewportSize({ width: 320, height: 180 });
    const license = page.getByRole("button", { name: "License and copyright" });
    await license.scrollIntoViewIfNeeded();
    const previousScroll = await page.evaluate(() => scrollY);
    await license.click();
    await expect(page.locator("html")).toHaveCSS("overflow-y", "hidden");
    await page
      .getByRole("dialog")
      .evaluate((el) => (el.scrollTop = el.scrollHeight));
    expect(await page.evaluate(() => scrollY)).toBe(previousScroll);
    await expect(page.getByRole("dialog")).toHaveAccessibleName(
      "SumRivet Source-Available Community License 1.0",
    );
    await expect(page.getByRole("dialog")).toContainText(
      "folded S logo, wordmark and favicon",
    );
    await expect(page.getByRole("dialog")).toContainText(
      /Copyright © 2026 .+\. All rights reserved\./,
    );
    await expect(page.getByRole("dialog")).toContainText(
      "internal business use at any size",
    );
    await expect(
      page.locator(".demo-fields input:not([readonly])"),
    ).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(license).toBeFocused();
    expect(await page.evaluate(() => scrollY)).toBe(previousScroll);
    await page.setViewportSize({ width: 1280, height: 900 });
    const modeSwitch = page.getByRole("group", { name: "Account screens" });
    const beforeSignup = await modeSwitch.boundingBox();
    await click("Sign up");
    await expect
      .poll(async () => (await modeSwitch.boundingBox())?.y)
      .toBe(beforeSignup?.y);
    await expect(page.getByLabel("Confirm passphrase")).not.toBeEditable();
    await page.screenshot({
      path: "../.tmp/signup.png",
      animations: "disabled",
      fullPage: true,
    });
    for (const [width, height] of [
      [320, 800],
      [360, 740],
      [390, 844],
      [768, 800],
      [801, 600],
      [820, 800],
      [1024, 576],
      [1024, 600],
      [1366, 768],
      [1920, 840],
      [1920, 1080],
    ]) {
      await page.setViewportSize({ width, height });
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      // Very narrow screens stack all four fields and can scroll vertically.
      if (width >= 360)
        expect(
          await page.evaluate(() => document.documentElement.scrollHeight),
        ).toBe(height);
      if (width > 800) {
        await expect(page.locator(".orbit > svg")).toBeInViewport({ ratio: 1 });
        await expect(page.locator(".formats")).toBeInViewport({ ratio: 1 });
      }
      if (width === 390)
        await page.screenshot({
          path: "../.tmp/entry-mobile.png",
          fullPage: true,
        });
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    await click("Preview signup");
    await expect(
      page.getByRole("heading", { name: /Check invoices before/ }),
    ).toBeVisible();
    await page.reload();
    await click("Play tour");
    await expect(page.locator("figcaption")).toContainText("Starting in");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Play tour" })).toBeVisible();
    await click("Play tour");
    await click("Stop tour");
    await expect(page.locator("figcaption")).toContainText("Add a document");
    await click("Why is the sample ₹10 over?");
    await expect(page.locator("#example-answer")).toContainText("₹1,121");
    await click("Export the report");
    await expect(page.locator("#example-answer")).toBeHidden();
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
    await page.setViewportSize({ width: 320, height: 740 });
    await expect(page.locator(".phone")).toHaveCSS("animation-name", "none");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.screenshot({ path: "../.tmp/report-tour.png", fullPage: true });
    await click("Play tour");
    await expect(page.locator("figcaption")).toContainText("1 / 3", {
      timeout: 6000,
    });
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.emulateMedia({
      reducedMotion: "no-preference",
      colorScheme: "light",
    });
    await click("Check the figures");
    await expect(page.locator("figcaption")).toContainText("Play tour");
    await page.screenshot({
      path: "../.tmp/tour.png",
      animations: "disabled",
      fullPage: true,
    });
    expect(dataCalls).toEqual([]);
    await click("Open workspace");
    await expect(
      page.getByRole("heading", { name: "Document workspace" }),
    ).toBeVisible();
    await expect(page.getByText("No documents yet")).toBeVisible();
    expect(dataCalls).toHaveLength(2);
    await expect(page.locator(".legal > span")).toHaveText(
      "SumRivet · Community License 1.0",
    );
    await expect(
      page.locator('link[href^="http"], script[src^="http"]'),
    ).toHaveCount(0);
    await expect(page.getByLabel("Search documents")).toHaveCount(0);
    await page.screenshot({
      path: "../.tmp/workspace.png",
      fullPage: true,
      animations: "disabled",
    });
    await click("Dark theme");
    await page.reload();
    await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
    await click("Light theme");
    await expect(page.locator("html")).toHaveCSS("color-scheme", "light");
    await click("Overview");
    await expect(page.locator("main h1")).toBeFocused();
    for (const [width, height] of [
      [1024, 576],
      [1024, 640],
      [1366, 768],
    ]) {
      await page.setViewportSize({ width, height });
      await expect(page.locator(".guide > .row button")).toBeInViewport({
        ratio: 1,
      });
      await expect(
        page.getByRole("button", { name: "Close session" }),
      ).toBeInViewport({ ratio: 1 });
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.getByRole("button", { name: "Skip to content" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("main h1")).toBeFocused();
    await click("Check the figures");
    await expect(
      page.getByRole("img", { name: /printed total/ }),
    ).toBeVisible();
    await page.screenshot({
      path: "../.tmp/guide.png",
      animations: "disabled",
      fullPage: true,
    });
    const play = page.getByRole("button", { name: "Play tour" });
    const beforeReport = await play.boundingBox();
    await click("Export the report");
    await expect
      .poll(async () => (await play.boundingBox())?.y)
      .toBe(beforeReport?.y);
    await expect(page.getByText(/Downloads stay/)).toBeVisible();
    await click("Open workspace");
    await click("Login and signup preview");
    await click("Sign up");
    await click("Preview signup");
    await expect(
      page.getByRole("heading", { name: "Document workspace" }),
    ).toBeVisible();
    await click("Login and signup preview");
    await click("Dark theme");
    await page.screenshot({
      path: "../.tmp/entry-dark.png",
      animations: "disabled",
      fullPage: true,
    });
    await click("Preview login");
    await expect(
      page.getByRole("heading", { name: "Document workspace" }),
    ).toBeVisible();
    await click("System theme");
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
    await click("Workspace");
    await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
    await page.screenshot({
      path: "../.tmp/workspace-dark.png",
      fullPage: true,
    });
    await expect(page.locator("main .heading")).toHaveCSS(
      "animation-name",
      "none",
    );
    for (const width of [320, 390, 768, 960, 1024]) {
      await page.setViewportSize({ width, height: 844 });
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      await expect(page.locator(".queues")).toBeVisible({
        visible: width >= 960,
      });
      const controls = await page.locator(".drop .actions").boundingBox();
      if (width === 320) expect(controls?.height).toBeGreaterThanOrEqual(88);
      for (const target of ["Overview", "Dashboard", "Workspace"]) {
        await click(target);
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
          target,
        ).toBe(width);
        if (width === 390 && target === "Overview")
          await page.screenshot({
            path: "../.tmp/guide-mobile.png",
            fullPage: true,
          });
      }
      if (width === 390)
        await page.screenshot({
          path: "../.tmp/workspace-mobile.png",
          fullPage: true,
        });
    }
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await page.setViewportSize({ width: 1280, height: 850 });
    await page.getByRole("button", { name: "Close session" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("button", { name: "Close session" }),
    ).toBeFocused();
    await page.getByRole("button", { name: "Settings" }).click();
    const tolerance = page.getByLabel(/Rounding tolerance/);
    await expect(tolerance).toHaveValue("0.00");
    await tolerance.fill("0.25");
    await expect(
      page.getByText(/Current tolerance ₹0.00 · Unsaved changes/),
    ).toBeVisible();
    await page.getByText("Discard changes").click();
    await expect(tolerance).toHaveValue("0.00");
    await expect(page.getByText("Apply tolerance")).toBeDisabled();
    await page.screenshot({
      path: "../.tmp/settings.png",
      animations: "disabled",
    });
    await page.getByRole("button", { name: "Workspace" }).click();
    await page.emulateMedia({ reducedMotion: "no-preference" });
    const readsBeforeUpload = dataCalls.length;
    await page.locator("#file").setInputFiles({
      name: "packing.pdf",
      mimeType: "application/pdf",
      buffer: execFileSync(
        python,
        [
          "-c",
          "import sys; from tests.unseen_100 import generate; sys.stdout.buffer.write(generate(9)[0])",
        ],
        { cwd: root },
      ),
    });
    await expect(page.locator("#fee")).toHaveValue("17.00", { timeout: 15000 });
    await expect(page.locator(".sheet img").first()).toHaveAttribute(
      "loading",
      "lazy",
    );
    // One upload and one history refresh, with no separate picker fetch.
    expect(dataCalls.length - readsBeforeUpload).toBe(2);
    await page.setViewportSize({ width: 1024, height: 640 });
    await expect(page.locator("#original .sheet img")).toBeInViewport({
      ratio: 1,
    });
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.getByText("Validate invoice").click();
    await page.getByText(/Packing fee · failed/).click();
    await expect(page.locator("#fee")).toBeFocused();
    await page.getByText("All documents").click();
    await page.getByRole("button", { name: "Failed validation 1" }).click();
    await expect(page.getByLabel("Status")).toHaveValue("Failed validation");
    await page.screenshot({
      path: "../.tmp/queue.png",
      animations: "disabled",
    });
    await page.getByRole("button", { name: "Documents", exact: true }).click();
    await page.getByLabel("Search documents").fill("missing reference");
    await page.getByText("Clear filters").click();
    await expect(page.locator(".record .plain")).toHaveCount(1);
    let rejectDelete!: () => void;
    const pauseDelete = new Promise<void>((resolve) => {
      rejectDelete = resolve;
    });
    await page.route(
      "**/api/v1/documents/*",
      async (route) => {
        await pauseDelete;
        await route.fulfill({
          status: 409,
          json: { message: "Synthetic delete conflict" },
        });
      },
      { times: 1 },
    );
    page.once("dialog", (dialog) => dialog.accept());
    await page.getByRole("button", { name: /Delete document/ }).click();
    try {
      await expect(page.getByText("Deleting document…")).toBeVisible();
      await expect(page.locator(".record .plain")).toHaveCount(0);
    } finally {
      rejectDelete();
    }
    await expect(page.getByText("Synthetic delete conflict")).toBeVisible();
    await expect(page.locator(".record .plain")).toHaveCount(1);
    await page.getByRole("button", { name: "Workspace" }).click();
    await page.locator("#file").setInputFiles({
      name: "continuation.pdf",
      mimeType: "application/pdf",
      buffer: execFileSync(
        python,
        [
          "-c",
          "import sys; from tests.test_page_coverage import render, CONTINUATION; sys.stdout.buffer.write(render(CONTINUATION))",
        ],
        { cwd: root },
      ),
    });
    await page.getByText("Validate invoice").click();
    await expect(
      page.getByText("Failed validation", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText(/Taxable amount · failed/)).toBeVisible();
    await page.getByText(/Page coverage · review/).click();
    await expect(page.getByText("Page 2 of 2")).toBeVisible();
    await expect(page.locator(".page-warning")).toContainText(
      "Possible item row",
    );
    await page.getByText("All documents").click();
    await page
      .locator("#file")
      .setInputFiles("../examples/offsetting-errors.pdf");
    await page.getByText("Validate invoice").click();
    await expect(page.getByText(/CGST rate · failed/)).toBeVisible();
    await expect(page.getByText(/SGST rate · failed/)).toBeVisible();
    await page.locator(".passed-list summary").click();
    await expect(page.getByText(/Grand total · passed/)).toBeVisible();
    await page.getByText("All documents").click();
    await page.getByText("Review sample").click();
    await expect(
      page.getByRole("heading", { name: "Invoice review" }),
    ).toBeVisible({ timeout: 15000 });
    await page.getByText("Validate invoice").click();
    await expect(page.locator(".amount-check strong")).toHaveText([
      "1,121.00",
      "1,131.00",
      "+10.00",
    ]);
    await page.screenshot({
      path: "../.tmp/results.png",
      animations: "disabled",
    });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.screenshot({
      path: "../.tmp/results-dark.png",
      animations: "disabled",
    });
    await page.setViewportSize({ width: 360, height: 800 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(360);
    await page.locator(".results").screenshot({
      path: "../.tmp/amount-mobile.png",
      animations: "disabled",
    });
    await page.getByRole("button", { name: "View source" }).click();
    await expect(page.locator("#original")).toBeFocused();
    await page.getByRole("button", { name: "Back to field" }).click();
    await expect(page.locator("#total")).toBeFocused();
    // Effective CSS viewports at 200% and 400% on a 1280 × 720 display.
    for (const [width, height] of [
      [640, 360],
      [320, 180],
    ]) {
      await page.setViewportSize({ width, height });
      await page.locator("#original").focus();
      await page.locator("#total").focus();
      await expect(page.locator("#total")).toBeInViewport({ ratio: 1 });
      const label = page.locator("label:has(#total) > span").first();
      await expect(label).toBeInViewport({ ratio: 1 });
      expect(
        await label.evaluate((el) => {
          const box = el.getBoundingClientRect();
          return el.contains(
            document.elementFromPoint(box.left + 5, box.top + box.height / 2),
          );
        }),
      ).toBe(true);
    }
    await page.setViewportSize({ width: 1280, height: 850 });
    await page.getByText("Optional GST checks").click();
    await page.getByLabel("GSTIN checksum").selectOption("on");
    await expect(page.getByText("Export report")).toHaveCount(0);
    await page.getByText("Validate invoice").click();
    await expect(
      page.getByText(/Supplier GSTIN checksum · review/),
    ).toBeVisible();
    await page.getByLabel("Supplier turnover").selectOption("over5Cr");
    await expect(page.getByText("Export report")).toHaveCount(0);
    await page.getByText("Validate invoice").click();
    await expect(page.getByText(/Item 1 HSN · review/)).toBeVisible();
    await page.screenshot({ path: "../.tmp/review.png" });
    await page.getByRole("button", { name: "Parties", exact: true }).click();
    await expect(page.locator("#supplier")).toBeFocused();
    await expect(page.locator(".field-jump [aria-current]")).toHaveText(
      "Parties",
    );
    await page.getByRole("button", { name: "Add item" }).click();
    await expect(page.locator('[id="line.1.description"]')).toBeFocused();
    await page.getByRole("button", { name: "Undo last new item" }).click();
    await expect(page.locator('[id="line.1.description"]')).toHaveCount(0);
    await page.getByLabel("Grand total").fill("1121.00");
    await expect(page.getByText("Download evidence ZIP")).toHaveCount(0);
    await expect(page.getByText("Export report")).toHaveCount(0);
    await page.getByText("Save & validate").first().click();
    await expect(page.getByText("Needs review", { exact: true })).toBeVisible();
    await click("Download original");
    await expect(page.getByRole("dialog")).toContainText(
      "Encryption requires a retained workspace",
    );
    await expect(
      page.getByRole("button", { name: "Save encrypted", exact: true }),
    ).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const packPending = page.waitForEvent("download");
    await click("Download evidence ZIP");
    await click("Save unencrypted");
    const pack = await packPending;
    expect(pack.suggestedFilename()).toMatch(/^SumRivet_AuditPack_.*_r2\.zip$/);
    expect((await readFile(await pack.path())).subarray(0, 2).toString()).toBe(
      "PK",
    );
    await page.getByLabel("Report format").selectOption("json");
    const pending = page.waitForEvent("download");
    await page.getByText("Export report").click();
    await click("Save unencrypted");
    const file = await pending;
    expect(
      JSON.parse(await readFile(await file.path(), "utf8")).gstinChecksum,
    ).toBe("IN-GSTIN-CHECKSUM-1");
    expect(
      JSON.parse(await readFile(await file.path(), "utf8")).fields.total.raw,
    ).toBe("1131.00");
    expect(
      JSON.parse(await readFile(await file.path(), "utf8")).hsn.minimumDigits,
    ).toBe(6);
    await page.setViewportSize({ width: 390, height: 844 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await page.getByText("All documents").click();
    await page.screenshot({
      path: "../.tmp/mobile.png",
      animations: "disabled",
      fullPage: true,
    });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await page.setViewportSize({ width: 320, height: 690 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await click("Documents");
    await click("Filter & sort");
    const rows = page.locator(".record .plain");
    const sort = page.getByLabel("Sort by");
    const from = page.getByLabel("Added from");
    const through = page.getByLabel("Added through");
    await expect(rows).toHaveCount(4);
    const newest = await rows.allTextContents();
    await sort.selectOption("oldest");
    await expect(rows).toHaveText([...newest].reverse());
    await sort.selectOption("supplier");
    await expect(rows.first()).toContainText("Harbor Tools");
    await from.fill("2099-01-01");
    await expect(rows).toHaveCount(0);
    await through.fill("2000-01-01");
    await expect(page.getByRole("alert")).toContainText("end date");
    await click("Reset all");
    await page.getByLabel("Document type").selectOption("grn");
    await expect(rows).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Start review" }),
    ).toBeDisabled();
    await page.getByLabel("Document type").selectOption("invoice");
    await sort.selectOption("priority");
    await expect(rows.first()).toContainText("INV-004");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.screenshot({
      path: "../.tmp/queue-filters-mobile.png",
      fullPage: true,
      animations: "disabled",
    });
    await page.setViewportSize({ width: 1280, height: 850 });
    await page.screenshot({
      path: "../.tmp/queue-filters.png",
      fullPage: true,
      animations: "disabled",
    });
    await click("Filter & sort");
    await expect(page.locator(".queue-actions")).toContainText(
      "Invoices · Review priority",
    );
    let resumeOpen!: () => void;
    const openGate = new Promise<void>((resolve) => {
      resumeOpen = resolve;
    });
    await page.route(
      "**/api/v1/documents/*",
      async (route) => {
        await openGate;
        await route.continue();
      },
      { times: 1 },
    );
    await click("Start review");
    try {
      await expect(page.getByText("Opening document…")).toBeVisible();
      await expect(page.locator("main")).toHaveAttribute("inert", "");
      await expect(
        page.getByRole("button", { name: "Workspace", exact: true }),
      ).toBeDisabled();
    } finally {
      resumeOpen();
    }
    const queue = page.getByRole("group", { name: "Review queue" });
    await expect(queue).toContainText("1 of 4");
    await expect(
      page.getByRole("button", { name: "Previous document" }),
    ).toBeDisabled();
    await page.getByText("Optional GST checks").click();
    const checksum = page.getByLabel("GSTIN checksum");
    await checksum.selectOption("off");
    page.once("dialog", (dialog) => dialog.dismiss());
    await click("Next document");
    await expect(checksum).toHaveValue("off");
    await checksum.selectOption("on");
    const source = page.locator("#original .sheet img");
    await source.evaluate((image: HTMLImageElement) => image.decode());
    const imageBefore = await source.elementHandle();
    await page.locator("#supplier").focus();
    await page.getByLabel("Grand total").fill("123.45");
    expect(await imageBefore.evaluate((image) => image.isConnected)).toBe(true);
    page.once("dialog", (dialog) => dialog.dismiss());
    await click("Next document");
    await expect(page.getByLabel("Grand total")).toHaveValue("123.45");
    await expect(queue).toContainText("1 of 4");
    await page.route(
      "**/api/v1/documents/*/pages/1",
      (route) => route.fulfill({ status: 503, body: "synthetic outage" }),
      { times: 1 },
    );
    page.once("dialog", (dialog) => dialog.accept());
    await click("Next document");
    await expect(queue).toContainText("2 of 4");
    await expect(page.getByText(/Couldn’t load source page/)).toBeVisible();
    await click("Retry preview");
    await source.evaluate((image: HTMLImageElement) => image.decode());
    await expect(page.locator(".preview-loading")).toHaveCount(0);
    await page.screenshot({
      path: "../.tmp/review-navigation.png",
      animations: "disabled",
    });
    await page.setViewportSize({ width: 320, height: 690 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await click("Previous document");
    await expect(queue).toContainText("1 of 4");
    await expect(page.getByLabel("Grand total")).toHaveValue("1121.00");
    await click("All documents");
    await expect(sort).toHaveValue("priority");
    await expect(page.getByLabel("Document type")).toHaveValue("invoice");
    await click("Vendors");
    await page
      .locator(".vendor-row")
      .filter({ hasText: "Sample Books" })
      .first()
      .click();
    await expect(page.getByText("Source invoices")).toBeVisible();
    await expect(page.locator(".vendors .page-warning")).toContainText(
      "Their scores are separate",
    );
    await expect(page.locator(".vendors .vendor-row")).toHaveCount(1);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.screenshot({
      path: "../.tmp/vendor-mobile.png",
      fullPage: true,
      animations: "disabled",
    });
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: "../.tmp/vendor.png",
      fullPage: true,
      animations: "disabled",
    });
    await page
      .locator(".vendor-row")
      .filter({ hasText: "INV-004" })
      .first()
      .click();
    await expect(
      page.getByRole("heading", { name: "Invoice review" }),
    ).toBeVisible();
    await page.getByText("All documents").click();
    await click("All records");
    await click("Workspace");
    await page.setViewportSize({ width: 320, height: 690 });
    await page.getByLabel("Status").selectOption("Failed validation");
    await expect(page.getByText("Clear filters")).toBeVisible();
    await page.getByText("Clear filters").click();
    await page.setViewportSize({ width: 960, height: 780 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(960);
    await page.setViewportSize({ width: 1440, height: 920 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: "../.tmp/populated.png",
      fullPage: true,
      animations: "disabled",
    });
    await click("Dashboard");
    await expect(page.locator(".breakdown strong")).toHaveText([
      "3",
      "1",
      "0",
      "0",
    ]);
    await expect(page.locator(".share span")).toHaveCount(4);
    await page.setViewportSize({ width: 320, height: 700 });
    await expect(page.locator(".record .date").last()).toBeVisible();
    expect(
      await page.locator(".bar").evaluate((el) => {
        const brand = el.querySelector(".brand")!.getBoundingClientRect();
        return (
          el.querySelector(".close")!.getBoundingClientRect().top < brand.bottom
        );
      }),
    ).toBe(true);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.screenshot({
      path: "../.tmp/dashboard-small.png",
      fullPage: true,
      animations: "disabled",
    });
    await page.setViewportSize({ width: 1280, height: 850 });
    const searchDocuments = page.getByLabel("Search documents");
    await searchDocuments.fill(" inv-004 ");
    await expect(page.locator(".record .plain")).toHaveCount(1);
    await expect(page.locator(".breakdown strong")).toHaveText([
      "3",
      "1",
      "0",
      "0",
    ]);
    await searchDocuments.clear();
    await expect(page.locator(".record .plain")).toHaveCount(4);
    await page.screenshot({
      path: "../.tmp/dashboard.png",
      fullPage: true,
      animations: "disabled",
    });
    await click("Light theme");
    await page.screenshot({
      path: "../.tmp/dashboard-light.png",
      animations: "disabled",
    });
    await click("Dark theme");
    await click("Review invoices");
    await expect(page.getByLabel("Status")).toHaveValue("Needs review");
    await click("Workspace");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByLabel("Document type").selectOption("po");
    const dataTransfer = await page.evaluateHandle(
      (data) => {
        const transfer = new DataTransfer();
        transfer.items.add(
          new File(
            [Uint8Array.from(atob(data), (c) => c.charCodeAt(0))],
            "order.pdf",
            { type: "application/pdf" },
          ),
        );
        return transfer;
      },
      (await readFile("../examples/purchase-order.pdf")).toString("base64"),
    );
    await page.locator(".drop").dispatchEvent("drop", { dataTransfer });
    await expect(
      page.getByRole("heading", { name: "Purchase order review" }),
    ).toBeVisible({ timeout: 15000 });
    await page.getByText("All documents").click();
    await page.setViewportSize({ width: 1280, height: 850 });
    await expect(
      page.getByRole("button", { name: "Awaiting review 4" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Saved 1" }).click();
    await expect(page.locator(".record .plain")).toHaveCount(1);
    await expect(page.locator(".record .plain")).toContainText("PO ·");
    await expect(page.locator(".badge")).toHaveText("Saved");
    await page.getByRole("button", { name: "Workspace" }).click();
    await click("Dashboard");
    await page.setViewportSize({ width: 1024, height: 640 });
    await expect(page.locator(".toolbar")).toBeInViewport({ ratio: 1 });
    expect(
      await page
        .locator(".breakdown button")
        .evaluateAll(
          (items) =>
            new Set(items.map((el) => el.getBoundingClientRect().top)).size,
        ),
    ).toBe(1);
    await page.setViewportSize({ width: 1280, height: 900 });
    await expect(page.locator(".balance p")).toHaveText(
      "4 invoices · 1 purchase order",
    );
    await expect(page.locator(".breakdown strong")).toHaveText([
      "4",
      "0",
      "0",
      "0",
    ]);
    await click("Light theme");
    await page.screenshot({
      path: "../.tmp/dashboard-light.png",
      animations: "disabled",
    });
    await click("Dark theme");
    await click("Review invoices");
    await expect(page.getByLabel("Status")).toHaveValue("Awaiting review");
    await click("Workspace");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByLabel("Document type").selectOption("invoice");
    await page.locator("#file").setInputFiles({
      name: "wrong.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("bad"),
    });
    await expect(page.getByRole("alert")).toContainText("match");
    await page.getByText("Review sample").click();
    await page.getByText("Validate invoice").click();
    await expect(page.getByText(/Exact file match/)).toBeVisible();
    await page
      .getByRole("combobox", { name: "Order", exact: true })
      .selectOption({ index: 1 }, { timeout: 5000 });
    await page.getByRole("button", { name: "Compare order" }).click();
    await expect(page.locator(".difference").first()).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await page.getByRole("button", { name: "Add item" }).click();
    await page.locator('[id="line.1.description"]').fill("Hand-entered ledger");
    await page.getByText("Save & validate").first().click();
    await expect(page.getByText(/Revision 2/)).toBeVisible();
    await expect(page.locator('[id="line.1.description"]')).toHaveValue(
      "Hand-entered ledger",
    );
    await expect(page.getByText("Edited values · review")).toBeVisible();
    await page.getByText("All documents").click();
    await page.setViewportSize({ width: 1280, height: 850 });
    await page.locator("#file").setInputFiles({
      name: "balanced.pdf",
      mimeType: "application/pdf",
      buffer: execFileSync(
        python,
        [
          "-c",
          "import sys; from tests.unseen_100 import generate; sys.stdout.buffer.write(generate(0)[0])",
        ],
        { cwd: root },
      ),
    });
    await page.getByText("Validate invoice").click();
    await expect(page.getByText("Validated", { exact: true })).toBeVisible();
    await page.getByText("All documents").click();
    await expect(page.locator(".badge.validated")).toHaveCount(1);
    await page.getByRole("button", { name: "Settings" }).click();
    await tolerance.fill("0.25");
    await page.route(
      "**/api/v1/documents",
      (route) =>
        route.fulfill({ status: 503, json: { message: "Synthetic outage" } }),
      { times: 1 },
    );
    await page.getByText("Apply tolerance").click();
    await expect(page.getByText(/Tolerance saved/)).toBeVisible();
    const retry = page.getByRole("button", { name: "Retry document list" });
    await expect(retry).toBeEnabled();
    await page.getByRole("button", { name: "Documents", exact: true }).click();
    await expect(page.locator(".badge")).toHaveCount(0);
    const validated = page
      .locator(".queues button")
      .filter({ hasText: "Validated" });
    await expect(validated).toBeDisabled();
    await expect(validated.locator("span")).toHaveText("–");
    await retry.click();
    await expect(validated.locator("span")).toHaveText("0");
    await expect(page.locator(".badge.awaiting")).toHaveCount(6);
    await expect(page.locator(".badge.saved")).toHaveCount(1);
    await expect(retry).toHaveCount(0);

    await click("Settings");
    const diagnostics = page.getByRole("region", { name: "Session health" });
    await diagnostics.getByRole("button", { name: "Check health" }).click();
    await expect(diagnostics.getByRole("status")).toContainText(
      "Checks passed",
    );
    await diagnostics.getByText("Recent request summaries").click();
    await expect(diagnostics.getByRole("list")).toContainText("/api/v1/");
    await expect(diagnostics).not.toContainText(token);
    await diagnostics.getByText("Recent request summaries").click();
    await click("Add rule");
    const policyPanel = page.getByRole("region", {
      name: "Workspace policies",
    });
    await click("Preview impact");
    await expect(policyPanel.getByRole("alert")).toContainText("threshold");
    await policyPanel.getByLabel("Invoice total (INR)").fill("1");
    await policyPanel
      .getByLabel("Review message")
      .fill("Confirm delegation limit");
    await click("Preview impact");
    await expect(policyPanel.getByText(/invoices flagged/)).toBeVisible();
    await policyPanel.screenshot({ path: "../.tmp/policies.png" });
    await page.setViewportSize({ width: 320, height: 800 });
    expect(
      await policyPanel.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(1);
    await page.setViewportSize({ width: 1280, height: 850 });
    await click("Save policies");
    await expect(policyPanel.getByText(/Saved version 1/)).toBeVisible();
    await click("Workspace");
    await page.getByText("Review sample").click();
    await page.getByText("Validate invoice").click();
    await page.getByText(/Confirm delegation limit/).click();
    await expect(page.locator("#total")).toBeFocused();
    await page.getByText("All documents").click();
    await click("Settings");
    await click("Pause");
    await click("Save policies");
    await expect(policyPanel.getByText(/Saved version 2/)).toBeVisible();
    await policyPanel.getByText("Version history").click();
    await click("Load version 1");
    await click("Save policies");
    await expect(policyPanel.getByText(/Saved version 3/)).toBeVisible();
  } finally {
    if (base) server.stdin.end("stop\n");
    else server.kill();
  }
});

test("three-way document evidence", async ({ page }) => {
  test.setTimeout(90000);
  const server = spawn(python, ["-m", "tests.browser_server"], {
    cwd: root,
    stdio: ["pipe", "pipe", "inherit"],
  });
  let base = "";
  try {
    const data = await Promise.race([
      once(server.stdout, "data"),
      once(server, "exit").then(() => {
        throw Error("launcher failed");
      }),
    ]);
    const [port, secret] = String(data[0]).trim().split(" ");
    const token = secret;
    base = "http://127.0.0.1:" + port;
    await page.setViewportSize({ width: 1280, height: 900 });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();

    await page.goto(base + "/#" + token);
    await click("Preview login");
    for (const kind of ["po", "grn", "invoice"]) {
      await page.getByLabel("Document type").selectOption(kind);
      await page.locator("#file").setInputFiles({
        name: kind + ".pdf",
        mimeType: "application/pdf",
        buffer: await readFile("../examples/three-way/" + kind + ".pdf"),
      });
      await expect(
        page.getByRole("heading", {
          name:
            kind === "grn"
              ? "Goods receipt review"
              : kind === "po"
                ? "Purchase order review"
                : "Invoice review",
          exact: true,
        }),
      ).toBeVisible({ timeout: 20000 });
      if (kind === "grn") {
        await expect(page.getByLabel("GRN number")).toHaveValue("G-1");
        await expect(page.locator('[id="line.0.returned"]')).toHaveValue("1");
      }
      if (kind !== "invoice") {
        await page.getByText("All documents").click();
        await click("Workspace");
      }
    }
    const panel = page.getByRole("region", { name: "Document matching" });
    await panel
      .getByRole("combobox", { name: "Order", exact: true })
      .selectOption({ index: 1 }, { timeout: 7000 });
    await panel.getByRole("checkbox").check();
    await click("Match three ways");
    await expect(panel.getByText(/Billed above receipts by 3/)).toBeVisible();
    await panel.screenshot({
      path: "../.tmp/three-way.png",
      animations: "disabled",
    });
    for (const side of ["Invoice", "PO", "GRN 1"]) {
      await panel.getByRole("button", { name: side + " · quantity" }).click();
      const dialog = page.getByRole("dialog");
      await expect(dialog.locator(".highlight")).toBeVisible();
      await expect(
        dialog.getByRole("img", { name: side + " source page" }),
      ).toBeVisible();
      await click("Close evidence");
    }
    await page.setViewportSize({ width: 390, height: 850 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await panel.getByLabel("Quantity tolerance (%)").fill("101");
    await expect(panel.locator(".difference")).toHaveCount(0);
    await click("Match three ways");
    await expect(panel.getByRole("alert")).toBeVisible();
    await panel.getByLabel("Quantity tolerance (%)").fill("50");
    await click("Match three ways");
    await expect(panel.getByText(/Partial delivery/)).toBeVisible();
    await expect(panel.getByText(/Billed above receipts/)).toHaveCount(0);
  } finally {
    if (base) server.stdin.end("stop\n");
    else server.kill();
  }
});

test("local GST reconciliation", async ({ page }) => {
  test.setTimeout(90000);
  const server = spawn(python, ["-m", "tests.browser_server"], {
    cwd: root,
    stdio: ["pipe", "pipe", "inherit"],
  });
  let base = "";
  try {
    const data = await Promise.race([
      once(server.stdout, "data"),
      once(server, "exit").then(() => {
        throw Error("launcher failed");
      }),
    ]);
    const [port, secret] = String(data[0]).trim().split(" ");
    const token = secret;
    base = "http://127.0.0.1:" + port;
    await page.setViewportSize({ width: 1280, height: 900 });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();

    await page.goto(base + "/#" + token);
    await click("Preview login");

    await click("GST");
    await page.setViewportSize({ width: 1280, height: 768 });
    await expect(
      page.getByRole("button", { name: "Close session" }),
    ).toBeInViewport();
    await page.screenshot({
      path: "../.tmp/gst-import.png",
      animations: "disabled",
    });
    const help = page.locator(".gst-help summary");
    await help.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText(/Run up to ten pairs/)).toBeVisible();
    await page.keyboard.press("Enter");
    await page.setViewportSize({ width: 1280, height: 900 });
    const statement = page.locator('input[name="statement"]');
    const register = page.locator('input[name="register"]');
    const report = page.getByRole("region", { name: "Reconciliation results" });
    await statement.setInputFiles("../examples/gst/gstr2b.json");
    await register.setInputFiles("../examples/gst/register.csv");
    await page.getByLabel("Value tolerance (INR)").fill("0.50");
    await click("Reconcile");
    await expect(report).toBeFocused();
    await expect(report.locator("h2").first()).toBeInViewport({ ratio: 1 });
    await expect(report.getByText("GSTR-2B · 11/2026")).toBeVisible();
    await expect(report.locator("details")).toHaveCount(8);
    await click("Save to history");
    await expect(page.getByText("Saved for this session.")).toBeVisible();
    await page.setViewportSize({ width: 256, height: 144 });
    const trend = page.getByRole("region", {
      name: "Monthly discrepancy counts",
    });
    await expect(trend).toBeVisible();
    expect(
      await trend.evaluate((el) => {
        el.scrollLeft = el.scrollWidth;
        return (
          el.scrollLeft > 0 &&
          document.documentElement.scrollWidth === window.innerWidth
        );
      }),
    ).toBe(true);
    await page.setViewportSize({ width: 1280, height: 900 });
    await expect(page.getByText(/Temporary history ends/)).toBeVisible();
    await expect(page.getByLabel("Import archive (.srgst)")).toHaveCount(0);
    await click("Compare files");
    await expect(report.locator("details")).toHaveCount(8);
    const outcomes = report.getByRole("group", {
      name: "Filter by match outcome",
    });
    // A 1280px Chrome window at 500% provides 256 CSS pixels.
    await page.setViewportSize({ width: 256, height: 144 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(256);
    for (const row of [outcomes, page.locator(".gst-submit")]) {
      const bounds = await row
        .locator("button")
        .evaluateAll((items) =>
          items.map((item) => item.getBoundingClientRect()),
        );
      expect(bounds[1].top).toBeGreaterThanOrEqual(bounds[0].bottom);
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    for (const [label, count] of [
      ["To review", 6],
      ["Exact", 1],
      ["Within tolerance", 1],
    ] as const) {
      const choice = outcomes.getByRole("button", { name: new RegExp(label) });
      await choice.click();
      await expect(choice).toHaveAttribute("aria-pressed", "true");
      await expect(report.getByLabel("Show results")).toHaveValue(label);
      await expect(report.locator("details")).toHaveCount(count);
      await choice.click();
      await expect(report.locator("details")).toHaveCount(8);
    }
    await report.getByLabel("Show results").selectOption("Mismatch");
    await expect(
      report.getByRole("status").filter({ hasText: "1 result." }),
    ).toBeVisible();
    await report.locator("summary").click();
    await expect(
      report.locator("tbody tr").first().locator("td").last(),
    ).toHaveText("20.00");
    await page.screenshot({
      path: "../.tmp/reconciliation.png",
      animations: "disabled",
      fullPage: true,
    });
    await page.setViewportSize({ width: 320, height: 840 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await click("Dark theme");
    await page.screenshot({
      path: "../.tmp/gst-small.png",
      animations: "disabled",
      fullPage: true,
    });
    await click("Light theme");
    await page.getByLabel("Statement type").selectOption("GSTR-2A");
    await expect(report).toHaveCount(0);
    await click("Reconcile");
    await expect(page.getByRole("alert")).toContainText("form");
    await statement.setInputFiles("../examples/gst/gstr2a.json");
    const csv = await readFile("../examples/gst/register.csv", "utf8");
    await register.setInputFiles({
      name: "register.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csv.replace("SR-104", "=1+2")),
    });
    await click("Reconcile");
    await expect(report.getByText("GSTR-2A · 11/2026")).toBeVisible();
    await report.getByLabel("Find invoice or supplier").fill("101");
    await expect(report.locator("details")).toHaveCount(1);
    const ready = page.waitForEvent("download");
    await click("Export full CSV");
    await click("Save unencrypted");
    const file = await ready;
    expect(file.suggestedFilename()).toBe("SumRivet-GSTR-2A-112026.csv");
    const content = await readFile(await file.path(), "utf8");
    expect(content).toContain("'=1+2");
    expect(content).toContain("SR-105A");
    expect(content.split("\r\n")).toHaveLength(9);
    await click("Clear files");
    await expect(report).toHaveCount(0);
    await expect(statement).toHaveValue("");
    await page.getByLabel("Statement type").selectOption("GSTR-2B");
    const template = page.waitForEvent("download");
    await page.getByRole("link", { name: "Register XLSX" }).click();
    expect((await template).suggestedFilename()).toBe("SumRivet-register.xlsx");
    await statement.setInputFiles("../examples/gst/gstr2b.xlsx");
    await register.setInputFiles("../examples/gst/register.xlsx");
    await click("Reconcile");
    await expect(report.locator("details")).toHaveCount(8);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.screenshot({
      path: "../.tmp/excel.png",
      animations: "disabled",
      fullPage: true,
    });
    await click("Clear files");
    await page.getByLabel("GST portal workbook").check();
    await page.getByLabel("Recipient GSTIN").fill("27ABCDE1234F1Z0");
    await page.getByLabel("Statement period (MMYYYY)").fill("112026");
    await statement.setInputFiles("../examples/gst/portal-2b.xlsx");
    await register.setInputFiles("../examples/gst/register.csv");
    await click("Add pair");
    await page
      .locator('[name="statement1"]')
      .setInputFiles("../examples/gst/gstr2a.json");
    await page
      .locator('[name="register1"]')
      .setInputFiles("../examples/gst/register.csv");
    await click("Add pair");
    await page
      .locator('[name="statement2"]')
      .setInputFiles("../examples/gst/gstr2b.json");
    await page
      .locator('[name="register2"]')
      .setInputFiles("../examples/gst/register.csv");
    await click("Reconcile");
    const batch = page.getByRole("region", { name: "Batch results" });
    await expect(batch.getByRole("alert")).toContainText("form");
    await expect(batch.getByText("Batch results · 3 of 3")).toBeVisible();
    await expect(batch).toBeFocused();
    await expect(report).toContainText("CDNR");
    await click("Dark theme");
    await report.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: "../.tmp/gst-report.png",
      animations: "disabled",
    });
    await click("Light theme");
    const xlsx = page.waitForEvent("download", { timeout: 20000 });
    await click("Export Excel");
    await click("Save unencrypted");
    const exported = await xlsx;
    expect(exported.suggestedFilename()).toBe(
      "SumRivet-GSTR-2B-112026-27ABCDE1234F1Z0.xlsx",
    );
    expect(
      (await readFile(await exported.path())).subarray(0, 2).toString(),
    ).toBe("PK");
    await click("View results");
    await expect(report).not.toContainText("CDNR");
    await page.setViewportSize({ width: 320, height: 900 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await click("Clear files");
    await expect(batch).toHaveCount(0);
    await expect(page.getByLabel("GST portal workbook")).not.toBeChecked();
    await page.setViewportSize({ width: 1280, height: 900 });
    for (let i = 1; i < 10; i++) await click("Add pair");
    await expect(page.getByRole("button", { name: "Add pair" })).toHaveCount(0);
    for (let i = 0; i < 10; i++) {
      const suffix = i ? String(i) : "";
      await page
        .locator('[name="statement' + suffix + '"]')
        .setInputFiles("../examples/gst/gstr2b.json");
      await page
        .locator('[name="register' + suffix + '"]')
        .setInputFiles("../examples/gst/register.csv");
    }
    await click("Reconcile");
    await expect(batch.getByText("Batch results · 10 of 10")).toBeVisible();
    await expect(batch.getByRole("alert")).toHaveCount(0);
    await expect(
      batch.getByRole("button", { name: "View results" }),
    ).toHaveCount(9);
    await page.getByRole("button", { name: "Remove pair" }).first().click();
    await expect(batch).toHaveCount(0);
    await expect(report).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add pair" })).toBeVisible();
  } finally {
    if (base) server.stdin.end("stop\n");
    else server.kill();
  }
});

test("retained GST history, monthly changes and private downloads", async ({
  page,
}) => {
  test.setTimeout(90000);
  const server = spawn(python, ["-m", "tests.browser_server", "--retained"], {
    cwd: root,
    stdio: ["pipe", "pipe", "inherit"],
  });
  try {
    page.setDefaultTimeout(10000);
    const [data] = await once(server.stdout, "data");
    const [port, token] = String(data).trim().split(" ");
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto("http://127.0.0.1:" + port + "/#" + token);
    await click("Preview login");
    await click("GST");
    await click("GST history");
    await expect(page.getByText(/Run a comparison and choose/)).toBeVisible();
    const statement = await readFile("../examples/gst/gstr2b.json", "utf8");
    const register = await readFile("../examples/gst/register.csv", "utf8");
    const today = new Date();
    const periods = [-1, 0].map((offset) => {
      const d = new Date(today.getFullYear(), today.getMonth() + offset, 1);
      return (
        String(d.getMonth() + 1).padStart(2, "0") + String(d.getFullYear())
      );
    });
    for (const period of periods) {
      await click("Compare files");
      await page.locator('input[name="statement"]').setInputFiles({
        name: "books.json",
        mimeType: "application/json",
        buffer: Buffer.from(statement.replaceAll("112026", period)),
      });
      await page.locator('input[name="register"]').setInputFiles({
        name: "register.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(
          register
            .replaceAll("112026", period)
            .replace("SR-102", period === periods[0] ? "SR-102" : "NEW"),
        ),
      });
      await click("Reconcile");
      await click("Save to history");
      await expect(
        page.getByText("Saved in this encrypted workspace."),
      ).toBeVisible();
      if (period === periods[0])
        await expect(page.getByText(/No prior month/)).toBeVisible();
    }
    await expect(
      page.locator(".gst-trend tbody tr").first().locator("td").last(),
    ).toHaveText("-1");
    await expect(
      page.getByRole("button", { name: "Download follow-up" }),
    ).toBeDisabled();
    await page
      .getByRole("combobox", { name: "Supplier GSTIN", exact: true })
      .selectOption("29ABCDE1234F1ZW");
    const vendor = page.waitForEvent("download");
    await click("Download follow-up");
    await click("Save unencrypted");
    expect((await vendor).suggestedFilename()).toContain(
      "follow-up-29ABCDE1234F1ZW",
    );
    const archive = page.waitForEvent("download");
    await click("Download encrypted archive");
    const bytes = await readFile(await (await archive).path());
    expect(bytes.toString("ascii", 0, 6)).toBe("SRGST1");
    const picker = page.getByLabel("Import archive (.srgst)");
    await picker.setInputFiles({
      name: "bad.srgst",
      mimeType: "application/octet-stream",
      buffer: bytes.subarray(1),
    });
    await expect(page.getByRole("alert")).toContainText("Invalid archive");
    await picker.setInputFiles({
      name: "valid.srgst",
      mimeType: "application/octet-stream",
      buffer: bytes,
    });
    await expect(
      page.getByText("This archive is already in history."),
    ).toBeVisible();
    await expect(
      page
        .getByRole("combobox", { name: "Saved comparison", exact: true })
        .locator("option"),
    ).toHaveCount(2);
    await page
      .getByRole("region", { name: "Reconciliation history" })
      .screenshot({
        path: "../.tmp/gst-history.png",
        animations: "disabled",
      });
    await page.setViewportSize({ width: 320, height: 900 });
    await click("Dark theme");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await click("Review discrepancies");
    const workflow = page.getByRole("region", {
      name: "Discrepancy resolutions",
    });
    const review = workflow
      .getByRole("button", { name: "Review case" })
      .first();
    await review.click();
    const dialog = page.getByRole("dialog");
    await dialog.getByText("Original evidence").click();
    await expect(
      dialog.getByRole("region", { name: "Amount comparison" }),
    ).toBeVisible();
    await dialog.getByLabel("Assigned reviewer").fill("Asha");
    await dialog
      .getByLabel("Resolution status")
      .selectOption("Waiting for vendor");
    await dialog
      .getByLabel("Correction or update note")
      .fill("Check revised taxable amount.\nAwaiting vendor reply.");
    await click("Save update");
    await expect(dialog).toBeVisible();
    await dialog.getByLabel("Follow-up deadline").fill("2020-01-02");
    await click("Save update");
    await expect(dialog).toHaveCount(0);
    await workflow.getByLabel("Case filter").selectOption("Overdue");
    await expect(
      workflow.getByRole("button", { name: "Review case" }),
    ).toHaveCount(1);
    await expect(workflow.getByText("Asha", { exact: true })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await review.click();
    await expect(dialog.getByText(/Awaiting vendor reply/)).toBeVisible();
    await dialog.getByLabel("Resolution status").selectOption("Resolved");
    await dialog
      .getByLabel("Correction or update note")
      .fill("Verified revised invoice.");
    await click("Save update");
    await expect(workflow.getByText(/No discrepancies match/)).toBeVisible();
    await workflow.getByLabel("Case filter").selectOption("Resolved");
    await review.click();
    await expect(dialog.getByText("Verified revised invoice.")).toBeVisible();
    await dialog
      .getByLabel("Correction or update note")
      .fill("New amendment received.");
    await click("Reopen case");
    await expect(dialog).toHaveCount(0);
    await click("Aging dashboard");
    await expect(
      workflow.getByRole("button", { name: "View cases" }),
    ).toHaveCount(2);
    await page.setViewportSize({ width: 1280, height: 960 });
    await click("Light theme");
    await workflow.screenshot({
      path: "../.tmp/gst-aging.png",
      animations: "disabled",
    });
    await workflow.getByRole("button", { name: "View cases" }).first().click();
    await workflow.getByLabel("Find case").fill("Asha");
    await review.click();
    await expect(dialog.getByText("New amendment received.")).toBeVisible();
    await dialog.screenshot({
      path: "../.tmp/gst-editor.png",
      animations: "disabled",
    });
    await click("Cancel");
    await workflow.getByLabel("Find case").fill("");
    await click("Select page");
    await expect(workflow.getByText("8 selected · 500 max")).toBeVisible();
    await click("Refresh");
    await expect(workflow.getByText("0 selected · 500 max")).toBeVisible();
    await click("Select page");
    await workflow.getByLabel("Priority filter").selectOption("Normal");
    await expect(workflow.getByText("0 selected · 500 max")).toBeVisible();
    await workflow.getByLabel("Priority filter").selectOption("");
    await workflow.getByLabel("Select case 1", { exact: true }).check();
    await workflow.getByLabel("Select case 2", { exact: true }).check();
    await click("Bulk update");
    await dialog.getByLabel("Assignment").selectOption("assign");
    await dialog.getByLabel("New reviewer").fill("Sana");
    await dialog
      .getByRole("combobox", { name: "Priority", exact: true })
      .selectOption("Urgent");
    await dialog.getByLabel("Resolution status").selectOption("In review");
    await dialog.getByLabel("Deadline action").selectOption("set");
    await dialog.getByLabel("New deadline").fill("2020-01-02");
    await dialog
      .getByLabel("Batch note")
      .fill("Check revised purchase register.");
    let release!: () => void;
    const delayed = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      "**/cases/bulk",
      async (route) => {
        await delayed;
        await route.fulfill({
          status: 409,
          json: { message: "Synthetic conflict" },
        });
      },
      { times: 1 },
    );
    await click("Apply to 2 selected");
    const edited = workflow.locator(".case-line").filter({ hasText: "Sana" });
    try {
      await expect(edited).toHaveCount(2);
      await expect(edited.first()).toContainText("Saving changes");
      await expect(workflow.getByText("2 cases updated.")).toHaveCount(0);
    } finally {
      release();
    }
    await expect(dialog.getByRole("alert")).toHaveText("Synthetic conflict");
    await expect(edited).toHaveCount(0);
    await expect(dialog.getByLabel("Batch note")).toHaveValue(
      "Check revised purchase register.",
    );
    await click("Apply to 2 selected");
    await expect(dialog).toHaveCount(0);
    await expect(workflow.getByText("2 cases updated.")).toBeVisible();
    await workflow.getByLabel("Priority filter").selectOption("Urgent");
    await expect(
      workflow.getByRole("button", { name: "Review case" }),
    ).toHaveCount(2);
    await workflow.screenshot({
      path: "../.tmp/gst-bulk.png",
      animations: "disabled",
    });
    await review.click();
    await expect(
      dialog.getByText("Check revised purchase register."),
    ).toBeVisible();
    await expect(
      dialog.getByRole("combobox", { name: "Priority", exact: true }),
    ).toHaveValue("Urgent");
    await click("Cancel");
    await click("Aging dashboard");
    await click("View report");
    const monthly = workflow.getByRole("region", {
      name: "Monthly management",
    });
    await expect(monthly.getByText("Sana", { exact: true })).toBeVisible();
    await expect(monthly.getByText("Asha", { exact: true })).toBeVisible();
    const managementFile = page.waitForEvent("download");
    await click("Download monthly Excel");
    await click("Save unencrypted");
    const file = await managementFile;
    expect(file.suggestedFilename()).toMatch(
      /^SumRivet-management-\d{4}-\d{2}\.xlsx$/,
    );
    expect((await readFile(await file.path())).subarray(0, 2).toString()).toBe(
      "PK",
    );
    await monthly.screenshot({
      path: "../.tmp/gst-management.png",
      animations: "disabled",
    });
    await page.setViewportSize({ width: 320, height: 900 });
    await click("Dark theme");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.setViewportSize({ width: 1280, height: 960 });
    let targetReads = 0;
    page.on("request", (req) => {
      if (req.method() === "GET" && req.url().endsWith("/reconcile/sla"))
        targetReads++;
    });
    await click("Executive");
    const executive = page.getByRole("region", { name: "Executive dashboard" });
    const service = page.getByRole("region", { name: "Service levels" });
    await expect(service).toContainText("100.0%");
    for (const period of periods) {
      await executive
        .getByLabel("Executive month")
        .fill(period.slice(2) + "-" + period.slice(0, 2));
      await click("View month");
      await expect(
        executive.getByRole("button", { name: "Refresh dashboard" }),
      ).toBeEnabled();
      expect(targetReads).toBe(1);
    }
    await click("Refresh dashboard");
    await expect(
      executive.getByRole("button", { name: "Refresh dashboard" }),
    ).toBeEnabled();
    expect(targetReads).toBe(2);
    await expect(service).toContainText("100.0%");
    await expect(
      page.getByRole("region", { name: "Reviewer trends" }),
    ).toContainText("Asha");
    await expect(
      page.getByRole("region", { name: "Vendor recurrence" }),
    ).toContainText("29ABCDE1234F1ZW");
    await page
      .getByLabel("Find vendor or finding")
      .fill("no-matching-supplier");
    await expect(
      page.getByText("No matching recurring discrepancies."),
    ).toBeVisible();
    await page.getByLabel("Find vendor or finding").clear();
    await page.locator(".exec-view").screenshot({
      path: "../.tmp/gst-executive.png",
      animations: "disabled",
    });
    await executive.locator("summary").first().click();
    await executive.getByLabel("Urgent hours").fill("100");
    await click("Save targets");
    await expect(executive.getByRole("alert")).toContainText(
      "Targets must increase",
    );
    await executive.getByLabel("Urgent hours").fill("4");
    await click("Save targets");
    await expect(executive.getByText(/Version 1 saved/)).toBeVisible();
    await executive.getByText("Target history").click();
    await expect(executive.getByText(/Initial defaults/)).toBeVisible();
    const protectedFile = page.waitForEvent("download");
    await click("Monthly PDF");
    await click("Save encrypted");
    const protectedPdf = await protectedFile;
    expect(protectedPdf.suggestedFilename()).toBe("SumRivet-export.srex");
    const cipher = await readFile(await protectedPdf.path());
    expect(cipher.subarray(0, 5).toString()).toBe("SREX1");
    expect(cipher.includes(Buffer.from("%PDF"))).toBe(false);
    const download = page.waitForEvent("download");
    await click("Monthly PDF");
    await click("Save unencrypted");
    const pdf = await download;
    expect(pdf.suggestedFilename()).toMatch(
      /^SumRivet-executive-\d{4}-\d{2}\.pdf$/,
    );
    expect((await readFile(await pdf.path())).subarray(0, 4).toString()).toBe(
      "%PDF",
    );
    await pdf.saveAs("../.tmp/gst-executive.pdf");
    await page.setViewportSize({ width: 320, height: 900 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    await page.setViewportSize({ width: 1280, height: 960 });
    await click("Resolutions");
    await workflow.getByRole("button", { name: "View cases" }).first().click();
    await workflow.getByLabel("Case filter").selectOption("Past SLA");
    await expect(
      workflow.getByText("No discrepancies match this filter."),
    ).toBeVisible();
    await workflow.getByLabel("Case filter").selectOption("SLA · On track");
    await expect(
      workflow.getByRole("button", { name: "Review case" }),
    ).toHaveCount(8);
    await click("GST history");
    await click(
      "Open " +
        periods[0].slice(0, 2) +
        "/" +
        periods[0].slice(2) +
        " baseline",
    );
    await expect(page.getByText(/No prior month/)).toBeVisible();
    await click("Settings");
    await page.getByText("Open encrypted download").click();
    const input = page.getByLabel("Encrypted download (.srex)");
    const restored = page.waitForEvent("download");
    page.once("dialog", (dialog) => dialog.accept());
    await input.setInputFiles({
      name: "example.srex",
      mimeType: "application/octet-stream",
      buffer: cipher,
    });
    const opened = await restored;
    expect(opened.suggestedFilename()).toBe("SumRivet-export.pdf");
    expect(
      (await readFile(await opened.path())).subarray(0, 4).toString(),
    ).toBe("%PDF");
  } finally {
    server.stdin.end("stop\n");
  }
});
