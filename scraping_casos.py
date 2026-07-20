import pandas as pd
from playwright.sync_api import sync_playwright, TimeoutError
import os
import time

def scrape_casos(input_file="casos_procesados.xlsx", output_file="casos_finalizados.xlsx"):
    print(f"Iniciando proceso. Leyendo '{input_file}'...")
    
    if not os.path.exists(input_file):
        print(f"Error: No se encontró el archivo '{input_file}'.")
        return

    try:
        df = pd.read_excel(input_file)
    except PermissionError:
        print(f"Error: El archivo '{input_file}' está abierto en Excel. Ciérralo e intenta nuevamente.")
        return
        
    print(f"Se cargarón {len(df)} casos para procesar.")

    with sync_playwright() as p:
        # Lanzamos el navegador de forma visible (headless=False) para que puedas ver el proceso.
        # Cuando estés seguro de que funciona perfecto, puedes cambiarlo a headless=True
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        print("Ingresando a la plataforma DJI Dealer System...")
        page.goto("https://dealersystem-abroad.dji.com/en/")
        
        # Como Playwright va rápido, damos tiempo para que el usuario o el bot pongan las credenciales.
        # Llenando credenciales
        try:
            # Estos selectores son genéricos y suelen funcionar en la mayoría de login. Si no funciona, 
            # el script esperará 15 segundos antes de continuar, asumiendo que tú lo llenaste a mano.
            page.fill("input[name*='email'], input[name*='account'], input[type='text']", "QTC-agras", timeout=5000)
            page.fill("input[name*='password'], input[type='password']", "QTCagras2026@.")
            page.click("button[type='submit'], input[type='submit'], .login-btn")
        except:
            print("No se auto-detectó el formulario de login. Por favor inicia sesión manualmente en la ventana del navegador si es necesario.")
        
        # Esperar a estar dentro del sistema (esperar a que exista el panel lateral o que la URL cambie)
        print("Esperando conexión al sistema...")
        page.wait_for_timeout(3000)
        
        # Navegar directamente al módulo "My Case"
        print("Entrando al módulo 'My Case'...")
        page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
        page.wait_for_load_state("networkidle")
        
        # Ocultar banners de cookies si existen (botón de Accept All)
        try:
            page.click("text=Accept All", timeout=3000)
            page.click("button:has-text('Close')", timeout=1000)
        except:
            pass # Si no hay banners, no pasa nada

        # Iterar sobre cada código del excel
        for index, row in df.iterrows():
            case_no = str(row['codigo de caso']).strip()
            if not case_no or case_no.lower() == 'nan':
                continue
                
            print(f"[{index + 1}/{len(df)}] Buscando caso: {case_no}...")
            
            try:
                # Asegurar que estamos en My case y la caja de búsqueda esté libre
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                page.wait_for_selector("input#keyword")
                page.fill("input#keyword", "") # Limpiar búsqueda anterior
                page.fill("input#keyword", case_no)
                
                # Clic en botón "Search"
                page.click("input.btn.btn-primary:not(#printBtn)")
                
                # Dar tiempo a que actualice la tabla
                page.wait_for_timeout(2000)
                
                # Buscar el enlace del caso en la tabla y hacer clic en él esperando nueva pestaña
                link_selector = f"a:has-text('{case_no}')"
                page.wait_for_selector(link_selector, timeout=5000)
                
                with context.expect_page() as new_page_info:
                    page.click(link_selector)
                new_page = new_page_info.value
                
                new_page.wait_for_load_state("domcontentloaded")
                new_page.wait_for_timeout(1000) # Tiempo de seguridad para que renderice los datos
                
                # Extraemos el texto usando JavaScript para buscar el texto de las etiquetas
                # y devolver el nodo siguiente (que contiene el valor). Funciona independientemente 
                # de si usan tablas (td), spans o divs en el código fuente de DJI.
                js_extract = """(label) => {
                    const elements = Array.from(document.querySelectorAll('*'));
                    const target = elements.find(el => el.textContent.trim() === label && el.children.length === 0);
                    if (target) {
                        return target.nextElementSibling ? target.nextElementSibling.textContent.trim() : 
                               target.parentElement.nextElementSibling ? target.parentElement.nextElementSibling.textContent.trim() : 'No encontrado';
                    }
                    return 'No encontrado';
                }"""
                
                created_date = new_page.evaluate(js_extract, "Created Date")
                dealer_contact = new_page.evaluate(js_extract, "Dealer Contact Person")
                
                # Guardar en el dataframe
                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer_contact
                
                print(f"  -> Fecha: {created_date} | Técnico: {dealer_contact}")
                
                new_page.close()
                
            except TimeoutError:
                print(f"  -> Timeout. No se encontró información para el caso {case_no} (Posiblemente no exista).")
                if len(context.pages) > 1:
                    context.pages[-1].close()
            except Exception as e:
                print(f"  -> Error procesando el caso {case_no}: {e}")
                if len(context.pages) > 1:
                    context.pages[-1].close()

        # Guardar archivo final
        try:
            df.to_excel(output_file, index=False)
            print(f"\n¡Proceso finalizado! Los resultados con las fechas y técnicos se guardaron en '{output_file}'.")
        except PermissionError:
            print(f"\n¡Atención! No se pudo guardar '{output_file}' porque está abierto en Excel. Ciérralo y los datos se imprimirán.")

if __name__ == "__main__":
    scrape_casos()
