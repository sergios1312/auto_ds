import asyncio
import pandas as pd
from playwright.async_api import async_playwright
import sys
import codecs
import os
import time

# =====================================================================
# ROBOT FINAL v4 - URL DIRECTA AL PRINT - SIN POPUPS
# Navega directamente a la página de impresión de cada caso.
# URL: /Print/PrintRepairOrder?caseNo={CASEID}
# Sin popups = sin crashes. Lotes de 5 tabs simultáneas.
# =====================================================================

SESSION_DIR  = os.path.abspath("dji_user_data")
INPUT_FILE   = "casos_1.xlsx"
OUTPUT_FILE  = "casos_1_finalizados.xlsx"
BATCH_SIZE   = 5
SAVE_EVERY   = 25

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

JS_EXTRACT_FIELD = """
(label) => {
    const nodes = Array.from(document.querySelectorAll('*'));

    // 1. Coincidencia exacta en nodo hoja
    let t = nodes.find(el =>
        el.children.length === 0 &&
        el.innerText &&
        el.innerText.trim().replace(/:$/, '').trim() === label
    );
    if (t) {
        if (t.nextElementSibling && t.nextElementSibling.innerText)
            return t.nextElementSibling.innerText.trim();
        if (t.parentElement && t.parentElement.nextElementSibling &&
            t.parentElement.nextElementSibling.innerText)
            return t.parentElement.nextElementSibling.innerText.trim();
        const td = t.closest('td');
        if (td && td.nextElementSibling)
            return td.nextElementSibling.innerText.trim();
    }

    // 2. Coincidencia parcial
    t = nodes.find(el =>
        el.children.length === 0 &&
        el.innerText &&
        el.innerText.trim().includes(label) &&
        el.innerText.trim().length < label.length + 30
    );
    if (t) {
        if (t.nextElementSibling && t.nextElementSibling.innerText)
            return t.nextElementSibling.innerText.trim();
        if (t.parentElement && t.parentElement.nextElementSibling &&
            t.parentElement.nextElementSibling.innerText)
            return t.parentElement.nextElementSibling.innerText.trim();
        const td = t.closest('td');
        if (td && td.nextElementSibling)
            return td.nextElementSibling.innerText.trim();
    }

    // 3. Buscar en tabla <td>label</td><td>valor</td>
    const tds = Array.from(document.querySelectorAll('td'));
    const tdT = tds.find(td =>
        td.innerText && td.innerText.trim().replace(/:$/, '').trim() === label
    );
    if (tdT && tdT.nextElementSibling)
        return tdT.nextElementSibling.innerText.trim();

    return null;
}
"""

JS_EXTRACT_STATUS = """
() => {
    const badge = document.querySelector(
        '.status, .case-status, [class*="status"], [class*="Status"]'
    );
    if (badge && badge.innerText) return badge.innerText.trim();

    const nodes = Array.from(document.querySelectorAll('*'));
    const t = nodes.find(el =>
        el.children.length === 0 &&
        el.innerText &&
        el.innerText.trim().replace(/:$/, '').trim() === 'Status'
    );
    if (t) {
        if (t.nextElementSibling) return t.nextElementSibling.innerText.trim();
        if (t.parentElement && t.parentElement.nextElementSibling)
            return t.parentElement.nextElementSibling.innerText.trim();
    }
    return null;
}
"""


def utf8_log():
    if hasattr(sys.stdout, 'detach'):
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())


def guardar_excel(resultados, filepath):
    col_order = ["Casos"] + CAMPOS
    df = pd.DataFrame(resultados)
    for col in col_order:
        if col not in df.columns:
            df[col] = "No encontrado"
    df[col_order].to_excel(filepath, index=False)


