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
from scripts.provision import seed
from tests.test_guard import fake

if __name__ == "__main__":
    t = "test-" + uid()
    password = uid()
    with engine.begin() as c:
        seed(c, t, t, password, ["viewer", "editor", "admin", "approver", "publisher"])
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
        click("Import Excel")
        page.locator("input[type=file]").set_input_files("samples/Cedar.xlsx")
        expect(page.get_by_text("4 valid", exact=False)).to_be_visible()
        page.keyboard.press("Escape")
        click("New review")
        page.get_by_label("Review ID").fill("QA-001")
        page.get_by_label("Review text").fill("Quick service, high prices.")
        page.get_by_label("Star rating").fill("3")
        click("Generate response")
        expect(page.get_by_role("heading", name="History")).to_be_visible()
        for _ in range(2):
            time.sleep(0.1)
            assert step(fake, t)
        click("Inbox")
        expect(page.get_by_text("No prior replies")).to_be_visible()
        click("View revision history")
        expect(page.get_by_text("Version 1", exact=False)).to_be_visible()
        page.screenshot(path="artifacts/studio.png")
        click("Approve")
        page.get_by_label("Reason").fill("Checked")
        click("Approve")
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
                "Cedar East",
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
        click("Brand settings")
        expect(page.get_by_label("Maximum similarity")).to_be_visible()
        assert not errors, errors
        browser.close()
    server.should_exit = True
    print("Browser flow passed")
