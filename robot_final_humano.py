import pandas as pd
from playwright.sync_api import sync_playwright
import sys
import codecs
import os

def extraer_60_super_rapido():
    # Para ver logs inmediatos en Windows
    if hasattr(sys.stdout, 'detach'):
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
        
    input_file = "casos_1.xlsx"
    output_file = "casos_1_finalizados.xlsx"
    
    if not os.path.exists(input_file):
        print(f"ERROR: {input_file} no encontrado.")
        return

    df = pd.read_excel(input_file)
    df['fecha'] = pd.Series([""] * len(df), dtype=object)
    df['tecnico'] = pd.Series([""] * len(df), dtype=object)
    df['serie'] = pd.Series([""] * len(df), dtype=object)
    df['modelo'] = pd.Series([""] * len(df), dtype=object)
    df['cliente'] = pd.Series([""] * len(df), dtype=object)
    
    print("\n" + "="*50)
    print(" INICIALIZANDO ROBOT EXTRACTOR (MODO ASISTIDO)")
    print("="*50)
    print("El sistema DJI ha activado estrictos bloqueos de captcha invisibles para bots.")
    print("Para no perder tiempo, tú harás el logueo, y yo haré el trabajo pesado de los 60 casos a súper velocidad.")
    
    with sync_playwright() as p:
        # headless=False para que puedas loguearte sin problema
        browser = p.chromium.launch(headless=False, args=['--start-maximized'])
        context = browser.new_context(no_viewport=True)
        page = context.new_page()

        page.goto("https://dealersystem-abroad.dji.com/en/", timeout=90000)
        
        print("\n⏳ [1] Por favor, ingresa tus credenciales y haz clic en Iniciar Sesión en la ventana del navegador.")
        print("⏳ [2] Navega al menú de 'My Case'.")
        print("⏳ [3] El programa detectará mágicamente tu llegada y tomará el control total.")
        
        # Esperar hasta que el usuario llegue a MyCase! (Tiempo generoso de 5 minutos)
        try:
            page.wait_for_url("**/MyCase*", timeout=300000) # 5 minutos para que el usuario navegue sin presion
        except:
            print("❌ Se acabó el tiempo de espera. Vuelve a ejecutar el script.")
            browser.close()
            return
            
        print("\n✅ ¡Llegada a My Case detectada! Tomando el control...")
        
        # Quitar cookies
        try:
            page.locator("text=Accept All").click(timeout=1000)
            page.locator("button:has-text('Close')").click(timeout=1000)
        except: pass
        
        casos_exitosos = 0
        total = len(df)
        
        for index, row in df.iterrows():
            case_no = str(row['Casos']).strip()
            if not case_no or case_no.lower() == 'nan': continue
            
            created_date = "Datos no encontrados"
            dealer = "tecnico no encontrado" 
            serie = "Datos no encontrados"
            modelo = "Datos no encontrados"
            cliente = "Datos no encontrados"
            
            try:
                # Regresar a tabla base (garantiza limpieza)
                if "MyCase" not in page.url or "CASEID" in page.url:
                    page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase", wait_until="domcontentloaded")
                
                # Búsqueda rapida
                page.wait_for_selector("input#keyword", timeout=8000)
                page.fill("input#keyword", case_no)
                page.evaluate("document.querySelector('input.btn.btn-primary:not(#printBtn)').click()")
                
                # Esperar que pinte el resultado
                row_sel = f"tr:has-text('{case_no}')"
                page.wait_for_selector(row_sel, timeout=6000)
                tr_row = page.locator(row_sel).first
                
                # Sacar fecha, modelo y S/N de la tabla velozmente
                if tr_row.count() > 0:
                    tds = tr_row.locator("td")
                    created_date = tds.nth(5).inner_text().strip()
                    modelo = tds.nth(2).inner_text().strip()
                    serie = tds.nth(3).inner_text().strip()
                    
                    # Buscar el tecnico y cliente navegando al detalle
                    href = tr_row.locator("a").first.get_attribute("href")
                    if href:
                        with context.expect_page() as p_info:
                            tr_row.locator("a").first.click()
                        details = p_info.value
                        details.wait_for_load_state("domcontentloaded")
                        
                        # Extraer datos en el detalle
                        # Busca el label y su valor siguiente en el arbol DOM
                        js_extract = """(label) => {
                            let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes(label) && el.children.length===0);
                            return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null;
                        }"""
                        
                        tecnico_temp = details.evaluate(js_extract, "Dealer Contact Person")
                        if tecnico_temp: dealer = tecnico_temp
                        
                        cliente_temp = details.evaluate(js_extract, "Contact Name")
                        if cliente_temp: cliente = cliente_temp
                        
                        # Fallback al Modal Print si algo no apareció
                        if dealer == "tecnico no encontrado" or cliente == "Datos no encontrados":
                            try:
                                btn = details.locator("button:has-text('Print'), a:has-text('Print'), [onclick*='Print']").first
                                if btn.count() > 0:
                                    with details.expect_popup(timeout=3000) as modal_info:
                                        btn.click()
                                    modal = modal_info.value
                                    modal.wait_for_load_state("domcontentloaded")
                                    modal.wait_for_timeout(500)
                                    
                                    if dealer == "tecnico no encontrado":
                                        val = modal.evaluate(js_extract, "Dealer Contact Person")
                                        if val: dealer = val
                                    if cliente == "Datos no encontrados":
                                        val = modal.evaluate(js_extract, "Contact Name")
                                        if val: cliente = val
                                        
                                    modal.close()
                            except: pass
                            
                        details.close()
                
                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer
                df.at[index, 'serie'] = serie
                df.at[index, 'modelo'] = modelo
                df.at[index, 'cliente'] = cliente
                
                print(f"[{index+1}/{total}] OK -> {case_no}", flush=True)
                if "Datos no encontrados" not in created_date: casos_exitosos += 1
                
            except Exception as e:
                df.at[index, 'fecha'] = "Datos no encontrados"
                df.at[index, 'tecnico'] = "tecnico no encontrado"
                df.at[index, 'serie'] = "Datos no encontrados"
                df.at[index, 'modelo'] = "Datos no encontrados"
                df.at[index, 'cliente'] = "Datos no encontrados"
                print(f"[{index+1}/{total}] NO ENCONTRADO -> {case_no}", flush=True)

        print("\nGuardando archivo Excel...")
        try:
            df.to_excel(output_file, index=False)
            print(f"¡EXTRACCIÓN FINALIZADA! Se obtuvieron {casos_exitosos} registros exitosos de {total}.")
            print(f"El archivo está guardado en: {output_file}")
        except PermissionError:
            print(f"ERROR: No se pudo guardar porque {output_file} está abierto en Excel. Ciérralo y los datos se perderán.")
            df.to_csv("backup_casos.csv", index=False)
            print("Tranquilo, creé un respaldo como backup_casos.csv.")
            
        browser.close()

if __name__ == '__main__':
    extraer_60_super_rapido()
