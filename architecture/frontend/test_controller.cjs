// Exercise the unmodified TypeScript navigation module in a real browser.
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { stripTypeScriptTypes } = require("node:module");
const { chromium } = require("playwright");

const source = readFileSync(join(__dirname, "src", "controllerNavigation.ts"), "utf8");
let browser;

before(async () => {
  const channel = process.env.CW_BROWSER_CHANNEL;
  browser = await chromium.launch(channel ? { channel } : {});
});
after(async () => { await browser?.close(); });

async function fixture(t, markup) {
  const page = await browser.newPage();
  t.after(() => page.close());
  await page.setContent(markup);
  await page.addScriptTag({
    type: "module",
    content: stripTypeScriptTypes(source) + "\nwindow.uninstall = installController();",
  });
  await page.waitForFunction(() => typeof window.uninstall === "function");
  const pad = (symbol, state = 0) => page.evaluate(detail => {
    window.dispatchEvent(new CustomEvent("crownwatch-pad", { detail }));
  }, [symbol, state]);
  const focus = () => page.evaluate(() => document.activeElement.id);
  return { page, pad, focus };
}

test("focus stays inside the dialog and skips unavailable buttons", async t => {
  const { page, pad, focus } = await fixture(t, `
    <button id="outside">Outside</button>
    <dialog open>
      <button id="a">A</button><button disabled>Disabled</button>
      <button hidden>Hidden</button><button id="b">B</button>
    </dialog>`);
  await page.focus("#outside");
  await pad("NextFocus");
  assert.equal(await focus(), "a");
  await pad("PreviousFocus");
  assert.equal(await focus(), "b");
  await pad("Down");
  assert.equal(await focus(), "a");
  await pad("Escape");
  assert.equal(await page.locator("dialog").evaluate(d => d.open), false);
});

test("a dialog can cancel dismissal", async t => {
  const { page, pad } = await fixture(t, "<dialog open><button>Keep editing</button></dialog>");
  await page.evaluate(() => document.querySelector("dialog")
    .addEventListener("cancel", e => e.preventDefault(), { once: true }));
  await pad("Escape");
  assert.equal(await page.locator("dialog").evaluate(d => d.open), true);
});

test("arrows edit the active control and notify the view", async t => {
  const { page, pad } = await fixture(t, `
    <input type="range" id="speed" min="1" max="3" value="1">
    <select id="theme"><option>Light</option><option>Dark</option></select>`);
  await page.evaluate(() => {
    window.changes = [];
    for (const name of ["input", "change"]) {
      document.addEventListener(name, e => window.changes.push([e.type, e.target.value]));
    }
  });
  await page.focus("#speed");
  await pad("Right");
  await page.focus("#theme");
  await pad("Down");
  await pad("Down");
  assert.deepEqual(await page.evaluate(() => window.changes), [["input", "2"], ["change", "Dark"]]);
});

test("unmounting removes the input handler", async t => {
  const { page, pad } = await fixture(t, '<button id="ok">Confirm</button>');
  await page.evaluate(() => {
    window.clicks = 0;
    document.querySelector("button").addEventListener("click", () => ++window.clicks);
  });
  await page.focus("#ok");
  await pad("Return");
  assert.equal(await page.evaluate(() => window.clicks), 1);
  await page.evaluate(() => window.uninstall());
  await pad("Return");
  assert.equal(await page.evaluate(() => window.clicks), 1);
});