async def procesar_caso(context, case_no):
    """
    Navega DIRECTAMENTE a la página de Print del caso.
    URL: /Print/PrintRepairOrder?caseNo={case_no}
    Sin popups. Sin páginas intermedias. Una sola carga.
    """
    page = await context.new_page()
    datos = {"Casos": case_no}

    try:
        url = (
            f"https://dealersystem-abroad.dji.com/en/Print/PrintRepairOrder"
            f"?caseNo={case_no}"
        )
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2000)

        # Verificar que no redirigió a Login (sesión expirada)
        if "Login" in page.url or "login" in page.url.lower():
            print(f"  [SESIÓN] {case_no}: La sesión expiró, requiere re-login.", flush=True)
            for campo in CAMPOS:
                datos[campo] = "Sesion expirada"
            return datos

        # Extraer todos los campos
        for campo in CAMPOS:
            try:
                if campo == "Status":
                    val = await page.evaluate(JS_EXTRACT_STATUS)
                else:
                    val = await page.evaluate(JS_EXTRACT_FIELD, campo)
                datos[campo] = val.strip() if val else "No encontrado"
            except:
                datos[campo] = "Error"

    except Exception as e:
        print(f"  [ERROR] {case_no}: {e}", flush=True)
        for campo in CAMPOS:
            datos.setdefault(campo, "Error de red")
    finally:
        try:
            await page.close()
        except:
            pass

    return datos


