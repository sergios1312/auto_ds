import pandas as pd
from playwright.sync_api import sync_playwright
import sys
import codecs
import os
import json

# =====================================================================
# ROBOT DE PRUEBA - 5 CASOS - EXTRACCIÓN TOTAL
# Extrae TODOS los datos visibles en el detalle del caso.
# Guarda la sesión para no repetir el login cada vez.
# =====================================================================

SESSION_DIR = os.path.abspath("dji_user_data")  # Carpeta de sesión persistente
INPUT_FILE  = "casos_1.xlsx"
OUTPUT_FILE = "casos_1_PRUEBA.xlsx"
MAX_CASOS   = 5  # Solo los primeros 5 para la prueba

# --------------------------------------------------------
# JS MAESTRO: Extrae TODOS los pares Etiqueta → Valor
# que encuentre en la página de forma dinámica.
# --------------------------------------------------------
JS_EXTRAE_TODO = """
() => {
    const data = {};

    // Estrategia 1: Buscar pares dentro de filas de tabla (tr > td / th)
    document.querySelectorAll('table tr').forEach(row => {
        const cells = row.querySelectorAll('td, th');
        for (let i = 0; i < cells.length - 1; i++) {
            const key   = cells[i].innerText.trim().replace(/:$/, '').trim();
            const value = cells[i + 1].innerText.trim();
            if (key && value && key.length < 80 && !key.includes('\\n')) {
                data[key] = value;
            }
        }
    });

    // Estrategia 2: Buscar pares en elementos hermanos (label / span / div)
    // Patrones típicos: <span class="label">X:</span> <span class="value">Y</span>
    document.querySelectorAll('*').forEach(el => {
        if (el.children.length === 0) {
            const text = el.innerText ? el.innerText.trim() : '';
            if (text.endsWith(':') && text.length < 80) {
                const key = text.slice(0, -1).trim();
                let value = null;

                if (el.nextElementSibling && el.nextElementSibling.children.length === 0) {
                    value = el.nextElementSibling.innerText.trim();
                } else if (el.parentElement && el.parentElement.nextElementSibling) {
                    value = el.parentElement.nextElementSibling.innerText.trim();
                }

                if (value && key && !data[key]) {
                    data[key] = value;
                }
            }
        }
    });

    // Estrategia 3: Buscar en listas de definición <dl> <dt> <dd>
    document.querySelectorAll('dl').forEach(dl => {
        const dts = dl.querySelectorAll('dt');
        const dds = dl.querySelectorAll('dd');
        dts.forEach((dt, i) => {
            const key = dt.innerText.trim().replace(/:$/, '');
            const val = dds[i] ? dds[i].innerText.trim() : '';
            if (key && val) data[key] = val;
        });
    });

    return data;
}
"""

def utf8_stdout():
    if hasattr(sys.stdout, 'detach'):
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

def extraer_caso_detalle(page, case_no, es_primero=False):
    """Extrae todos los datos del detalle del caso navegando directamente por URL."""
    datos = {}

    try:
        if es_primero:
            # El primer caso: buscar por el buscador para validar la sesión
            print(f"  [BÚSQUEDA] Validando sesión con el primer caso: {case_no}")
            page.wait_for_selector("input#keyword", timeout=15000)
            page.fill("input#keyword", case_no)
            page.evaluate("document.querySelector('input.btn.btn-primary:not(#printBtn)').click()")
            row_sel = f"tr:has-text('{case_no}')"
            page.wait_for_selector(row_sel, timeout=10000)
            tr_row = page.locator(row_sel).first

            # Extraer datos de la tabla principal (columnas visibles)
            if tr_row.count() > 0:
                tds = tr_row.locator("td")
                n = tds.count()
                for i in range(n):
                    val = tds.nth(i).inner_text().strip()
                    if val:
                        datos[f"tabla_col_{i}"] = val

        # Navegar directamente al detalle via URL (más rápido y confiable)
        url_detalle = f"https://dealersystem-abroad.dji.com/en/UserCenter/LocalRepairInfo?hideBack=1&CASEID={case_no}&Type=0"
        print(f"  [URL DIRECTA] {url_detalle}")
        page.goto(url_detalle, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)  # Tiempo para que JS renderice

        # Extraer TODOS los datos de la página de detalle
        datos_detalle = page.evaluate(JS_EXTRAE_TODO)
        if datos_detalle:
            datos.update(datos_detalle)

        # Intentar también el modal de Print (contiene datos adicionales)
        try:
            btn = page.locator("button:has-text('Print'), a:has-text('Print'), [onclick*='Print']").first
            if btn.count() > 0:
                with page.expect_popup(timeout=4000) as modal_info:
                    btn.click()
                modal = modal_info.value
                modal.wait_for_load_state("domcontentloaded")
                modal.wait_for_timeout(1500)

                datos_modal = modal.evaluate(JS_EXTRAE_TODO)
                if datos_modal:
                    # Prefijamos con "print_" para distinguir el origen
                    for k, v in datos_modal.items():
                        key_final = f"print_{k}" if k in datos else k
                        datos[key_final] = v

                modal.close()
        except:
            pass

    except Exception as e:
        print(f"  [ERROR] Caso {case_no}: {e}")

    return datos


