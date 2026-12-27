// An address the site does not have, and the footer's "Report an error" link with and without
// JavaScript. The "Not found" page is rendered by the build, so its own HTML cannot name the
// address asked for: the browser adds it.
import { expect, type Page, test } from "@playwright/test";

const NEW_ISSUE = "https://github.com/ark4u/DOGE/issues/new";

const reportLink = (page: Page) => page.getByRole("link", { name: "Report an error" });

/** The link's href for a page's address. */
function reportOf(pageUrl: string): string {
  const title = `Error on ${pageUrl}`;
  const body = `Page: ${pageUrl}\n\nWhat is wrong, and where did you see the correct fact?\n\n`;
  return `${NEW_ISSUE}?${new URLSearchParams({ title, body })}`;
}

test("An unknown address is Not found, and its error report names that address, then the next page's", async ({
  page,
  baseURL,
}) => {
  const response = await page.goto("/no/such/page");

  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "Not found" })).toBeVisible();
  await expect(reportLink(page)).toHaveAttribute("href", reportOf(`${baseURL}/no/such/page`));

  await page.getByRole("navigation").getByRole("link", { name: "Sessions" }).click();
  await expect(page.getByRole("heading", { name: "Sessions of the 18th Lok Sabha" })).toBeVisible();
  await expect(reportLink(page)).toHaveAttribute("href", reportOf(`${baseURL}/sessions`));
});

test.describe("Without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("a page's error report names its address", async ({ page, baseURL }) => {
    await page.goto("/sessions");

    await expect(reportLink(page)).toHaveAttribute("href", reportOf(`${baseURL}/sessions`));
  });

  test("the Not found page's error report still opens a new issue", async ({ page }) => {
    await page.route("https://github.com/**", (route) => route.fulfill({ body: "GitHub" }));
    const response = await page.goto("/no/such/page");

    expect(response?.status()).toBe(404);
    await reportLink(page).click();
    await expect(page).toHaveURL(NEW_ISSUE);
  });
});
