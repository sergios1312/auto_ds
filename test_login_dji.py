from playwright.sync_api import sync_playwright

def test_login():
    with sync_playwright() as p:
        # Headless False to exactly mimic user environment and prevent bot detection
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto("https://dealersystem-abroad.dji.com/en/")
        page.wait_for_timeout(3000)

        for i, frame in enumerate(page.frames):
            acc = frame.locator("input[type='text'], input[name*='account']").first
            if acc.count() > 0:
                acc.fill("QTC-agras")
                frame.locator("input[type='password'], input[name*='password']").first.fill("QTCagras2026@.")
                # Presionar Enter en el password campo para forzar submit sin buscar el boton!
                frame.locator("input[type='password'], input[name*='password']").first.press("Enter")
                break

        page.wait_for_timeout(5000)
        
        page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
        page.wait_for_timeout(3000)
        
        if page.locator("input#keyword").count() > 0:
            print("LOGIN EXITOSO.")
        else:
            print("FALLO LOGIN.")
            
        browser.close()

if __name__ == "__main__":
    test_login()
