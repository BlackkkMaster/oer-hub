const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function scenario(browser) {
    const { TEST_URL, SUBJECT, TEST_COOKIE, TEST_SESSION } = process.env;
    const context = await browser.newContext({baseURL: TEST_URL});
    await context.addCookies([{name: TEST_COOKIE, value: TEST_SESSION, url: TEST_URL}]);
    const page = await context.newPage();
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(SUBJECT + "materials/batch/upload/");
    const logo = await page.locator(".university-mark").evaluate(img => img.currentSrc);
    assert.ok(await page.locator(".university-mark").evaluate(img => img.naturalWidth > 0));
    assert.equal(await page.locator('link[rel="icon"]').evaluate(link => link.href), logo);
    await page.fill("#id_semester", "2");
    await page.fill("#id_folder", "Лекции");
    await page.setInputFiles("#batch-files", [1,2].map(n => ({
        name: "lecture-" + n + ".txt", mimeType: "text/plain", buffer: Buffer.from("Матрицы")
    })));
    await page.locator("#batch-preview input").first().fill("Введение");
    await page.click("#batch-form button[type=submit]");
    await page.getByText("Добавлено 2 из 2.").waitFor();
    await page.goto(SUBJECT);
    const manage = page.getByText("Управление", {exact:true});
    await manage.focus();
    await page.keyboard.press("Enter");
    await page.getByText("Журнал материалов").waitFor();
    await page.keyboard.press("Escape");
    assert.equal(await page.getByText("Журнал материалов").isVisible(), false);
    await context.clearCookies();
    for (const width of [320, 1280]) {
        await page.setViewportSize({width, height: 900});
        await page.goto(SUBJECT);
        if (width === 320) await page.click(".tree-folder > summary");
        assert.equal(await page.locator(".tree-folder[open]").count(), 0);
        await page.fill("#tree-query", "введ лекции");
        assert.equal(await page.locator(".tree-item:visible").count(), 1);
        await page.fill("#tree-query", "");
        assert.equal(await page.locator(".tree-folder[open]").count(), 0);
        await page.fill("#tree-query", "матрица");
        await page.getByText("В списке совпадений нет").waitFor();
        await page.press("#tree-query", "Enter");
        await page.locator("article mark").nth(1).waitFor();
        assert.equal(await page.inputValue("#id_discipline"), SUBJECT.split("/")[2]);
        assert.equal(await page.inputValue("#id_q"), "матрица");
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
        const [file] = await Promise.all([
            page.waitForEvent("download"),
            page.locator("article [data-recent-id]").first().click(),
        ]);
        assert.equal(await file.failure(), null);
        await page.goto("/");
        await page.click("#recent summary");
        await page.locator("#recent a").first().waitFor();
        await page.uncheck("#remember-history");
        await page.goto(SUBJECT);
        await page.fill("#tree-query", "введ");
        await Promise.all([
            page.waitForEvent("download"),
            page.locator(".tree-item:visible [data-recent-id]").click(),
        ]);
        await page.goto("/");
        assert.equal(await page.isChecked("#remember-history"), false);
        assert.equal(await page.isVisible("#recent"), false);
        await page.check("#remember-history");
        await page.goto(SUBJECT);
        await page.fill("#tree-query", "введ");
        assert.equal(await page.locator(".tree-item:visible").count(), 1);
        await page.getByText("Введение", {exact:true}).click();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
        assert.equal(await page.getByText("Управление").count(), 0);
        await page.click(".history > summary");
        await page.locator("[data-copy-url]").first().waitFor();
        if (width === 320) await page.click("#bookmark");
        await page.goto("/");
        await page.click("#favorites summary");
        await page.locator("#favorites a").getByText("Введение").waitFor();
        await page.fill(".hero input", "матрица");
        await page.click(".hero button");
        await page.locator("article").nth(1).waitFor();
    }
    await page.click("#theme-toggle");
    await page.reload();
    assert.equal(await page.locator("html").getAttribute("data-bs-theme"), "dark");
    assert.deepEqual(errors, []);
}
(async () => {
    const browser = await chromium.launch({channel: process.env.BROWSER_CHANNEL || "chrome"});
    try { await scenario(browser); } finally { await browser.close(); }
})();
