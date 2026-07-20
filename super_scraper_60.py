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
    
    # Cast safety
    df['fecha'] = pd.Series([""] * len(df), dtype=object)
    df['tecnico'] = pd.Series([""] * len(df), dtype=object)
    
    casos = df['codigo de caso'].dropna().astype(str).tolist()
    
    import sys
    import codecs
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach()) if hasattr(sys.stdout, 'detach') else sys.stdout

    print(f"Iniciando extracción masiva automatizada de {len(casos)} casos...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=['--disable-blink-features=AutomationControlled'])
        context = browser.new_context(viewport={'width': 1366, 'height': 768})
        page = context.new_page()

        print("1. Iniciando Autologin en Portal DJI...")
        page.goto("https://dealersystem-abroad.dji.com/en/", wait_until="domcontentloaded")
        
        # LA CLAVE DEL EXITO: Esperar a que DJI inyecte el Iframe de CAS!
        print("Esperando que el marco de seguridad (iframe) de DJI cargue...")
        try:
            # Esperar a que exista cualquer iframe en el DOM (Usualmente cas.dji.com)
            iframe_element = page.wait_for_selector("iframe", timeout=15000)
            frame = iframe_element.content_frame()
            
            print("IFRAME Detectado. Inyectando credenciales...")
            # Llenar datos
            frame.locator("input[type='text'], input[placeholder*='ccount']").first.fill("QTC-agras", timeout=10000)
            frame.locator("input[type='password']").first.fill("QTCagras2026@.")
            
            # Dar tiempo y presionar Enter
            page.wait_for_timeout(1000)
            frame.locator("input[type='password']").first.press("Enter")
            
            # Por si acaso presionar boton de login si Enter no funcionó
            try:
                frame.locator("button.dui-btn-primary, button[type='submit']").first.click(timeout=3000)
            except: pass
            
        except Exception as e:
            print("No se detectó IFRAME a tiempo o hubo error, intentando en pagina principal...")
            try:
                page.locator("input[type='text'], input[placeholder*='ccount']").first.fill("QTC-agras", timeout=5000)
                page.locator("input[type='password']").first.fill("QTCagras2026@.")
                page.locator("input[type='password']").first.press("Enter")
                page.locator("button.dui-btn-primary, button[type='submit']").first.click(timeout=2000)
            except:
                pass

        print("Esperando que DJI autorice el acceso y redirija al MyCase...")
        # A veces el login toma tiempo
        page.wait_for_timeout(4000)
        
        # Direccionar a MyCase explícitamente si aún no estamos ahí
        if "MyCase" not in page.url:
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase", wait_until="domcontentloaded")
            
        # Comprobar que en serio logueó
        try:
            page.wait_for_selector("input#keyword", timeout=15000)
            print("¡LOGIN FLUIDO Y EXITOSO! Comenzando extracción...")
        except:
            print("El portal bloqueó el autologin. Por favor detén el script, logueate manualmente y usa el script manual.")
            browser.close()
            return

        # Limpiar cookies para que no bloqueen los clics
        try:
            page.locator("text=Accept All").first.click(timeout=1000)
            page.locator("button:has-text('Close')").first.click(timeout=1000)
        except: pass

        success_count = 0
        
        for index, row in df.iterrows():
            case_no = str(row['codigo de caso']).strip()
            if not case_no or case_no.lower() == 'nan':
                continue
                
            try:
                # Regresar a base para evitar que se quede pegado en Detalles
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase", wait_until="domcontentloaded")
                
                # Búsqueda
                page.wait_for_selector("input#keyword", timeout=12000)
                page.locator("input#keyword").fill(case_no)
                page.locator("input.btn.btn-primary:not(#printBtn)").click()
                
                # Esperar aparición de fila en Search Results
                row_selector = f"tr:has-text('{case_no}')"
                page.wait_for_selector(row_selector, timeout=10000)
                row_locator = page.locator(row_selector).first
                
                # 1. FECHA (6ta columna)
                created_date = "Datos no encontrados"
                if row_locator.count() > 0:
                    created_date = row_locator.locator("td").nth(5).inner_text().strip()
                
                # 2. TÉCNICO
                dealer = "Datos no encontrados"
                link = row_locator.locator("a").nth(0)
                href = link.get_attribute("href")
                
                if href:
                    with context.expect_page() as new_page_info:
                        link.click()
                    new_page = new_page_info.value
                    new_page.wait_for_load_state("domcontentloaded")
                    new_page.wait_for_timeout(1500)
                    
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
                    
                    # Fallback general en el body principal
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
                    created_date = "Enlace inactivo o no es link"

                # Guardamos lo encontrado!
                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer
                
                if "Datos no encontrados" not in created_date or "Datos no encontrados" not in dealer:
                    success_count += 1
                
                print(f"[{index + 1}/{len(df)}] {case_no} -> FECHA: {created_date} | TÉCNICO: {dealer}", flush=True)
                
            except Exception as e:
                df.at[index, 'fecha'] = "Datos no encontrados"
                df.at[index, 'tecnico'] = "Datos no encontrados"
                print(f"[{index + 1}/{len(df)}] {case_no} -> TIMEOUT/DATO OCULTO", flush=True)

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