def main():
    utf8_stdout()

    if not os.path.exists(INPUT_FILE):
        print(f"ERROR: No se encontró {INPUT_FILE}")
        return

    df_full = pd.read_excel(INPUT_FILE)
    df = df_full.head(MAX_CASOS).copy()
    casos = df['Casos'].dropna().astype(str).tolist()

    print("\n" + "="*60)
    print(f"  ROBOT DE PRUEBA - {MAX_CASOS} CASOS - EXTRACCIÓN TOTAL")
    print("="*60)
    print(f"  Casos a procesar: {casos}")
    print(f"  Sesión guardada en: {SESSION_DIR}")
    print("="*60)

    # Crear carpeta de sesión si no existe
    os.makedirs(SESSION_DIR, exist_ok=True)

    resultados = []  # Lista de dicts con todos los datos por caso

    with sync_playwright() as p:
        # launch_persistent_context guarda cookies y la sesión entre ejecuciones
        context = p.chromium.launch_persistent_context(
            SESSION_DIR,
            headless=False,
            args=['--start-maximized'],
            no_viewport=True
        )

        page = context.new_page()

        # Ir al portal DJI — si ya hay sesión, cargará directo, si no, pedirá login
        try:
            page.goto("https://dealersystem-abroad.dji.com/en/UserCenter/MyCase",
                      wait_until="domcontentloaded", timeout=60000)
        except:
            page.goto("https://dealersystem-abroad.dji.com/en/", timeout=60000)

        # Detectar si necesita login
        if "MyCase" not in page.url and "login" not in page.url:
            print("\n⏳ Si se abrió el login, ingresa tus credenciales.")
            print("⏳ Una vez en 'My Case', el robot tomará el control automáticamente.")

        # Esperar a que llegue a MyCase (manual o automático)
        try:
            page.wait_for_url("**/MyCase*", timeout=300000)
        except:
            print("❌ Tiempo agotado esperando la navegación a My Case.")
            context.close()
            return

        print("\n✅ Sesión activa. Iniciando extracción de 5 casos...")

        # Cerrar cookies si aparecen
        try:
            page.locator("text=Accept All").click(timeout=1000)
            page.locator("button:has-text('Close')").click(timeout=1000)
        except:
            pass

        for i, case_no in enumerate(casos):
            print(f"\n[{i+1}/{MAX_CASOS}] Procesando caso: {case_no}")
            datos = extraer_caso_detalle(page, case_no, es_primero=(i == 0))
            datos['Casos'] = case_no  # Asegurar que el código del caso siempre esté
            resultados.append(datos)
            print(f"  → {len(datos)} campos extraídos: {list(datos.keys())}")

        context.close()

    # Construir DataFrame con TODAS las columnas encontradas dinámicamente
    df_resultado = pd.DataFrame(resultados)

    # Mover la columna 'Casos' al frente
    cols = ['Casos'] + [c for c in df_resultado.columns if c != 'Casos']
    df_resultado = df_resultado[cols]

    try:
        df_resultado.to_excel(OUTPUT_FILE, index=False)
        print(f"\n{'='*60}")
        print(f"✅ PRUEBA FINALIZADA")
        print(f"   Casos procesados: {len(resultados)}")
        print(f"   Columnas capturadas: {len(df_resultado.columns)}")
        print(f"   Archivo guardado: {OUTPUT_FILE}")
        print(f"   Columnas: {list(df_resultado.columns)}")
        print(f"{'='*60}")
    except PermissionError:
        df_resultado.to_csv("backup_prueba.csv", index=False)
        print(f"ERROR: Cierra {OUTPUT_FILE} en Excel. Se creó respaldo: backup_prueba.csv")


if __name__ == '__main__':
    main()
