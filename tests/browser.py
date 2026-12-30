"""Offline browser smoke test. Uses a separate tenant and no production worker."""

import time
from pathlib import Path
from threading import Thread

import uvicorn
from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

from backend.db import engine
from backend.jobs import step, uid
from backend.main import app
from scripts.demo import install
from scripts.provision import seed
from tests.test_guard import fake

if __name__ == "__main__":
    t = "test-" + uid()
    password = uid()
    with engine.begin() as c:
        seed(c, t, t, password, ["viewer", "editor", "admin", "approver", "publisher"])
        install(c, t)
        install(c, t)
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=8019, lifespan="off", log_level="error"
        )
    )
    Thread(target=server.run, daemon=True).start()
    import os

    os.environ["PUBLIC_ORIGIN"] = "http://127.0.0.1:8019"
    Path("artifacts").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=960))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(12000)
        page.goto(os.environ["PUBLIC_ORIGIN"])

        def click(name):
            page.get_by_role("button", name=name, exact=True).last.click()

        page.get_by_label("Username").fill(t)
        page.get_by_label("Password").fill(password)
        page.keyboard.press("Enter")
        brand = page.get_by_label("Brand", exact=True)
        brand.select_option("sample-lotus")
        expect(page.get_by_text("Reviews (4)", exact=True)).to_be_visible()
        expect(brand).to_have_value("sample-lotus")
        brand.select_option("b1")
        expect(page.get_by_text("Reviews (0)", exact=True)).to_be_visible()
        click("Import Excel")
        page.get_by_label("Destination store").select_option("s1")
        page.locator("input[type=file]").set_input_files("samples/Cedar.xlsx")
        expect(page.get_by_text("4 valid", exact=False)).to_be_visible()
        page.get_by_label("Destination store").select_option("s2")
        expect(page.get_by_text("4 valid", exact=False)).to_be_hidden()
        expect(page.get_by_role("button", name="Import rows")).to_be_disabled()
        page.keyboard.press("Escape")
        click("New review")
        page.get_by_label("Destination store").select_option("s2")
        page.get_by_label("Review date (optional)").fill("2026-01-05")
        page.get_by_label("Review ID").fill("QA-001")
        page.get_by_label("Review text").fill("Quick service, high prices.")
        page.get_by_label("Star rating").fill("3")
        click("Generate response")
        expect(page.get_by_role("heading", name="History", exact=True)).to_be_visible()
        for _ in range(2):
            time.sleep(0.1)
            assert step(fake, t)
        click("Inbox")
        page.get_by_label("From", exact=True).fill("2026-01-06")
        page.get_by_label("To", exact=True).fill("2026-01-05")
        expect(page.get_by_role("alert")).to_contain_text("end date")
        click("Clear filters")
        click("Open Response Studio")
        expect(page.get_by_text("5 Jan 2026", exact=False)).to_be_visible()
        picker = page.get_by_label("Choose a review")
        expect(picker.locator("option:checked")).to_have_text("3 ★ - Quick service, high prices.")
        expect(page.get_by_text("No prior replies")).to_be_hidden()
        page.locator("summary").filter(has_text="Response similarity").click()
        expect(page.get_by_text("No prior replies")).to_be_visible()
        click("Regenerate response")
        page.keyboard.press("Escape")
        expect(page.get_by_text("Version 1", exact=False)).to_have_count(0)
        page.screenshot(path="artifacts/studio.png")
        click("Review for approval")
        expect(page.locator("select[aria-label=Status] option:checked")).to_have_text("Action required")
        click("Approve")
        page.get_by_label("Reason").fill("Checked")
        click("Approve")
        page.get_by_label("Status", exact=True).select_option(label="Approved")
        click("Simulate delivery")
        click("Simulate delivery")
        expect(page.get_by_text("Simulation succeeded", exact=False)).to_be_visible()
        with page.expect_download() as dl:
            page.get_by_text("Download Excel").click()
        assert dl.value.suggested_filename.endswith(".xlsx")
        with dl.value.path().open("rb") as stream:
            sheet = load_workbook(stream).active
            assert sheet.title == "Responses"
            headers, row = list(sheet.values)
            assert headers == (
                "Review ID",
                "Business Name",
                "Review Sentiment",
                "Generated Response",
                "Response Uniqueness Score",
                "Language",
                "Guardrail Status",
                "Approval Status",
                "Publishing Status",
                "Published Date",
                "Error Details",
            )
            assert row == (
                "QA-001",
                "Cedar West",
                "Mixed",
                "Glad service was quick, and sorry pricing disappointed you.",
                None,
                "en",
                "Passed",
                "Approved",
                "Pending",
                None,
                None,
            )
        click("Inbox")
        for width in (768, 320):
            page.set_viewport_size(dict(width=width, height=800))
            page.get_by_role("button", name="QA-001", exact=False).click()
            expect(
                page.get_by_text("Simulation succeeded", exact=False)
            ).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.screenshot(path=f"artifacts/audit-{width}.png")
            click("Back")
        expect(page.locator("#filters")).to_be_hidden()
        click("Filters")
        expect(page.get_by_label("From", exact=True)).to_be_visible()
        click("Filters")
        click("Menu")
        click("History")
        expect(page.locator("tbody tr")).to_have_count(1)
        expect(page.get_by_text("Processing activity")).to_have_count(0)
        assert page.locator(".scroll").first.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        click("Menu")
        click("Brand settings")
        page.locator("summary").filter(has_text="Response uniqueness").click()
        expect(page.get_by_label("Maximum allowed similarity")).to_be_visible()
        page.set_viewport_size(dict(width=1440, height=960))
        page.get_by_label("Brand", exact=True).select_option("sample-lotus")
        expect(page.get_by_text("Lotus", exact=False).filter(has_text="Response settings").last).to_be_visible()
        page.locator("summary").filter(has_text="Response uniqueness").click()
        expect(page.get_by_label("Maximum allowed similarity")).to_have_value("90")
        click("History")
        expect(page.get_by_label("Store", exact=True)).to_have_count(0)
        expect(page.locator("tbody tr")).to_have_count(4)
        assert page.locator("tbody td").evaluate_all(
            "cells => cells.every(c => c.scrollWidth <= c.clientWidth + 1)"
        )
        page.get_by_label("Publishing", exact=True).select_option(label="Unconfirmed")
        expect(page.locator("tbody tr")).to_have_count(0)
        click("Clear filters")
        page.locator("tr").filter(has_text="lemon rice").get_by_role(
            "button", name="View"
        ).click()
        expect(page.get_by_text("Generation attempts (2)")).to_be_hidden()
        page.locator("summary").filter(has_text="Response similarity").click()
        expect(page.get_by_text("Generation attempts (2)")).to_be_visible()
        expect(page.get_by_text("lemon rice", exact=False).last).to_be_visible()
        click("Brand settings")
        page.locator("summary").filter(has_text="Response languages").click()
        page.get_by_label("Telugu", exact=True).check()
        page.locator("summary").filter(has_text="Response uniqueness").click()
        page.get_by_label("Maximum allowed similarity").fill("85")
        page.once("dialog", lambda d: d.accept())
        click("Save changes")
        expect(page.get_by_text("Brand settings saved.")).to_be_visible()
        click("Inbox")
        expect(page.get_by_text("The settings used", exact=False)).to_be_visible()
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        click("Sign out")
        expect(page.get_by_label("Username")).to_be_visible()
        page.wait_for_timeout(4200)
        assert not any("/v1/jobs?" in url or "/v1/responses?" in url for url in requests)
        assert not errors, errors
        browser.close()
    server.should_exit = True
    print("Browser flow passed")
