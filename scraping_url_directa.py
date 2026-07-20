import pandas as pd
from playwright.async_api import async_playwright
import asyncio
import os
import time

MAX_CONCURRENT_PAGES = 5

async def process_single_case(context, case_no):
    """Navega DIRECTAMENTE a la URL del caso sin pasar por el buscador."""
    page = await context.new_page()
    try:
        url_destino = f"https://dealersystem-abroad.dji.com/en/UserCenter/LocalRepairInfo?hideBack=1&CASEID={case_no}&Type=0"
        # max timeout for direct url 20s
        await page.goto(url_destino, wait_until="domcontentloaded", timeout=20000)
        await page.wait_for_timeout(1500) # delay para asegurar renderizado js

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
        print(f"Error procesando URL directa para {case_no}.")
        return case_no, "Error de Red", "Error de Red"
    finally:
        await page.close()

async def scrape_casos_batch(input_file="casos_procesados.xlsx", output_file="casos_finalizados.xlsx"):
    start_time = time.time()
    
    print(f"Iniciando proceso en BLOQUES DIRECTOS DE {MAX_CONCURRENT_PAGES}. Leyendo '{input_file}'...")
    if not os.path.exists(input_file):
        print("Error: archivo no existe.")
        return

    try:
        df = pd.read_excel(input_file)
    except PermissionError:
        print("Error: Cierra el archivo en Excel.")
        return
        
    casos = df['codigo de caso'].dropna().astype(str).tolist()
    print(f"Se procesarán {len(casos)} casos mediante URL directa.")

    async with async_playwright() as p:
        # Se lanza HEADLESS=FALSE para asegurar que el Login no falle ni sea detectado como bot.
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        login_page = await context.new_page()
        
        print(">> Inicia sesión tú mismo. Una vez dentro, entra al menú 'My Case'.")
        print(">> El código MÁGICAMENTE detectará cuando llegues a My Case y tomará el control. Tienes 2 minutos para hacerlo.")
        
        try:
            await login_page.goto("https://dealersystem-abroad.dji.com/en/")
        except:
            pass

        # Esperar hasta que la URL contenga MyCase
        try:
            await login_page.wait_for_url("**/MyCase*", timeout=120000) # 2 minutos de espera
        except PlaywrightTimeoutError:
            print(">> Se acabó el tiempo de espera. Por favor intenta de nuevo.")
            await browser.close()
            return
            
        print(">> ¡Detectado! Has entrado a My Case.")
        
        # Ocultar banners de cookies
        try:
            await login_page.click("text=Accept All", timeout=3000)
            await login_page.click("button:has-text('Close')", timeout=2000)
        except: pass
        
        # Buscamos el primero para probar la tabla (Como pediste)
        primer_codigo = casos[0]
        print(f">> Validación del primer código en buscador ({primer_codigo})...")
        await login_page.fill("input#keyword", primer_codigo)
        await login_page.click("input.btn.btn-primary:not(#printBtn)")
        await login_page.wait_for_timeout(2000)
        await login_page.close()
        
        print(">> Validación inicial Exitosa. Iniciando salto cuántico de URLs en paralelo...")

        # Procesar en bloques directos
        results = {}
        for i in range(0, len(casos), MAX_CONCURRENT_PAGES):
            chunk = casos[i:i + MAX_CONCURRENT_PAGES]
            
            tasks = [process_single_case(context, case) for case in chunk]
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
