"""
Extractor de MENÚ del portal DJI (headless, solo lectura).
Inicia sesión (auto-login probado, con esperas para el iframe) y vuelca
todas las secciones/enlaces del menú del dashboard.

Salida: consola + output/menu.json
Uso:    python dji_menu.py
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
HOME_URLS = [
    "https://dealersystem-abroad.dji.com/en/UserCenter/Index",
    "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase",
]

cfg = json.load(open(os.path.abspath("dji_config.json"), encoding="utf-8"))
USER, PWD = cfg["username"], cfg["password"]

JS_LINKS = r"""
() => {
  const abs = (u) => { try { return new URL(u, location.href).href; } catch (e) { return u; } };
  const out = [];
  document.querySelectorAll('a[href]').forEach(a => {
    const t = (a.innerText || a.textContent || '').trim().replace(/\s+/g, ' ');
    const href = a.getAttribute('href') || '';
    if (!t || t.length > 45) return;
    if (/^(javascript:|#|mailto:|tel:)/i.test(href)) return;
    out.push({ text: t, href: abs(href) });
  });
  return { title: document.title, url: location.href, links: out };
}
"""


def login(pg):
    pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3500)  # esperar a que cargue el iframe de login
    for fr in pg.frames:
        try:
            u = fr.locator("#form-basic_UserName, input[placeholder*='ccount'], input[type='text']").first
            if u.count() == 0:
                continue
            u.fill(USER, timeout=4000)
            fr.locator("#form-basic_PassWord, input[placeholder*='assword'], input[type='password']").first.fill(PWD, timeout=4000)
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
        ctx = p.chromium.launch_persistent_context(SESSION_DIR, headless=True)
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        pg.goto(HOME_URLS[0], wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        if "login" in pg.url.lower():
            print("🔐 Iniciando sesión...")
            ok = login(pg)
            print("   Login:", "OK" if ok else "FALLÓ", "→", pg.url)
            pg.goto(HOME_URLS[0], wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(3000)

        all_links = {}
        for url in HOME_URLS:
            try:
                pg.goto(url, wait_until="domcontentloaded", timeout=60000)
                pg.wait_for_timeout(2500)
                data = pg.evaluate(JS_LINKS)
                print(f"\n📄 {data['title']}  ({data['url']})")
                for l in data["links"]:
                    all_links.setdefault(l["text"], l["href"])
            except Exception as e:
                print("  error en", url, ":", e)

        # Agrupar por sección (segmento de ruta tras /en/)
        from urllib.parse import urlparse
        grouped = {}
        for text, href in all_links.items():
            path = urlparse(href).path
            seg = path.split("/")
            section = seg[2] if len(seg) > 2 else "(raíz)"
            grouped.setdefault(section, []).append((text, path))

        print("\n" + "=" * 64)
        print(f"  MENÚ / SECCIONES DETECTADAS ({len(all_links)} enlaces únicos)")
        print("=" * 64)
        for section in sorted(grouped):
            print(f"\n▸ {section}")
            for text, path in sorted(set(grouped[section])):
                print(f"    {text:34s} {path}")

        json.dump(
            {"links": all_links, "grouped": {k: v for k, v in grouped.items()}},
            open(os.path.join(OUT_DIR, "menu.json"), "w", encoding="utf-8"),
            ensure_ascii=False, indent=2,
        )
        print(f"\n💾 Guardado en {os.path.join(OUT_DIR, 'menu.json')}")
        ctx.close()


if __name__ == "__main__":
    main()
