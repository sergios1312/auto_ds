from playwright.sync_api import sync_playwright
import time
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto("https://dealersystem-abroad.dji.com/en/")
    page.fill("input[name*='email'], input[name*='account'], input[type='text']", "QTC-agras")
    page.fill("input[name*='password'], input[type='password']", "QTCagras2026@.")
    page.click("button[type='submit'], input[type='submit'], .login-btn")
    page.wait_for_timeout(3000)
    page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
    page.wait_for_selector("input#keyword")
    page.fill("input#keyword", "FWRC260327000177")
    page.click("input.btn.btn-primary:not(#printBtn)")
    page.wait_for_timeout(2000)
    href = page.get_attribute("a:has-text('FWRC260327000177')", "href")
    print("HREF_RESULT:", href)
    browser.close()