async def main():
    utf8_log()

    if not os.path.exists(INPUT_FILE):
        print(f"ERROR: No se encontró '{INPUT_FILE}'")
        return

    df_full = pd.read_excel(INPUT_FILE)
    casos = df_full['Casos'].dropna().astype(str).tolist()
    total = len(casos)
    n_lotes = (total + BATCH_SIZE - 1) // BATCH_SIZE

    print("\n" + "="*65)
    print(f"  ROBOT FINAL v4 | {total} CASOS | URL DIRECTA PRINT | {BATCH_SIZE} TABS")
    print("="*65)
    print(f"  Entrada  : {INPUT_FILE}")
    print(f"  Salida   : {OUTPUT_FILE}")
    print(f"  Sesión   : {SESSION_DIR}")
    print(f"  Lotes    : {n_lotes} de {BATCH_SIZE} tabs c/u")
    print("="*65)

    os.makedirs(SESSION_DIR, exist_ok=True)
    resultados = []
    inicio = time.time()

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            SESSION_DIR,
            headless=False,
            args=["--start-maximized"],
            no_viewport=True,
        )

        # Página inicial para login si es necesario
        page = context.pages[0] if context.pages else await context.new_page()

        try:
            await page.goto(
                "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase",
                wait_until="domcontentloaded",
                timeout=60000,
            )
        except Exception:
            try:
                await page.goto("https://dealersystem-abroad.dji.com/en/", timeout=60000)
            except:
                pass

        # Si la sesión expiró → esperar login manual
        if "MyCase" not in page.url:
            print("\n⏳ La sesión expiró. Por favor inicia sesión en el navegador.")
            print("⏳ Navega a 'My Case' — el robot tomará el control.")
            try:
                await page.wait_for_url("**/MyCase*", timeout=300000)
            except:
                print("❌ Tiempo agotado.")
                await context.close()
                return

        print("\n✅ Sesión activa.")

        # Cerrar banners
        try:
            await page.locator("text=Accept All").click(timeout=1000)
        except:
            pass
        try:
            await page.locator("button:has-text('Close')").click(timeout=1000)
        except:
            pass

        # Validar que el acceso al Print URL funciona con el primer caso
        primer_caso = casos[0]
        print(f"\n🔍 Validando acceso directo al Print con: {primer_caso}")
        test_page = await context.new_page()
        try:
            test_url = (
                f"https://dealersystem-abroad.dji.com/en/Print/PrintRepairOrder"
                f"?caseNo={primer_caso}"
            )
            await test_page.goto(test_url, wait_until="domcontentloaded", timeout=20000)
            await test_page.wait_for_timeout(1500)

            if "Login" in test_page.url or "login" in test_page.url.lower():
                print("  ❌ La URL de Print requiere re-autenticación especial.")
                await test_page.close()
                await context.close()
                return

            # Verificar que hay contenido útil
            contenido = await test_page.evaluate("() => document.body.innerText.length")
            print(f"  ✅ Acceso directo funciona. Contenido: {contenido} chars.")
            await test_page.close()
        except Exception as e:
            print(f"  ❌ Error en validación: {e}")
            await test_page.close()
            await context.close()
            return

        # Mantener esta pestaña en about:blank para que Chromium no se cierre
        # cuando todos los otros tabs (del lote) estén cerrados
        await page.goto("about:blank")
        print("  (Pestaña ancla mantenida para evitar cierre del navegador)")

        print(f"\n🚀 Iniciando extracción de {total} casos en lotes de {BATCH_SIZE}...\n")

        # ---- PROCESAMIENTO EN LOTES ----
        for lote_i in range(0, total, BATCH_SIZE):
            lote = casos[lote_i: lote_i + BATCH_SIZE]
            num_lote = lote_i // BATCH_SIZE + 1

            tareas = [procesar_caso(context, c) for c in lote]
            lote_resultados = await asyncio.gather(*tareas, return_exceptions=True)

            for item in lote_resultados:
                if isinstance(item, Exception):
                    print(f"  [EXCEPCION LOTE] {item}", flush=True)
                    resultados.append({"Casos": "Error", **{c: "Error" for c in CAMPOS}})
                    continue

                datos = item
                resultados.append(datos)
                procesados = len(resultados)
                encontrados = sum(
                    1 for k, v in datos.items()
                    if k != "Casos" and v not in ("No encontrado", "Error", "Error de red",
                                                   "Sesion expirada", None, "")
                )
                elapsed = time.time() - inicio
                avg = elapsed / procesados if procesados > 0 else 1
                restante = avg * (total - procesados)
                m, s = divmod(int(restante), 60)
                print(
                    f"  [{procesados:>3}/{total}] {datos['Casos']} "
                    f"→ {encontrados}/{len(CAMPOS)} campos | ~{m}m{s:02d}s rest.",
                    flush=True,
                )

            # Guardado parcial cada SAVE_EVERY casos
            if len(resultados) % SAVE_EVERY < BATCH_SIZE or len(resultados) >= total:
                try:
                    guardar_excel(resultados, OUTPUT_FILE)
                    print(
                        f"  💾 Guardado parcial: {len(resultados)}/{total} → '{OUTPUT_FILE}'",
                        flush=True,
                    )
                except Exception as e_save:
                    backup = f"backup_{len(resultados)}.csv"
                    pd.DataFrame(resultados).to_csv(backup, index=False)
                    print(f"  ⚠️  Excel bloqueado → respaldo '{backup}'", flush=True)

            print(f"[Lote {num_lote}/{n_lotes}] completado.", flush=True)

        # Cerrar la pestaña ancla y el contexto
        try:
            await page.close()
        except:
            pass
        await context.close()

    # Guardado final
    try:
        guardar_excel(resultados, OUTPUT_FILE)
        elapsed = int(time.time() - inicio)
        m, s = divmod(elapsed, 60)
        exitosos = sum(
            1 for r in resultados
            if any(
                v not in ("No encontrado", "Error de red", "Error",
                          "Sesion expirada", None, "")
                for k, v in r.items() if k != "Casos"
            )
        )
        print(f"\n{'='*65}")
        print(f"✅ EXTRACCIÓN FINALIZADA")
        print(f"   Casos procesados   : {len(resultados)}/{total}")
        print(f"   Con datos          : {exitosos}")
        print(f"   Sin datos/error    : {total - exitosos}")
        print(f"   Tiempo total       : {m}m {s}s")
        print(f"   Archivo guardado   : {OUTPUT_FILE}")
        print(f"{'='*65}")
    except PermissionError:
        backup = OUTPUT_FILE.replace(".xlsx", "_backup.csv")
        pd.DataFrame(resultados).to_csv(backup, index=False)
        print(f"ERROR: Cierra '{OUTPUT_FILE}' en Excel. Respaldo: {backup}")


if __name__ == "__main__":
    asyncio.run(main())
