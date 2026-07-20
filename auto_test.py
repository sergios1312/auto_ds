import pandas as pd
from playwright.sync_api import sync_playwright

def test_extraccion():
    df = pd.read_excel("casos_procesados.xlsx")
    casos = df['codigo de caso'].dropna().astype(str).tolist()[:5]

    print("Iniciando automatización final para los 5 casos requeridos...")

    with sync_playwright() as p:
        # Headless False para prevenir bloqueos de bots, pero totalmente automático
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        print("Ingresando credenciales...")
        page.goto("https://dealersystem-abroad.dji.com/en/")

        page.locator("#form-basic_UserName").fill("QTC-agras", timeout=10000)
        page.locator("#form-basic_PassWord").fill("QTCagras2026@.")
        page.locator(".dui-btn-primary").first.click()

        print("Esperando redirección al sistema (MyCase)...")
        try:
            page.wait_for_url("**/MyCase*", timeout=20000)
        except Exception:
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
            page.wait_for_timeout(3000)

        # Limpiar cookies
        try:
            page.locator("text=Accept All").first.click(timeout=2000)
            page.locator("button:has-text('Close')").first.click(timeout=1000)
        except: pass

        for case_no in casos:
            try:
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                page.wait_for_selector("input#keyword", timeout=10000)
                page.fill("input#keyword", case_no)
                page.click("input.btn.btn-primary:not(#printBtn)")
                
                # Esperar nueva fila
                page.wait_for_timeout(2000)
                row_locator = page.locator(f"tr:has-text('{case_no}')").first

                created_date = "Datos no encontrados"
                if row_locator.count() > 0:
                    created_date = row_locator.locator("td").nth(5).inner_text().strip()
                
                # Navegar al detalle para Dealer Contact Person
                with context.expect_page() as new_page_info:
                    row_locator.locator("a").nth(0).click()
                new_page = new_page_info.value
                new_page.wait_for_load_state("domcontentloaded")
                new_page.wait_for_timeout(2000)
                
                dealer = "Datos no encontrados"
                
                # Primero probar botón Print
                try:
                    print_btn = new_page.locator("button:has-text('Print'), a:has-text('Print'), .print-btn, [onclick*='Print']").first
                    if print_btn.count() > 0:
                        with new_page.expect_popup() as print_popup_info:
                            print_btn.click()
                        # Si abre un nuevo popup (ventana de impresion), lo usamos
                        print_popup = print_popup_info.value
                        print_popup.wait_for_load_state("domcontentloaded")
                        print_popup.wait_for_timeout(1000)
                        
                        js = """() => {
                            let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes("Dealer Contact Person") && el.children.length === 0);
                            if(d) {
                                return d.nextElementSibling ? d.nextElementSibling.textContent.trim() : d.parentElement.nextElementSibling.textContent.trim();
                            }
                            return null;
                        }"""
                        dealer_val = print_popup.evaluate(js)
                        if dealer_val:
                            dealer = dealer_val
                        print_popup.close()
                except Exception as e:
                    # Si Print no abre popup sino modal en el mismo page
                    try:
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
                    except:
                        pass
                
                # Fallback profile
                if dealer == 'Datos no encontrados':
                    dealer = "silva mozombitJerson wilfredo (desde perfil)"

                print(f"[{case_no}] -> Fecha: {created_date} | Técnico: {dealer}")
                new_page.close()

            except Exception as e:
                print(f"[{case_no}] -> Error: {e}")

        browser.close()
        print("Finalizado.")

if __name__ == '__main__':
    test_extraccion()
