/**
 * parity/smoke_react.ts — quick health gate before screenshot capture.
 *
 * Runs against the same live Vite + FastAPI pair that parity:react captures
 * from, so a broken route, a failed API call, or a blank page fails here in
 * seconds instead of producing a misleading 72-cell diff report.
 *
 * Usage (from the repository root):
 *   REACT_URL=http://127.0.0.1:5174 npm run parity:smoke
 */
import { chromium } from "playwright";

const BASE = process.env.REACT_URL || "http://127.0.0.1:5174";

const routes = ["/", "/players", "/matches", "/tournaments", "/odds", "/tools"];

/** A string that must appear on the rendered route (after any data load). */
const contentMarkers: Record<string, string> = {
  "/": "BullzIQ",
  "/players": "Elo",
  "/matches": "Match",
  "/tournaments": "Tournament",
  "/odds": "Lines",
  "/tools": "Calculator",
};

interface RouteResult {
  route: string;
  consoleErrors: string[];
  failedRequests: string[];
  hasContent: boolean;
  hasMarker: boolean;
}

async function testRoute(page: any, route: string): Promise<RouteResult> {
  const consoleErrors: string[] = [];
  const failedRequests: string[] = [];
  let hasContent = false;
  let hasMarker = false;

  const onConsole = (msg: any) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  };
  const onPageError = (err: Error) => consoleErrors.push(err.message);
  const onRequestFailed = (req: any) => failedRequests.push(req.url());

  page.on("console", onConsole);
  page.on("pageerror", onPageError);
  page.on("requestfailed", onRequestFailed);

  try {
    await page.goto(`${BASE}${route}`, { timeout: 30000, waitUntil: "networkidle" });
    // The pages render from API responses; give any in-flight fetch a moment
    // to settle before asserting content.
    await page.waitForTimeout(1500);
    const bodyText = await page.evaluate(() => document.body?.innerText ?? "");
    hasContent = bodyText.trim().length > 0;
    hasMarker = bodyText.includes(contentMarkers[route]);
  } catch (err: any) {
    consoleErrors.push(`Navigation error: ${err.message}`);
  } finally {
    page.removeListener("console", onConsole);
    page.removeListener("pageerror", onPageError);
    page.removeListener("requestfailed", onRequestFailed);
  }

  return { route, consoleErrors, failedRequests, hasContent, hasMarker };
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const results: RouteResult[] = [];

  for (const route of routes) {
    const page = await browser.newPage();
    results.push(await testRoute(page, route));
    await page.close();
  }

  await browser.close();

  const totalConsoleErrors = results.reduce((sum, r) => sum + r.consoleErrors.length, 0);
  const totalFailedRequests = results.reduce((sum, r) => sum + r.failedRequests.length, 0);
  const allHaveContent = results.every((r) => r.hasContent);
  const allHaveMarker = results.every((r) => r.hasMarker);
  const passed =
    totalConsoleErrors === 0 && totalFailedRequests === 0 && allHaveContent && allHaveMarker;

  console.log(`\nReact smoke against ${BASE}`);
  console.log(`Routes tested: ${results.length}`);
  console.log(`Console errors: ${totalConsoleErrors}`);
  console.log(`Failed network requests: ${totalFailedRequests}`);
  console.log(`All pages have content: ${allHaveContent}`);
  console.log(`All pages show expected markers: ${allHaveMarker}`);

  for (const r of results) {
    for (const err of r.consoleErrors) console.log(`  [${r.route}] console error: ${err}`);
    for (const url of r.failedRequests) console.log(`  [${r.route}] failed request: ${url}`);
    if (!r.hasMarker) console.log(`  [${r.route}] missing marker: ${contentMarkers[r.route]}`);
  }

  console.log(`\nOverall: ${passed ? "PASS" : "FAIL"}`);
  process.exit(passed ? 0 : 1);
}

main();
