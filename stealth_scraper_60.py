import pandas as pd
from playwright.sync_api import sync_playwright
from playwright_stealth import stealth
import time
import os
import sys
import codecs

def run_60():
    if hasattr(sys.stdout, 'detach'):
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
        
    df = pd.read_excel("casos_procesados.xlsx")
    df['fecha'] = pd.Series([""] * len(df), dtype=object)
    df['tecnico'] = pd.Series([""] * len(df), dtype=object)
    
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--start-maximized',
            ]
        )
        context = browser.new_context(no_viewport=True)
        page = context.new_page()
        
        # Inyectar variables que ocultan Playwright de DJI y Cloudflare
        stealth(page)

        print("[BOT] Conectando al sistema DJI...", flush=True)
        page.goto("https://dealersystem-abroad.dji.com/en/")
        page.wait_for_load_state("networkidle")
        
        try:
            page.locator("text=Accept All").click(timeout=1000)
            page.locator("button:has-text('Close')").click(timeout=1000)
        except: pass

        try:
            print("[BOT] Inyectando credenciales...", flush=True)
            page.wait_for_selector("#form-basic_UserName", timeout=20000)
            page.locator("#form-basic_UserName").fill("QTC-agras")
            page.locator("#form-basic_PassWord").fill("QTCagras2026@.")
            page.locator("#form-basic_PassWord").press("Enter")
            try:
                page.locator(".dui-btn-primary").first.click(timeout=2000)
            except: pass
        except Exception as e:
            print(f"[BOT] Falló formulario de login: {e}", flush=True)

        try:
            page.wait_for_url("**/MyCase*", timeout=15000)
            print("[BOT] Login autorizado por DJI. Iniciando extracción...", flush=True)
        except:
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
            page.wait_for_timeout(3000)
            if page.locator("input#keyword").count() == 0:
                print(">> [FATAL] DJI DENY LOGIN. EL SISTEMA DETECTÓ AUTOMATIZACIÓN INCLUSO CON STEALTH.", flush=True)
                browser.close()
                return

        success = 0
        for index, row in df.iterrows():
            case_no = str(row['codigo de caso']).strip()
            if not case_no or case_no.lower() == 'nan': continue
            
            created_date = "Datos no encontrados"
            dealer = "tecnico no encontrado"
            
            try:
                page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase")
                page.wait_for_selector("input#keyword", timeout=12000)
                
                # Buscar caso
                page.locator("input#keyword").fill(case_no)
                page.evaluate("document.querySelector('input.btn.btn-primary:not(#printBtn)').click()")
                
                row_sel = f"tr:has-text('{case_no}')"
                page.wait_for_selector(row_sel, timeout=10000)
                tr_row = page.locator(row_sel).first
                
                if tr_row.count() > 0:
                    created_date = tr_row.locator("td").nth(5).inner_text().strip()
                    
                    # Ver el Tecnico en modal Print
                    href = tr_row.locator("a").first.get_attribute("href")
                    if href:
                        with context.expect_page() as px:
                            tr_row.locator("a").first.click()
                        details = px.value
                        details.wait_for_load_state("domcontentloaded")
                        details.wait_for_timeout(500)
                        
                        try:
                            # Hacer click native con locator expect para abrir modal modal
                            btn = details.locator("button:has-text('Print'), a:has-text('Print'), [onclick*='Print']").first
                            if btn.count() > 0:
                                with details.expect_popup(timeout=5000) as pinfo:
                                    btn.click()
                                pop = pinfo.value
                                pop.wait_for_load_state("domcontentloaded")
                                pop.wait_for_timeout(1000)
                                val = pop.evaluate("() => { let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes('Dealer Contact Person') && el.children.length===0); return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null; }")
                                if val: dealer = val.strip()
                                pop.close()
                        except: pass
                        
                        if dealer == "tecnico no encontrado":
                            try:
                                val = details.evaluate("() => { let d = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes('Dealer Contact Person') && el.children.length===0); return d ? (d.nextElementSibling ? d.nextElementSibling.textContent.trim() : (d.parentElement.nextElementSibling ? d.parentElement.nextElementSibling.textContent.trim() : null)) : null; }")
                                if val: dealer = val.strip()
                            except: pass
                            
                        details.close()
                
                df.at[index, 'fecha'] = created_date
                df.at[index, 'tecnico'] = dealer
                
                if "Datos no encontrados" not in created_date: success += 1
                print(f"[{index+1}/60] OK -> F: {created_date} | T: {dealer}", flush=True)
                
            except Exception as e:
                df.at[index, 'fecha'] = "Datos no encontrados"
                df.at[index, 'tecnico'] = "tecnico no encontrado"
                print(f"[{index+1}/60] ERROR -> {case_no}", flush=True)

        df.to_excel("casos_finalizados.xlsx", index=False)
        print(f"\nCOMPLETADO. {success} de 60 casos extraidos correctamente.", flush=True)
        browser.close()

if __name__ == '__main__':
    run_60()
