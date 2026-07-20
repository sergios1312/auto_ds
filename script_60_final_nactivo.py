from playwright.sync_api import sync_playwright
import pandas as pd
import time

def extract_60_cases():
    with sync_playwright() as p:
        # Modo completamente silencioso y potente (headless)
        browser = p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled', '--window-size=1920,1080'])
        context = browser.new_context(viewport={'width': 1920, 'height': 1080})
        page = context.new_page()

        print("1. Conectando al portal DJI de forma nativa...", flush=True)
        page.goto("https://dealersystem-abroad.dji.com/en/")
        page.wait_for_load_state("networkidle")

        print("2. Llenando credenciales...", flush=True)
        # Llenamos en el DOM principal obligatoriamente, sin iframes.
        try:
            page.wait_for_selector("#form-basic_UserName", timeout=15000)
            page.fill("#form-basic_UserName", "QTC-agras")
            page.fill("#form-basic_PassWord", "QTCagras2026@.")
            page.click(".dui-btn-primary")
        except Exception as e:
            print(f"Error de login en DOM inicial: {e}")

        page.wait_for_timeout(4000)
        
        # Redirigir a MyCase
        if "MyCase" not in page.url:
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase", wait_until="domcontentloaded")
            
        try:
            page.wait_for_selector("input#keyword", timeout=15000)
            print(">>> LOGIN EXITOSO <<<", flush=True)
        except:
            print(">>> FALLÓ EL LOGIN. ABORTANDO. <<<")
            browser.close()
            return
            
        # Preparando DataFrame
        df = pd.read_excel("casos_procesados.xlsx")
        df['fecha'] = pd.Series([""] * len(df), dtype=object)
        df['tecnico'] = pd.Series([""] * len(df), dtype=object)
        
        success = 0
        
        print(f"3. Extrayendo los {len(df)} casos a ultra-velocidad...", flush=True)
        for index, row in df.iterrows():
            case_no = str(row['codigo de caso']).strip()
            if not case_no or case_no.lower() == 'nan': continue
            
            created_date = "Datos no encontrados"
            dealer = "tecnico no encontrado"
            
            try:
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                page.wait_for_selector("input#keyword", timeout=10000)
                
                # Búsqueda
                page.fill("input#keyword", case_no)
                page.evaluate("document.querySelector('input.btn.btn-primary:not(#printBtn)').click()")
                
                # Obtener la fecha en la tabla
                row_sel = f"tr:has-text('{case_no}')"
                page.wait_for_selector(row_sel, timeout=7000)
                tr_row = page.locator(row_sel).first
                
                if tr_row.count() > 0:
                    created_date = tr_row.locator("td").nth(5).inner_text().strip()
                
                # Solo entrar a buscar el técnico si pudimos ubicar el caso
                if tr_row.count() > 0:
                    href = tr_row.locator("a").first.get_attribute("href")
                    if href:
                        with context.expect_page() as p_info:
                            tr_row.locator("a").first.click()
                        new_page = p_info.value
                        new_page.wait_for_load_state("domcontentloaded")
                        new_page.wait_for_timeout(1000)
                        
                        # Buscar el Print button y entrar
                        try:
                            btn = new_page.locator("button:has-text('Print'), a:has-text('Print'), [onclick*='Print']").first
                            if btn.count() > 0:
                                with new_page.expect_popup(timeout=4000) as modal_info:
                                    btn.click()
                                modal = modal_info.value
                                modal.wait_for_load_state("domcontentloaded")
                                modal.wait_for_timeout(500)
                                val = modal.evaluate("() => { let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes('Dealer Contact Person') && el.children.length===0); return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null; }")
                                if val: dealer = val.strip()
                                modal.close()
                        except: pass
                        
                        if dealer == "tecnico no encontrado":
                            try:
                                val = new_page.evaluate("() => { let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes('Dealer Contact Person') && el.children.length===0); return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null; }")
                                if val: dealer = val.strip()
                            except: pass
                            
                        new_page.close()

                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer
                
                if "Datos no encontrados" not in created_date: success += 1
                
                print(f"[{index+1}/60] OK -> {case_no}", flush=True)
                
            except Exception as e:
                df.at[index, 'fecha'] = "Datos no encontrados"
                df.at[index, 'tecnico'] = "tecnico no encontrado"
                print(f"[{index+1}/60] FALLO TRAS TIMEOUT -> {case_no}", flush=True)

        df.to_excel("casos_finalizados.xlsx", index=False)
        print(f"\n¡Extracción finalizada! Casos leídos: {success}/60.", flush=True)
        print("El archivo 'casos_finalizados.xlsx' ha sido guardado exitosamente.", flush=True)
        
        browser.close()

if __name__ == "__main__":
    extract_60_cases()
