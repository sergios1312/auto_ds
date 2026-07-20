"""
Inspección (headless, solo lectura) de Spare Parts Purchase
(/UserCenter/Accessories): vuelca HTML + screenshot + heurísticas
para diseñar el scraper real (modelos, repuestos, paginación, imágenes).

Salida: output/_accessories.html, output/_accessories.png, consola
Uso:    python dji_accessories_inspect.py
"""
import os
import sys
import json

from playwright.sync_api import sync_playwright

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

SESSION_DIR = os.path.abspath("dji_session")
OUT_DIR = os.path.abspath("output")
LOGIN_URL = "https://dealersystem-abroad.dji.com/en/Home/Login"
ACC_URL = "https://dealersystem-abroad.dji.com/en/UserCenter/Accessories"

cfg = json.load(open(os.path.abspath("dji_config.json"), encoding="utf-8"))
USER, PWD = cfg["username"], cfg["password"]

JS_INSPECT = r"""
() => {
  const attrs = (el) => { const o = {}; for (const a of el.attributes) o[a.name] = a.value; return o; };

  // Imágenes (primeras 25) con sus atributos y tamaño natural
  const imgs = Array.from(document.querySelectorAll('img')).slice(0, 25).map(i => ({
    src: i.currentSrc || i.src,
    attrs: attrs(i),
    parentHref: i.closest('a') ? i.closest('a').href : null,
    natW: i.naturalWidth, natH: i.naturalHeight,
  }));

  // Candidatos a paginación
  const pag = Array.from(document.querySelectorAll(
    '[class*=page],[class*=Page],[class*=pagination],[class*=pager],.el-pagination,ul.pagination'
  )).slice(0, 12).map(e => ({ cls: e.className, html: e.outerHTML.slice(0, 400) }));

  // <select> (posibles filtros de modelo)
  const selects = Array.from(document.querySelectorAll('select')).map(s => ({
    id: s.id, name: s.name,
    options: Array.from(s.options).map(o => (o.text || '').trim()).slice(0, 60),
  }));

  // Candidatos a "cabecera de modelos": tabs / pills / lista horizontal
  const tabSel = '[class*=tab] a,[class*=tab] li,[class*=nav] li,.category a,.category li,[class*=model] a,[class*=brand] a,[role=tab]';
  const tabs = Array.from(document.querySelectorAll(tabSel))
    .map(e => (e.innerText || '').trim()).filter(t => t && t.length < 40);

  // Muestra de "tarjetas" de repuesto: buscamos contenedores repetidos con imagen
  const cardSel = '[class*=card],[class*=item],[class*=goods],[class*=product],li';
  let sampleCards = [];
  const cands = Array.from(document.querySelectorAll(cardSel))
    .filter(e => e.querySelector('img') && (e.innerText || '').trim().length > 5);
  sampleCards = cands.slice(0, 3).map(e => ({ cls: e.className, html: e.outerHTML.slice(0, 800) }));

  return {
    title: document.title, url: location.href,
    imgs, pag, selects,
    tabs: Array.from(new Set(tabs)).slice(0, 60),
    nCards: cands.length,
    sampleCards,
    htmlLen: document.documentElement.outerHTML.length,
  };
}
"""


def login(pg):
    pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3500)
    for fr in pg.frames:
        try:
            u = fr.locator("#form-basic_UserName, input[placeholder*='ccount'], input[type='text']").first
            if u.count() == 0:
                continue
            u.fill(USER, timeout=4000)
            fr.locator("#form-basic_PassWord, input[type='password']").first.fill(PWD, timeout=4000)
            try:
                fr.locator("button.dui-btn-primary, button[type='submit'], .login-btn, input[type='submit']").first.click(timeout=3000)
            except Exception:
                fr.locator("input[type='password']").first.press("Enter")
            break
        except Exception:
            continue
    pg.wait_for_timeout(5000)
    return "login" not in pg.url.lower()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            SESSION_DIR, headless=True, viewport={"width": 1600, "height": 1000}
        )
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        pg.goto(ACC_URL, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        if "login" in pg.url.lower():
            print("🔐 Iniciando sesión...")
            print("   Login:", "OK" if login(pg) else "FALLÓ")
            pg.goto(ACC_URL, wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(3000)

        # Esperar a que cargue contenido dinámico
        try:
            pg.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        pg.wait_for_timeout(3000)

        print("URL:", pg.url)
        print("TITLE:", pg.title())

        # Guardar HTML y screenshot
        html_path = os.path.join(OUT_DIR, "_accessories.html")
        png_path = os.path.join(OUT_DIR, "_accessories.png")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(pg.content())
        try:
            pg.screenshot(path=png_path, full_page=True)
        except Exception as e:
            print("screenshot err:", e)

        data = pg.evaluate(JS_INSPECT)
        print("\n=== HEURÍSTICAS ===")
        print("htmlLen:", data["htmlLen"], "| nCards:", data["nCards"])
        print("\nSELECTS:", json.dumps(data["selects"], ensure_ascii=False)[:1500])
        print("\nTABS (posibles modelos):", json.dumps(data["tabs"], ensure_ascii=False)[:1500])
        print("\nPAGINACIÓN:")
        for x in data["pag"]:
            print("  -", x["cls"], "::", x["html"][:200])
        print("\nSAMPLE CARDS:")
        for c in data["sampleCards"]:
            print("  ---", c["cls"], "---")
            print("  ", c["html"][:700])
        print("\nIMGS (primeras 25):")
        for im in data["imgs"]:
            print("  src:", im["src"], "| nat:", im["natW"], "x", im["natH"],
                  "| parentHref:", im["parentHref"])
            interesting = {k: v for k, v in im["attrs"].items()
                           if k not in ("src", "class", "alt")}
            if interesting:
                print("      attrs:", json.dumps(interesting, ensure_ascii=False)[:300])

        print(f"\n💾 HTML → {html_path}")
        print(f"💾 PNG  → {png_path}")
        ctx.close()


if __name__ == "__main__":
    main()
