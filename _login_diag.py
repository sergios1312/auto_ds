import os, sys, json
from playwright.sync_api import sync_playwright

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

SESSION_DIR = os.path.abspath("dji_session")
LOGIN_URL = "https://dealersystem-abroad.dji.com/en/Home/Login"
ACC_URL = "https://dealersystem-abroad.dji.com/en/UserCenter/Accessories"

JS = r"""
() => {
  const inputs = Array.from(document.querySelectorAll('input,select,textarea')).map(e => ({
     type: e.type, name: e.name, id: e.id, ph: e.placeholder, vis: !!(e.offsetParent)
  }));
  const html = document.body ? document.body.innerHTML : '';
  const txt = document.body ? document.body.innerText.slice(0, 800) : '';
  const captcha = /captcha|verif|slide|drag|puzzle|geetest|nc_|滑动|拖动|验证/i.test(html);
  const errs = Array.from(document.querySelectorAll('[class*=error],[class*=Error],[class*=tip],[class*=msg],[class*=warn],.alert'))
     .map(e => (e.innerText||'').trim()).filter(t => t && t.length < 200).slice(0,10);
  return { inputs, captcha, errs, txt, url: location.href };
}
"""


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            SESSION_DIR, headless=True, viewport={"width": 1400, "height": 950})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        # Primero: ¿la sesión sigue válida? (ir directo a Accessories)
        pg.goto(ACC_URL, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        print("URL tras ir a Accessories:", pg.url)
        print("¿Sesión válida (no login)?:", "login" not in pg.url.lower())

        # Cargar login y observar (SIN enviar)
        pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(5000)
        pg.screenshot(path=os.path.abspath("output/_login_state.png"), full_page=True)

        print("\n=== FRAMES Y CAMPOS ===")
        for fr in pg.frames:
            try:
                info = fr.evaluate(JS)
            except Exception as e:
                print("  frame", fr.url[:70], "eval err:", e)
                continue
            print(f"\n▸ FRAME: {fr.url[:90]}")
            print("  inputs:", json.dumps(info["inputs"], ensure_ascii=False)[:600])
            print("  captcha?:", info["captcha"], "| errores:", info["errs"])
            if info["txt"].strip():
                print("  texto:", info["txt"][:300].replace("\n", " | "))
        print("\n💾 screenshot → output/_login_state.png")
        ctx.close()


if __name__ == "__main__":
    main()
