"""Exercise the running local console with synthetic data only.

Install playwright and run `python -m playwright install chromium` first.
Start the API with a disposable FRAUD_DB_PATH, then run this script.
"""

import os
import uuid

from playwright.sync_api import expect, sync_playwright


def main():
    base = os.environ.get("FRAUD_TEST_URL", "http://127.0.0.1:8000")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base)
        expect(page.locator("#metric-total")).to_have_text("0")
        for scenario in ("normal", "velocity", "high_value", "fraud_ring"):
            page.select_option("#scenario", scenario)
            with page.expect_response(lambda response: response.url.endswith("/simulate")) as response:
                page.locator("#simulation-form button").click()
            assert response.value.ok, response.value.text()
            expect(page.locator("#simulation-form button")).to_be_enabled()
        expect(page.locator("#metric-total")).to_have_text("26")
        expect(page.locator(".donut-inner strong")).to_have_text("26")
        page.locator('nav a[data-view="transactions"]').click()
        expect(page.locator("#transactions-table tbody tr")).to_have_count(26)
        page.select_option("#action-filter", "decline")
        expect(page.locator("#transactions-table tbody tr").first).to_be_visible()
        page.locator("#transactions-table button").first.click()
        expect(page.locator("#detail-dialog")).to_be_visible()
        page.get_by_role("button", name="Close transaction details").click()
        page.locator('nav a[data-view="rules"]').click()
        expect(page.locator("#rule-count")).to_have_text("20 rules")
        page.locator("#rule-submit").click()
        expect(page.locator("#rule-count")).to_have_text("21 rules")
        page.locator('nav a[data-view="cases"]').click()
        case_form = page.locator(".case-form").first
        case_form.locator("input").fill("Synthetic browser verification")
        case_form.locator("select").select_option("false_positive")
        with page.expect_response(lambda response: "/decision" in response.url) as response:
            case_form.locator("button").click()
        assert response.value.ok
        page.locator('nav a[data-view="audit"]').click()
        page.locator("#verify-audit").click()
        expect(page.locator("#audit-verification")).to_contain_text("Audit integrity verified")
        expect(page.locator("#audit-verification")).not_to_contain_text("undefined")
        page.locator('nav a[data-view="network"]').click()
        expect(page.locator("#network-graph svg")).to_be_visible()
        page.locator(".entity-chip").first.click()
        expect(page.locator("#network-detail pre")).to_be_visible()
        page.locator("#new-transaction").click()
        form = page.locator("#transaction-form")
        for field, value in {"card_token": "tok_browser_" + uuid.uuid4().hex[:8],
                             "merchant_id": "merchant_browser", "amount": "12.50", "device_id": "device_browser"}.items():
            form.locator(f'[name="{field}"]').fill(value)
        with page.expect_response(lambda response: response.url.endswith("/transactions") and response.request.method == "POST") as response:
            form.locator('button[type="submit"]').click()
        assert response.value.ok, response.value.text()
        expect(page.locator("#detail-dialog")).to_be_visible()
        page.get_by_role("button", name="Close transaction details").click()
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(base + "/#overview")
        expect(page.locator("#metric-total")).to_have_text("27")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile horizontal overflow"
        expect(page.locator('nav a[data-view="cases"]')).to_be_visible()
        assert not errors, errors
        browser.close()
        print("PASS: scenarios, all decision counts, inspection, rules, cases, audit, graph, submission, mobile layout; no browser JS errors")


if __name__ == "__main__":
    main()
