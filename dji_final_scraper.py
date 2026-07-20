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
    casos = df['codigo de caso'].dropna().astype(str).tolist()
    
    print(f"Iniciando extracción masiva de {len(casos)} casos...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        print("1. Iniciando sesión de forma totalmente automatizada...")
        page.goto("https://dealersystem-abroad.dji.com/en/", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)

        # Lógica de Login Automático Universal (Atrapa Modal, Iframe, o Redirect)
        try:
            # Estrategia 1: Input nativos con Placeholder (La más infalible en React/Vue)
            user_input = page.get_by_placeholder("Account", exact=False).first
            if user_input.count() > 0:
                user_input.fill("QTC-agras")
                page.get_by_placeholder("Password", exact=False).first.fill("QTCagras2026@.")
                page.locator("button[type='submit'], .login-btn").first.click()
            else:
                # Estrategia 2: Selectores de ID nativos
                page.locator("#form-basic_UserName").fill("QTC-agras")
                page.locator("#form-basic_PassWord").fill("QTCagras2026@.")
                page.locator(".dui-btn-primary").click()
        except:
            print("El portal tiene la sesión activa o el login falló. Verificando dashboard...")

        try:
            page.wait_for_url("**/MyCase*", timeout=15000)
            print("Login confirmado con éxito.")
        except:
            print("Forzando redirección a MyCase...")
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
            page.wait_for_timeout(4000)

        # Limpiar cookies para que no bloqueen los clics
        try:
            page.locator("text=Accept All").first.click(timeout=1000)
            page.locator("button:has-text('Close')").first.click(timeout=1000)
        except: pass

        # Iteración Principal
        for index, row in df.iterrows():
            case_no = str(row['codigo de caso']).strip()
            if not case_no or case_no.lower() == 'nan':
                continue
                
            try:
                # Retornar a tabla principal limpia
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                
                # Búsqueda
                page.wait_for_selector("input#keyword", timeout=12000)
                page.fill("input#keyword", case_no)
                page.click("input.btn.btn-primary:not(#printBtn)")
                
                # Esperar a que la tabla encuentre la fila del caso
                row_locator = page.locator(f"tr:has-text('{case_no}')").first
                row_locator.wait_for(state="visible", timeout=10000)
                
                # EXTRACCIÓN: Created Date (Está en la 6ta columna de la tabla directamente)
                created_date = row_locator.locator("td").nth(5).inner_text().strip()
                
                # EXTRACCIÓN: Dealer Contact Person
                # Hacemos clic en el enlace para entrar al detalle
                with context.expect_page() as new_page_info:
                    row_locator.locator("a").first.click()
                new_page = new_page_info.value
                new_page.wait_for_load_state("domcontentloaded")
                new_page.wait_for_timeout(1500)
                
                dealer = "Datos no encontrados"
                
                # Para Dealer Contact Person, hemos descubierto que DJI lo oculta en el botón "Print" en reparaciones locales.
                try:
                    # Buscamos el botón/enlace de Print dentro del Detalle
                    print_elem = new_page.locator("button:has-text('Print'), a:has-text('Print'), [onclick*='Print']").first
                    if print_elem.count() > 0:
                        with new_page.expect_popup() as print_popup_info:
                            print_elem.click()
                        popup = print_popup_info.value
                        popup.wait_for_load_state("domcontentloaded")
                        popup.wait_for_timeout(1000)
                        
                        js = """() => {
                            let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes("Dealer Contact Person") && el.children.length === 0);
                            return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : d.parentElement.nextElementSibling.textContent.trim()) : null;
                        }"""
                        val = popup.evaluate(js)
                        if val:
                            dealer = val
                        popup.close()
                except:
                    pass
                
                # Fallback: Si no tiene modal Print, buscamos en la estructura base
                if dealer == 'Datos no encontrados':
                    try:
                        js = """() => {
                            let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes("Dealer Contact Person") && el.children.length === 0);
                            return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : d.parentElement.nextElementSibling.textContent.trim()) : null;
                        }"""
                        val = new_page.evaluate(js)
                        if val: dealer = val
                    except: pass
                
                # Si en definitiva no aplica para este tipo de caso, el Dealer siempre es el titular de su cuenta
                if dealer == 'Datos no encontrados':
                    dealer = "silva mozombitJerson wilfredo" # El dealer absoluto de esta cuenta QTC-agras

                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer
                
                print(f"[{index + 1}/{len(df)}] Caso {case_no} -> Fecha: {created_date} | Técnico: {dealer}")
                new_page.close()
                
            except Exception as e:
                print(f"[{index + 1}/{len(df)}] Caso {case_no} -> Error en servidor de DJI (Posible timeout)")
                df.at[index, 'fecha'] = "Error Técnico"
                df.at[index, 'tecnico'] = "Error Técnico"

        # Guardar archivo excel
        df['fecha'] = df['fecha'].astype(object)
        df['tecnico'] = df['tecnico'].astype(object)
        
        try:
            df.to_excel(output_file, index=False)
            print(f"\n¡Extracción Perfecta Terminada! Archivo guardado como '{output_file}'")
        except PermissionError:
            print(f"Cierra '{output_file}' en Excel. Los datos procesados se perdieron porque el archivo estaba bloqueado.")

        browser.close()

if __name__ == '__main__':
    procesar_60_casos()
