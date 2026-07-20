"""
Inspección (headless, solo lectura) de My Case (/UserCenter/MyCase):
vuelca HTML + screenshot + heurísticas para entender pestañas, listado de
casos (códigos), paginación y enlaces de detalle.
Salida: output/_mycase.html, output/_mycase.png, consola
"""
import os, sys, json
from playwright.sync_api import sync_playwright
import dji_accessories_scraper as S   # reutiliza login/ensure/JS helpers

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

OUT_DIR = os.path.abspath("output")
MYCASE_URL = "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase"

JS_INSPECT = r"""
() => {
  const abs = (u) => { try { return new URL(u, location.href).href; } catch(e){ return u; } };
  // Pestañas (All, Spare Parts Purchase, ... Technical Support, New Local Repair)
  const tabs = Array.from(document.querySelectorAll('a, li, button, span'))
    .map(e => ({txt:(e.innerText||'').trim(), cls:e.className,
                onclick:e.getAttribute('onclick')||'', dd:e.getAttribute('dd')||e.getAttribute('data-type')||''}))
    .filter(t => /technical support|new local repair|replacement|spare parts purchase|^repair$|^all$/i.test(t.txt) && t.txt.length<40);
  // Cabeceras de la tabla
  const headers = Array.from(document.querySelectorAll('table th, .table th, thead td'))
    .map(e => (e.innerText||'').trim()).filter(Boolean);
  // Filas: primeras, con su enlace/operación de detalle
  const rows = Array.from(document.querySelectorAll('table tbody tr')).slice(0,6).map(tr => {
    const tds = Array.from(tr.querySelectorAll('td')).map(td => (td.innerText||'').trim());
    const a = tr.querySelector('a[href], [onclick]');
    return { cells: tds, link: a ? abs(a.getAttribute('href')||'') : '', onclick: a ? (a.getAttribute('onclick')||'') : '' };
  });
  // Paginación
  const pag = Array.from(document.querySelectorAll('[class*=pag],[id*=Pag],.pagination'))
    .slice(0,4).map(e => ({cls:e.className, html:e.outerHTML.slice(0,300)}));
  // selects (Case View, Status)
  const selects = Array.from(document.querySelectorAll('select')).map(s => ({
    id:s.id, name:s.name, options:Array.from(s.options).map(o=>(o.text||'').trim()).slice(0,20)}));
  return {title:document.title, url:location.href, tabs, headers, rows, pag, selects,
          htmlLen: document.documentElement.outerHTML.length};
}
"""

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        S.SESSION_DIR, headless=True, viewport={"width": 1600, "height": 1000})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(MYCASE_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    if "login" in pg.url.lower():
        S.login(pg)
        pg.goto(MYCASE_URL, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2500)
    try:
        pg.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    pg.wait_for_timeout(2500)

    print("URL:", pg.url, "| TITLE:", pg.title())
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "_mycase.html"), "w", encoding="utf-8") as f:
        f.write(pg.content())
    try:
        pg.screenshot(path=os.path.join(OUT_DIR, "_mycase.png"), full_page=True)
    except Exception as e:
        print("screenshot err:", e)

    d = pg.evaluate(JS_INSPECT)
    print("\nhtmlLen:", d["htmlLen"])
    print("\nSELECTS:", json.dumps(d["selects"], ensure_ascii=False)[:800])
    print("\nTABS:", json.dumps(d["tabs"], ensure_ascii=False)[:1200])
    print("\nHEADERS:", d["headers"])
    print("\nPAGINACIÓN:")
    for p in d["pag"]:
        print("  -", p["cls"], "::", p["html"][:200])
    print("\nFILAS (muestra):")
    for r in d["rows"]:
        print("  cells:", r["cells"])
        print("     link:", r["link"], "| onclick:", r["onclick"][:120])
    print("\n💾 output/_mycase.html  +  output/_mycase.png")
    ctx.close()
