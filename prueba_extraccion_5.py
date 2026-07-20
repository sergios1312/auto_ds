import pandas as pd
from playwright.async_api import async_playwright, TimeoutError
import asyncio
import os
import time

MAX_CONCURRENT_PAGES = 5

async def extract_field(page, label):
    """Extrae un campo de manera extremadamente robusta buscando coincidencias de texto parcial."""
    try:
        # Buscamos cualquier elemento que contenga el texto del label (ignorando mayúsculas o dos puntos)
        # y extraemos el texto de su hermano adyacente o del elemento padre adyacente.
        js_extract = f"""() => {{
            const elements = Array.from(document.querySelectorAll('*'));
            const target = elements.reverse().find(el => el.textContent.includes("{label}") && el.children.length === 0);
            if (target) {{
                if (target.nextElementSibling) return target.nextElementSibling.textContent.trim();
                if (target.parentElement && target.parentElement.nextElementSibling) return target.parentElement.nextElementSibling.textContent.trim();
            }}
            return 'Datos no encontrados';
        }}"""
        return await page.evaluate(js_extract)
    except:
        return 'Datos no encontrados'

async def process_single_case(context, case_no):
    """Realiza la búsqueda de un caso y extrae sus datos usando My Case."""
    base_page = await context.new_page()
    try:
        # Se debe hacer la búsqueda real para que DJI nos asigne la URL correcta según el Tipo de Caso
        await base_page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase", wait_until="commit")
        await base_page.wait_for_selector("input#keyword", timeout=15000)
        
        await base_page.fill("input#keyword", str(case_no))
        await base_page.click("input.btn.btn-primary:not(#printBtn)")
        await base_page.wait_for_timeout(2000)
        
        link_selector = f"a:has-text('{case_no}')"
        try:
            # Obtener el atributo href real generado por DJI para este caso
            href = await base_page.get_attribute(link_selector, "href", timeout=5000)
            if not href:
                return case_no, "Caso no encontrado en tabla", "Caso no encontrado en tabla"
                
            url_destino = f"https://dealersystem-abroad.dji.com{href}" if href.startswith("/") else href
            # Navegar a la URL correcta generada por su plataforma
            await base_page.goto(url_destino, wait_until="domcontentloaded", timeout=20000)
        except TimeoutError:
            return case_no, "No listado en búsqueda", "No listado en búsqueda"

        await base_page.wait_for_timeout(2000) # Espera a que pinte el DOM

        created_date = await extract_field(base_page, "Created Date")
        dealer_contact = await extract_field(base_page, "Dealer Contact Person")
        
        return case_no, created_date, dealer_contact
        
    except Exception as e:
        print(f"Error procesando {case_no}: {e}")
        return case_no, "Error Técnico", "Error Técnico"
    finally:
        await base_page.close()

async def scrape_casos_batch(input_file="casos_procesados.xlsx", output_file="casos_finalizados.xlsx"):
    start_time = time.time()
    
    print(f"Iniciando Optimizacion por Búsqueda Concurrente ({MAX_CONCURRENT_PAGES} a la vez). Leyendo '{input_file}'...")
    if not os.path.exists(input_file):
        print("Error: archivo no existe.")
        return

    try:
        df = pd.read_excel(input_file)
    except PermissionError:
        print("Error: Cierra el archivo en Excel.")
        return
        
    casos = df['codigo de caso'].dropna().astype(str).tolist()
    
    # === PARAMETRO DE PRUEBA: Solo procesaremos las primeras 5 por ahora ===
    casos_a_procesar = casos[:5]
    print(f"Se procesarán los PRIMEROS {len(casos_a_procesar)} casos para la prueba exigida.")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        login_page = await context.new_page()
        
        print(">> Inicia sesión. Una vez dentro, entra al menú 'My Case'. Tienes 2 minutos.")
        try:
            await login_page.goto("https://dealersystem-abroad.dji.com/en/")
        except: pass

        try:
            await login_page.wait_for_url("**/MyCase*", timeout=120000)
        except TimeoutError:
            print(">> Se acabó el tiempo.")
            await browser.close()
            return
            
        print(">> Empezando pruebas...")
        try:
            await login_page.click("text=Accept All", timeout=3000)
            await login_page.click("button:has-text('Close')", timeout=2000)
        except: pass
        await login_page.close()

        # Ejecutando las 5 primeras
        results = {}
        for i in range(0, len(casos_a_procesar), MAX_CONCURRENT_PAGES):
            chunk = casos_a_procesar[i:i + MAX_CONCURRENT_PAGES]
            tasks = [process_single_case(context, case) for case in chunk]
            chunk_results = await asyncio.gather(*tasks)
            
            for c_no, c_date, c_tech in chunk_results:
                results[c_no] = (c_date, c_tech)
                print(f" [{c_no}] -> Fecha: {c_date} | Técnico: {c_tech}")

        await browser.close()

    df['fecha'] = df.get('fecha', pd.Series(dtype=object)).astype(object)
    df['tecnico'] = df.get('tecnico', pd.Series(dtype=object)).astype(object)
    for filter_idx in df.index:
        case_val = str(df.at[filter_idx, 'codigo de caso']).strip()
        if case_val in results:
            df.at[filter_idx, 'fecha'] = results[case_val][0]
            df.at[filter_idx, 'tecnico'] = results[case_val][1]
            
    df.to_excel(output_file, index=False)
    print("\nPrueba de los 5 casos finalizada.")

if __name__ == "__main__":
    asyncio.run(scrape_casos_batch())
