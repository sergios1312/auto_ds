"""Diff exacto de códigos (DJI en vivo vs capturado) para modelos con diferencia."""
import sys, json, math
from collections import defaultdict
import pandas as pd
from playwright.sync_api import sync_playwright
import dji_accessories_scraper as S

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

TARGET = ["T100", "T70S/T100S", "T55", "T50", "D-RTK 2"]

mr = pd.read_excel(S.EXCEL_PATH, sheet_name="Modelo_Repuesto")
ours_by_model = mr.groupby("Modelo")["Código"].apply(lambda s: set(s.astype(str))).to_dict()


def all_codes(pg, dd):
    codes = set()
    r = S.fetch_page(pg, dd, 1)
    if not (r and r.get("success")):
        return codes
    total = int(r.get("total", 0))
    for p in range(1, max(1, math.ceil(total / 20)) + 1):
        rr = r if p == 1 else S.fetch_page(pg, dd, p)
        if not (rr and rr.get("success")):
            continue
        try:
            for it in json.loads(rr["rows"]):
                c = str(it.get("PRODUCTNUMBER", "")).strip()
                if c:
                    codes.add(c)
        except Exception:
            pass
    return codes


with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        S.SESSION_DIR, headless=True, viewport={"width": 1400, "height": 900})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    S.ensure_accessories(pg)
    models = pg.evaluate(S.JS_MODELS)
    dd_by_name = defaultdict(list)
    for m in models:
        dd_by_name[m["name"]].append(m["dd"])

    for name in TARGET:
        dji = set()
        for dd in dd_by_name.get(name, []):
            dji |= all_codes(pg, dd)
        ours = ours_by_model.get(name, set())
        only_dji = sorted(dji - ours)
        only_ours = sorted(ours - dji)
        print(f"\n=== {name} ===  (DJI ahora={len(dji)} | capturado={len(ours)} | "
              f"ProductLines con ese nombre={len(dd_by_name.get(name, []))})")
        print(f"  + Solo en DJI AHORA (añadidos tras el scrape): {len(only_dji)}  {only_dji[:12]}")
        print(f"  - Solo en lo NUESTRO (quitados tras el scrape): {len(only_ours)}  {only_ours[:12]}")
    ctx.close()
