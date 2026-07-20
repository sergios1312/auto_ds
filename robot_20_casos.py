import asyncio
import pandas as pd
from playwright.async_api import async_playwright
import sys
import codecs
import os

# =====================================================================
# ROBOT 20 CASOS - CAMPOS ESPECÍFICOS - LOTES DE 5 PESTAÑAS
# =====================================================================

SESSION_DIR  = os.path.abspath("dji_user_data")
INPUT_FILE   = "casos_1.xlsx"
OUTPUT_FILE  = "casos_20_finalizados.xlsx"
MAX_CASOS    = 20
BATCH_SIZE   = 5

# Campos exactos que queremos extraer (en orden)
CAMPOS = [
    "Damage Assessment & Repair Order",
    "Case Type",
    "Case Title",
    "Product",
    "Craft/Camera SN",
    "Receipt Date Of The Defective Items",
    "Tracking Number",
    "Customer Name",
    "Telephone",
    "Customer Email",
    "Use Of Data Analysis To Determine Liability",
    "Case Description",
    "Created Date",
    "Dealer Contact Person",
    "Dealer Email",
    "Dealer Telephone",
    "Status",
]

# ---------------------------------------------------------------
# JS: Busca un label específico y retorna su valor adyacente.
# Intenta coincidencia exacta, luego parcial, busca en tabla,
# hermanos y padres.
# ---------------------------------------------------------------
JS_EXTRACT_FIELD = """
(label) => {
    // 1. Coincidencia exacta en cualquier nodo hoja
    let nodes = Array.from(document.querySelectorAll('*'));
    let target = nodes.find(el =>
        el.children.length === 0 &&
        el.innerText &&
        el.innerText.trim().replace(/:$/, '').trim() === label
    );
    if (target) {
        // Hermano siguiente
        if (target.nextElementSibling && target.nextElementSibling.innerText)
            return target.nextElementSibling.innerText.trim();
        // Padre siguiente
        if (target.parentElement && target.parentElement.nextElementSibling &&
            target.parentElement.nextElementSibling.innerText)
            return target.parentElement.nextElementSibling.innerText.trim();
        // Td siguiente en la misma fila
        let td = target.closest('td');
        if (td && td.nextElementSibling)
            return td.nextElementSibling.innerText.trim();
    }

    // 2. Coincidencia parcial (por si el label tiene espacios extras o caracteres raros)
    target = nodes.find(el =>
        el.children.length === 0 &&
        el.innerText &&
        el.innerText.trim().includes(label) &&
        el.innerText.trim().length < label.length + 30
    );
    if (target) {
        if (target.nextElementSibling && target.nextElementSibling.innerText)
            return target.nextElementSibling.innerText.trim();
        if (target.parentElement && target.parentElement.nextElementSibling &&
            target.parentElement.nextElementSibling.innerText)
            return target.parentElement.nextElementSibling.innerText.trim();
        let td = target.closest('td');
        if (td && td.nextElementSibling)
            return td.nextElementSibling.innerText.trim();
    }

    // 3. Buscar en tabla: <td>label</td><td>value</td>
    let tds = Array.from(document.querySelectorAll('td'));
    let tdTarget = tds.find(td => td.innerText && td.innerText.trim().replace(/:$/, '').trim() === label);
    if (tdTarget && tdTarget.nextElementSibling)
        return tdTarget.nextElementSibling.innerText.trim();

    return null;
}
"""

# JS para extraer Status de forma especial (puede estar en badge/tag)
JS_EXTRACT_STATUS = """
() => {
    // Buscar badge/tag de status
    let statusEl = document.querySelector('.status, .case-status, [class*="status"], [class*="Status"]');
    if (statusEl && statusEl.innerText) return statusEl.innerText.trim();

    // Buscar el label "Status" y su valor
    let nodes = Array.from(document.querySelectorAll('*'));
    let target = nodes.find(el =>
        el.children.length === 0 &&
        el.innerText &&
        el.innerText.trim().replace(/:$/, '').trim() === 'Status'
    );
    if (target) {
        if (target.nextElementSibling) return target.nextElementSibling.innerText.trim();
        if (target.parentElement && target.parentElement.nextElementSibling)
            return target.parentElement.nextElementSibling.innerText.trim();
    }
    return null;
}
"""

def utf8_log():
    if hasattr(sys.stdout, 'detach'):
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())


async def extraer_campos_pagina(page, case_no):
    """Extrae los campos definidos en CAMPOS de la página actual."""
    datos = {"Casos": case_no}

    for campo in CAMPOS:
        try:
            if campo == "Status":
                val = await page.evaluate(JS_EXTRACT_STATUS)
            else:
                val = await page.evaluate(JS_EXTRACT_FIELD, campo)
            datos[campo] = val if val else "No encontrado"
        except:
            datos[campo] = "Error"

    return datos


