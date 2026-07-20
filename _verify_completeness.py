"""
Cruce de completitud EN VIVO: pregunta a DJI el 'total' de cada modelo y lo
compara con los repuestos capturados (por modelo) en repuestos.xlsx.
Si todos cuadran, no se perdió ningún código.
"""
import os, sys
import pandas as pd
from playwright.sync_api import sync_playwright
import dji_accessories_scraper as S

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

mr = pd.read_excel(S.EXCEL_PATH, sheet_name="Modelo_Repuesto")
captured = mr.groupby("Modelo")["Código"].nunique().to_dict()

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        S.SESSION_DIR, headless=True, viewport={"width": 1400, "height": 900})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()

    if not S.ensure_accessories(pg):
        print("❌ No se pudo abrir Accessories (login). Cruce no realizado.")
        ctx.close()
        sys.exit(1)

    models = pg.evaluate(S.JS_MODELS)
    print(f"Comparando {len(models)} modelos (DJI en vivo vs capturado)...\n")

    mismatches = []
    tot_dji = tot_cap = 0
    for m in models:
        name, dd = m["name"], m["dd"]
        r = S.fetch_page(pg, dd, 1)
        dji = int(r.get("total", 0)) if (r and r.get("success")) else -1
        cap = int(captured.get(name, 0))
        tot_dji += max(dji, 0)
        tot_cap += cap
        if dji != cap:
            mismatches.append((name, dji, cap))
            print(f"  ⚠️  {name[:42]:42s} DJI={dji:4d}  capturado={cap:4d}  <-- DIFERENCIA")

    print("\n" + "=" * 56)
    print(f"  Modelos comparados      : {len(models)}")
    print(f"  Total DJI (suma)        : {tot_dji}")
    print(f"  Total capturado (suma)  : {tot_cap}")
    print(f"  Modelos con diferencia  : {len(mismatches)}")
    if not mismatches:
        print("  ✅ TODO CUADRA — no se perdió ningún código.")
    else:
        print("  Revisar modelos listados arriba.")
    print("=" * 56)
    ctx.close()
