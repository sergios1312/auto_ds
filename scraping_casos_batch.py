import pandas as pd
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError
import asyncio
import os
import time

MAX_CONCURRENT_PAGES = 5  # Cantidad de casos procesados en paralelo

async def process_single_case(context, case_no):
    """Procesa un caso único de principio a fin de forma aislada."""
    page = await context.new_page()
    try:
        # Navegamos a My Case
        await page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase", wait_until="commit")
        await page.wait_for_selector("input#keyword", timeout=10000)
        
        # Buscar el caso
        await page.fill("input#keyword", str(case_no))
        await page.click("input.btn.btn-primary:not(#printBtn)")
        await page.wait_for_timeout(2000) # Dar tiempo a refrescar tabla
        
        link_selector = f"a:has-text('{case_no}')"
        try:
            # En vez de abrir nueva pestaña, forzamos que abra en la misma (si el dom lo permite) o capturamos la url
            # En DJI las url tienen un CASEID, extraemos ese href y navegamos directo allí
            href = await page.get_attribute(link_selector, "href", timeout=5000)
            if href:
                url_destino = f"https://dealersystem-abroad.dji.com{href}" if href.startswith("/") else href
                await page.goto(url_destino)
            else:
                # Fallback: dar clic y atrapar nueva pagina no es ideal en paralelo asincrono si no es necesario,
                # pero si no hay de otra...
                async with context.expect_page() as new_page_info:
                    await page.click(link_selector)
                new_page = await new_page_info.value
                await page.close()
                page = new_page
        except PlaywrightTimeoutError:
            return case_no, "Datos no encontrados", "Datos no encontrados"

        await page.wait_for_load_state("domcontentloaded")
        await page.wait_for_timeout(1000)

        js_extract = """(label) => {
            const elements = Array.from(document.querySelectorAll('*'));
            const target = elements.find(el => el.textContent.trim() === label && el.children.length === 0);
            if (target) {
                return target.nextElementSibling ? target.nextElementSibling.textContent.trim() : 
                       target.parentElement.nextElementSibling ? target.parentElement.nextElementSibling.textContent.trim() : 'Datos no encontrados';
            }
            return 'Datos no encontrados';
        }"""
        
        created_date = await page.evaluate(js_extract, "Created Date")
        dealer_contact = await page.evaluate(js_extract, "Dealer Contact Person")
        
        return case_no, created_date, dealer_contact
        
    except Exception as e:
        print(f"Error en {case_no}: {e}")
        return case_no, "Error", "Error"
    finally:
        await page.close()

async def scrape_casos_batch(input_file="casos_procesados.xlsx", output_file="casos_finalizados.xlsx"):
    start_time = time.time()
    
    print(f"Iniciando proceso en BLOQUES DE {MAX_CONCURRENT_PAGES}. Leyendo '{input_file}'...")
    if not os.path.exists(input_file):
        print(f"Error: '{input_file}' no existe.")
        return

    try:
        df = pd.read_excel(input_file)
    except PermissionError:
        print(f"Error: Cierra el archivo '{input_file}' en Excel.")
        return
        
    casos = df['codigo de caso'].dropna().astype(str).tolist()
    print(f"Se procesarán {len(casos)} casos.")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True) # Headless para velocidad extrema
        context = await browser.new_context()
        
        # Iniciar Sesión (solo se hace una vez)
        login_page = await context.new_page()
        await login_page.goto("https://dealersystem-abroad.dji.com/en/")
        try:
            await login_page.fill("input[name*='email'], input[name*='account'], input[type='text']", "QTC-agras", timeout=5000)
            await login_page.fill("input[name*='password'], input[type='password']", "QTCagras2026@.")
            await login_page.click("button[type='submit'], input[type='submit'], .login-btn")
        except:
            print("No se encontró form automático. Logueado?")
        await login_page.wait_for_timeout(4000)
        await login_page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
        try:
            await login_page.click("text=Accept All", timeout=3000)
            await login_page.click("button:has-text('Close')", timeout=1000)
        except: pass
        await login_page.close()
        
        # Procesar en bloques (chunks)
        results = {}
        for i in range(0, len(casos), MAX_CONCURRENT_PAGES):
            chunk = casos[i:i + MAX_CONCURRENT_PAGES]
            print(f"Procesando bloque de casos: {chunk}")
            
            # Crear tareas en paralelo
            tasks = [process_single_case(context, case) for case in chunk]
            
            # Ejecutar todas las tareas del bloque al mismo tiempo
            chunk_results = await asyncio.gather(*tasks)
            
            for c_no, c_date, c_tech in chunk_results:
                results[c_no] = (c_date, c_tech)
                print(f" -> {c_no} -> Fecha: {c_date} | Técnico: {c_tech}")

        await browser.close()

    # Guardar en dataframe
    df['fecha'] = df.get('fecha', pd.Series(dtype=object)).astype(object)
    df['tecnico'] = df.get('tecnico', pd.Series(dtype=object)).astype(object)
    for filter_idx in df.index:
        case_val = str(df.at[filter_idx, 'codigo de caso']).strip()
        if case_val in results:
            df.at[filter_idx, 'fecha'] = results[case_val][0]
            df.at[filter_idx, 'tecnico'] = results[case_val][1]
            
    try:
        df.to_excel(output_file, index=False)
        end_time = time.time()
        mins, secs = divmod(end_time - start_time, 60)
        print(f"\n=======================================================")
        print(f"¡PROCESO FINALIZADO CON ÉXITO!")
        print(f"Exportado a: {output_file}")
        print(f"Tiempo Total: {int(mins)} minutos y {int(secs)} segundos")
        print(f"=======================================================")
    except PermissionError:
        print("\nEl archivo Excel destino está abierto. Ciérralo para guardar.")

if __name__ == "__main__":
    asyncio.run(scrape_casos_batch())