async def procesar_caso_url_directa(context, case_no):
    """Navega directamente al detalle del caso vía URL (sin usar el buscador)."""
    page = await context.new_page()
    datos = {"Casos": case_no}
    try:
        url = (
            f"https://dealersystem-abroad.dji.com/en/UserCenter/LocalRepairInfo"
            f"?hideBack=1&CASEID={case_no}&Type=0"
        )
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2500)

        datos = await extraer_campos_pagina(page, case_no)

        # Intentar enriquecer con el modal de Print
        try:
            btn = page.locator(
                "button:has-text('Print'), a:has-text('Print'), [onclick*='Print']"
            ).first
            if await btn.count() > 0:
                async with page.expect_popup(timeout=5000) as popup_info:
                    await btn.click()
                popup = await popup_info.value
                await popup.wait_for_load_state("domcontentloaded")
                await popup.wait_for_timeout(1500)

                for campo in CAMPOS:
                    if datos.get(campo) in (None, "No encontrado", "Error"):
                        try:
                            if campo == "Status":
                                val = await popup.evaluate(JS_EXTRACT_STATUS)
                            else:
                                val = await popup.evaluate(JS_EXTRACT_FIELD, campo)
                            if val:
                                datos[campo] = val
                        except:
                            pass
                await popup.close()
        except:
            pass

    except Exception as e:
        print(f"  [ERROR] {case_no}: {e}", flush=True)
        for campo in CAMPOS:
            datos.setdefault(campo, "Error de red")
    finally:
        await page.close()

    return datos


async def main():
    utf8_log()

    if not os.path.exists(INPUT_FILE):
        print(f"ERROR: No se encontró {INPUT_FILE}")
        return

    df_full = pd.read_excel(INPUT_FILE)
    casos = df_full['Casos'].dropna().astype(str).tolist()[:MAX_CASOS]
    total = len(casos)

    print("\n" + "="*60)
    print(f"  ROBOT 20 CASOS | LOTES DE {BATCH_SIZE} | CAMPOS ESPECÍFICOS")
    print("="*60)
    print(f"  Casos: {total} | Sesión: {SESSION_DIR}")
    print("="*60)

    os.makedirs(SESSION_DIR, exist_ok=True)

    resultados = []

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            SESSION_DIR,
            headless=False,
            args=["--start-maximized"],
            no_viewport=True,
        )

        # Usar la primera página disponible o crear una nueva
        page = context.pages[0] if context.pages else await context.new_page()

        # Intentar ir directamente a MyCase (si hay sesión guardada entra solo)
        try:
            await page.goto(
                "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase",
                wait_until="domcontentloaded",
                timeout=60000,
            )
        except Exception:
            await page.goto("https://dealersystem-abroad.dji.com/en/", timeout=60000)

        # Si no llegó a MyCase → esperar login manual
        if "MyCase" not in page.url:
            print("\n⏳ Inicia sesión en la ventana del navegador.")
            print("⏳ Navega a 'My Case' y el robot tomará el control.")
            try:
                await page.wait_for_url("**/MyCase*", timeout=300000)
            except:
                print("❌ Tiempo agotado. Vuelve a ejecutar.")
                await context.close()
                return

        print("\n✅ Sesión activa. Validando con el primer caso...")

        # Cerrar banners de cookies
        try:
            await page.locator("text=Accept All").click(timeout=1000)
            await page.locator("button:has-text('Close')").click(timeout=1000)
        except:
            pass

        # ---- PRIMER CASO: usar el buscador para validar sesión ----
        primer_caso = casos[0]
        try:
            await page.wait_for_selector("input#keyword", timeout=10000)
            await page.fill("input#keyword", primer_caso)
            await page.evaluate(
                "document.querySelector('input.btn.btn-primary:not(#printBtn)').click()"
            )
            await page.wait_for_selector(f"tr:has-text('{primer_caso}')", timeout=10000)
            print(f"  ✅ Búsqueda del primer caso correcta: {primer_caso}")
        except Exception as e:
            print(f"  ⚠️  Error validando primer caso: {e}")

        await page.close()  # Cerrar la pestaña del buscador

        print(f"\n🚀 Iniciando extracción en lotes de {BATCH_SIZE}...\n")

        # ---- TODOS LOS CASOS: URL directa en lotes de 5 ----
        for lote_i in range(0, total, BATCH_SIZE):
            lote = casos[lote_i: lote_i + BATCH_SIZE]
            print(f"[Lote {lote_i//BATCH_SIZE + 1}] Procesando: {lote}", flush=True)

            tareas = [procesar_caso_url_directa(context, c) for c in lote]
            lote_resultados = await asyncio.gather(*tareas)

            for datos in lote_resultados:
                resultados.append(datos)
                encontrados = sum(
                    1 for k, v in datos.items()
                    if k != "Casos" and v not in ("No encontrado", "Error", "Error de red", None)
                )
                print(
                    f"  [{resultados.index(datos)+1}/{total}] {datos['Casos']} "
                    f"→ {encontrados}/{len(CAMPOS)} campos",
                    flush=True,
                )

        await context.close()

    # ---- Exportar a Excel ----
    col_order = ["Casos"] + CAMPOS
    df_out = pd.DataFrame(resultados)
    # Asegurar que todas las columnas estén presentes aunque no se hayan encontrado
    for col in col_order:
        if col not in df_out.columns:
            df_out[col] = "No encontrado"
    df_out = df_out[col_order]

    try:
        df_out.to_excel(OUTPUT_FILE, index=False)
        print(f"\n{'='*60}")
        print(f"✅ EXTRACCIÓN FINALIZADA")
        print(f"   Casos procesados : {len(df_out)}")
        print(f"   Columnas         : {len(df_out.columns)}")
        print(f"   Archivo guardado : {OUTPUT_FILE}")
        print(f"{'='*60}")
    except PermissionError:
        backup = OUTPUT_FILE.replace(".xlsx", ".csv")
        df_out.to_csv(backup, index=False)
        print(f"ERROR: Cierra '{OUTPUT_FILE}' en Excel. Respaldo guardado: {backup}")


if __name__ == "__main__":
    asyncio.run(main())
