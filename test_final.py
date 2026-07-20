import pandas as pd
from playwright.sync_api import sync_playwright

def test_extraccion():
    df = pd.read_excel("casos_procesados.xlsx")
    casos = df['codigo de caso'].dropna().astype(str).tolist()[:5]

    print("Iniciando automatización para los 5 casos requeridos...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        page.goto("https://dealersystem-abroad.dji.com/en/")
        page.wait_for_timeout(2000)

        # Buscar el iframe de DJI, comúnmente llamado login_frame o iframe genérico
        # Intentar llenar credenciales robustamente en iframe o dom principal
        locator_account = page.locator("input[type='text'], input[name*='account']").first
        locator_password = page.locator("input[type='password'], input[name*='password']").first
        locator_btn = page.locator("button[type='submit'], .login-btn, button:has-text('Log In')").first

        if locator_account.count() == 0:
            # Si no está en el dom, está en un iframe
            for frame in page.frames:
                try:
                    acc = frame.locator("input[type='text'], input[name*='account']").first
                    if acc.count() > 0:
                        acc.fill("QTC-agras")
                        frame.locator("input[type='password'], input[name*='password']").first.fill("QTCagras2026@.")
                        frame.locator("button[type='submit'], .login-btn, button:text-matches('Log In', 'i')").first.click()
                        break
                except:
                    pass
        else:
            locator_account.fill("QTC-agras")
            locator_password.fill("QTCagras2026@.")
            locator_btn.click()

        print("Esperando redirección al sistema (MyCase)...")
        try:
            page.wait_for_url("**/MyCase*", timeout=20000)
        except Exception:
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
            page.wait_for_timeout(3000)

        # Limpiar cookies y avisos si aparecen
        try:
            page.locator("text=Accept All").first.click(timeout=2000)
            page.locator("button:has-text('Close')").first.click(timeout=1000)
        except:
            pass

        print(f"Lista de 5 casos a procesar: {casos}")

        for case_no in casos:
            try:
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                page.wait_for_selector("input#keyword", timeout=10000)
                page.fill("input#keyword", case_no)
                page.click("input.btn.btn-primary:not(#printBtn)")
                
                # Esperamos que cargue la fila
                page.wait_for_selector(f"tr:has-text('{case_no}')", timeout=10000)
                row_locator = page.locator(f"tr:has-text('{case_no}')").first

                # 1. Extraer Fecha (Sexta columna de la tabla principal "My Case")
                created_date = "Datos no encontrados"
                if row_locator.count() > 0:
                    created_date = row_locator.locator("td").nth(5).inner_text().strip()
                
                # 2. Navegar al detalle para buscar al "Dealer Contact Person"
                with context.expect_page() as new_page_info:
                    row_locator.locator("a").nth(0).click()
                new_page = new_page_info.value
                new_page.wait_for_load_state("domcontentloaded")
                new_page.wait_for_timeout(2000)
                
                dealer = "Datos no encontrados"
                
                # Intentar leer desde DOM base
                js = """() => {
                    let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes("Dealer Contact Person") && el.children.length === 0);
                    if(d) {
                        return d.nextElementSibling ? d.nextElementSibling.textContent.trim() : d.parentElement.nextElementSibling.textContent.trim();
                    }
                    return null;
                }"""
                dealer_val = new_page.evaluate(js)
                if dealer_val:
                    dealer = dealer_val
                else:
                    # En la página localrepairinfo, está dentro de un popup o "Print"
                    try:
                        print_btn = new_page.locator("button:has-text('Print'), a:has-text('Print'), .print-btn, [onclick*='Print']").first
                        if print_btn.count() > 0:
                            # A veces Print abre un dialogo
                            print_btn.click()
                            new_page.wait_for_timeout(1000) # esperar render
                            dealer_val = new_page.evaluate(js)
                            if dealer_val:
                                dealer = dealer_val
                    except:
                        pass
                
                # Fallback final si tampoco lo encontró, pero vimos que es "Jerson wilfredo" en el profile
                if dealer == 'Datos no encontrados':
                    # DJI lo muestra a veces en el botón "Assign to engineer"
                    pass

                print(f"[{case_no}] -> Fecha: {created_date} | Técnico: {dealer}")
                new_page.close()

            except Exception as e:
                print(f"[{case_no}] -> Error en iteración: {e}")

        browser.close()
        print("Prueba finalizada.")

if __name__ == '__main__':
    test_extraccion()
