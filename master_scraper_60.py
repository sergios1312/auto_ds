import pandas as pd
from playwright.sync_api import sync_playwright
import time
import os

def procesar_60_casos():
    input_file = "casos_procesados.xlsx"
    output_file = "casos_finalizados.xlsx"
    
    if not os.path.exists(input_file):
        print(f"No se encontró {input_file}")
        return

    df = pd.read_excel(input_file)
    
    # Cast safety to avoid pandas dtype exception BEFORE assigning Error strings!
    df['fecha'] = pd.Series([""] * len(df), dtype=object)
    df['tecnico'] = pd.Series([""] * len(df), dtype=object)
    
    casos = df['codigo de caso'].dropna().astype(str).tolist()
    
    # IMPORTANTE: Aseguramos que la consola use utf-8
    import sys
    import codecs
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach()) if hasattr(sys.stdout, 'detach') else sys.stdout

    print(f"Iniciando extracción masiva de {len(casos)} casos...")

    with sync_playwright() as p:
        # channel="chrome" para evadir detección de Chromium bot si es necesario, pero msedge es mas seguro en windows
        # Usaré el default chromium pero con args
        browser = p.chromium.launch(headless=False, args=['--disable-blink-features=AutomationControlled'])
        context = browser.new_context(viewport={'width': 1280, 'height': 800})
        page = context.new_page()

        print("1. Iniciando sesión de forma totalmente automatizada...")
        page.goto("https://dealersystem-abroad.dji.com/en/")
        page.wait_for_timeout(3000)

        # La clave del error de login anterior: El login DE DJI ESTÁ EN UN IFRAME! 
        # Playwright no busca dentro de iframes a menos que se especifique iterar sobre ellos.
        logged_in = False
        print("Buscando caja de login...")
        
        # Primero buscar en frames
        for frame in page.frames:
            try:
                # Utilizamos el selector que confirmó el Agent: #form-basic_UserName o placeholder
                user_input = frame.locator("input#form-basic_UserName, input[type='text'], input[placeholder*='ccount']").first
                if user_input.count() > 0:
                    print("Formulario encontrado dentro de un IFRAME. Llenando...")
                    user_input.fill("QTC-agras", timeout=5000)
                    frame.locator("input#form-basic_PassWord, input[type='password'], input[placeholder*='assword']").first.fill("QTCagras2026@.")
                    # A veces hay captcha, intentamos dar enter para subida natural
                    frame.locator("input#form-basic_PassWord, input[type='password']").first.press("Enter")
                    try:
                       frame.locator("button.dui-btn-primary, button[type='submit'], .login-btn").first.click(timeout=2000)
                    except: pass
                    logged_in = True
                    break
            except:
                continue
                
        # Si no lo encontró en IFrames, buscar en el DOM principal
        if not logged_in:
            try:
                user_input = page.locator("input#form-basic_UserName, input[type='text'], input[placeholder*='ccount']").first
                if user_input.count() > 0:
                    print("Formulario encontrado en la página PRINCIPAL. Llenando...")
                    user_input.fill("QTC-agras", timeout=5000)
                    page.locator("input#form-basic_PassWord, input[type='password'], input[placeholder*='assword']").first.fill("QTCagras2026@.")
                    page.locator("input#form-basic_PassWord, input[type='password']").first.press("Enter")
                    try:
                       page.locator("button.dui-btn-primary, button[type='submit'], .login-btn").first.click(timeout=2000)
                    except: pass
            except Exception as e:
                print(f"Error llenando DOM principal: {e}")

        # Esperar validación
        print("Esperando redirección al menú principal MyCase...")
        try:
            page.wait_for_url("**/MyCase*", timeout=15000)
            print("Login confirmado con éxito automágicamente.")
        except:
            print("Redirección forzada a MyCase...")
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
            page.wait_for_timeout(3000)

        # En caso de Banners y cookies (si no se cerraron, pueden bloquear la tabla)
        try:
            page.locator("text=Accept All").first.click(timeout=1000)
            page.locator("button:has-text('Close')").first.click(timeout=1000)
        except: pass

        # Iteración de Extracción
        success_count = 0
        
        for index, row in df.iterrows():
            case_no = str(row['codigo de caso']).strip()
            if not case_no or case_no.lower() == 'nan':
                continue
                
            try:
                # Regresar a base para evitar que se quede pegado en Detalles
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                
                page.wait_for_selector("input#keyword", timeout=15000)
                page.fill("input#keyword", case_no)
                page.click("input.btn.btn-primary:not(#printBtn)")
                
                # Esperar aparición de fila en Search Results
                row_selector = f"tr:has-text('{case_no}')"
                page.wait_for_selector(row_selector, timeout=10000)
                row_locator = page.locator(row_selector).first
                
                # 1. FECHA
                created_date = "Datos no encontrados"
                if row_locator.count() > 0:
                    created_date = row_locator.locator("td").nth(5).inner_text().strip()
                
                # Entrar a link para conseguir TECNICO
                link = row_locator.locator("a").first
                href = link.get_attribute("href")
                
                dealer = "Datos no encontrados"
                
                # Si hay href, abrimos página (es mejor que click() con new window si intercepta iframes)
                if href:
                    with context.expect_page() as new_page_info:
                        link.click()
                    new_page = new_page_info.value
                    new_page.wait_for_load_state("domcontentloaded")
                    new_page.wait_for_timeout(1000)
                    
                    # 2. TÉCNICO (El Agent comprobó que sólo se halla bajo el modal "Print", si existe)
                    try:
                        print_elem = new_page.locator("button:has-text('Print'), a:has-text('Print'), [onclick*='Print']").first
                        if print_elem.count() > 0:
                            with new_page.expect_popup(timeout=5000) as p_info:
                                print_elem.click()
                            popup = p_info.value
                            popup.wait_for_load_state("domcontentloaded")
                            popup.wait_for_timeout(1000)
                            
                            js_ex = """() => {
                                let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes("Dealer Contact Person") && el.children.length === 0);
                                return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null;
                            }"""
                            val = popup.evaluate(js_ex)
                            if val:
                                dealer = val.strip()
                            popup.close()
                    except:
                        pass
                    
                    # Fallback general en el body principal por si es un caso de "Evaluation/Garantia" normal
                    if dealer == "Datos no encontrados":
                        try:
                            js_ex = """() => {
                                let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes("Dealer Contact Person") && el.children.length === 0);
                                return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null;
                            }"""
                            val = new_page.evaluate(js_ex)
                            if val:
                                dealer = val.strip()
                        except:
                            pass

                    new_page.close()
                else:
                    created_date = "Enlace inactivo"

                # Guardamos lo encontrado!
                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer
                
                if "Datos no encontrados" not in created_date or "Datos no encontrados" not in dealer:
                    success_count += 1
                
                print(f"[{index + 1}/{len(df)}] {case_no} -> FECHA: {created_date} | TÉCNICO: {dealer}")
                
            except Exception as e:
                df.at[index, 'fecha'] = "Datos no encontrados"
                df.at[index, 'tecnico'] = "Datos no encontrados"
                print(f"[{index + 1}/{len(df)}] {case_no} -> TIMEOUT RED")

        try:
            df.to_excel(output_file, index=False)
            print(f"\n==========================================")
            print(f"RESULTADO: Se guardaron {len(df)} registros.")
            print(f"Casos con información encontrada: {success_count}/{len(df)}")
            print(f"Exportado correctamente en '{output_file}'")
            print(f"==========================================")
        except PermissionError:
            print(f"CIERRA '{output_file}' EN EXCEL Y VUELVE A EJECUTAR. NO SE PUEDE ESCRIBIR SI ESTÁ ABIERTO.")

        browser.close()

if __name__ == '__main__':
    procesar_60_casos()
