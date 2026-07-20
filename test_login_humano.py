from playwright.sync_api import sync_playwright

def test_login():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        page.goto("https://dealersystem-abroad.dji.com/en/")
        page.wait_for_timeout(3000)

        for i, frame in enumerate(page.frames):
            acc = frame.locator("input[type='text'], input[name*='account']").first
            if acc.count() > 0:
                # Usar TYPE en lugar de FILL para simular un humano escribiendo letra por letra
                acc.type("QTC-agras", delay=150)
                page.wait_for_timeout(500)
                pw = frame.locator("input[type='password'], input[name*='password']").first
                pw.type("QTCagras2026@.", delay=150)
                page.wait_for_timeout(500)
                
                # Clic físicamente usando bounding box y no el DOM
                btn = frame.locator("button[type='submit'], .login-btn").first
                box = btn.bounding_box()
                if box:
                    page.mouse.click(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                else:
                    pw.press("Enter")
                break

        page.wait_for_timeout(6000)
        
        page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
        page.wait_for_timeout(3000)
        
        if page.locator("input#keyword").count() > 0:
            print("LOGIN EXITOSO.")
        else:
            print("FALLO LOGIN.")
            
        browser.close()

if __name__ == "__main__":
    test_login()
