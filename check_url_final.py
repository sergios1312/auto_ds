
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()
    page.goto("https://dealersystem-abroad.dji.com/en/")
    page.fill("input[name*='email'], input[name*='account'], input[type='text']", "QTC-agras")
    page.fill("input[name*='password'], input[type='password']", "QTCagras2026@.")
    page.click("button[type='submit'], input[type='submit'], .login-btn")
    page.wait_for_timeout(3000)
    page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
    
    case_no = "FWRC260410000287"
    page.fill("input#keyword", case_no)
    page.click("input.btn.btn-primary:not(#printBtn)")
    page.wait_for_timeout(2000)
    
    with context.expect_page() as new_page_info:
        page.click(f"a:has-text('{case_no}')", timeout=5000)
    new_page = new_page_info.value
    new_page.wait_for_load_state("domcontentloaded")
    print("MIRA AQUI EL URL FINAL:")
    print(new_page.url)
    browser.close()
