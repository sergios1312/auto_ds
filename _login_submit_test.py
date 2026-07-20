import os, sys, json
from playwright.sync_api import sync_playwright

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

SESSION_DIR = os.path.abspath("dji_session")
LOGIN_URL = "https://dealersystem-abroad.dji.com/en/Home/Login"
cfg = json.load(open(os.path.abspath("dji_config.json"), encoding="utf-8"))
USER, PWD = cfg["username"], cfg["password"]

JS_STATE = r"""
() => {
  const html = document.body ? document.body.innerHTML : '';
  const txt = document.body ? document.body.innerText.slice(0,600) : '';
  const captcha = /captcha|verif|slide|drag|puzzle|geetest|nc_|滑动|拖动|验证/i.test(html);
  const errs = Array.from(document.querySelectorAll('[class*=error],[class*=Error],[class*=tip],[class*=msg],[class*=warn],.alert,[class*=invalid]'))
     .map(e => (e.innerText||'').trim()).filter(t => t && t.length < 200).slice(0,10);
  return { captcha, errs, txt };
}
"""

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        SESSION_DIR, headless=True, viewport={"width": 1400, "height": 950})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)

    # localizar iframe con el campo
    target = None
    for _ in range(40):
        for fr in pg.frames:
            try:
                if fr.locator("#form-basic_UserName").count() > 0 and fr.locator("#form-basic_UserName").first.is_visible():
                    target = fr; break
            except Exception:
                continue
        if target: break
        pg.wait_for_timeout(500)

    if not target:
        print("No se encontró el campo de usuario."); ctx.close(); sys.exit()

    # Volcar botones del iframe
    btns = target.evaluate("""() => Array.from(document.querySelectorAll('button, input[type=submit], a.dui-btn-primary, .login-btn, [class*=btn]'))
        .map(b => ({tag:b.tagName, cls:b.className, txt:(b.innerText||b.value||'').trim()})).filter(b=>b.txt).slice(0,12)""")
    print("BOTONES en iframe login:", json.dumps(btns, ensure_ascii=False))

    print("\nLlenando credenciales y enviando...")
    target.locator("#form-basic_UserName").first.fill(USER)
    target.locator("#form-basic_PassWord").first.fill(PWD)
    pg.wait_for_timeout(500)
    # click en el botón de login del iframe
    try:
        target.locator("button:has-text('Login'), .dui-btn-primary, button[type='submit'], input[type='submit']").first.click(timeout=4000)
        print("click en botón Login OK")
    except Exception as e:
        print("click falló, pruebo Enter:", e)
        target.locator("#form-basic_PassWord").first.press("Enter")

    # Observar durante 15s
    for i in range(15):
        pg.wait_for_timeout(1000)
        if "login" not in pg.url.lower():
            print(f"  [{i+1}s] ✅ REDIRIGIDO a:", pg.url)
            break
        else:
            if i in (2, 5, 9, 14):
                st = {}
                for fr in pg.frames:
                    try:
                        s = fr.evaluate(JS_STATE)
                        if s["captcha"] or s["errs"]:
                            st[fr.url[:50]] = s
                    except Exception:
                        pass
                print(f"  [{i+1}s] sigue en login. captcha/errores:", json.dumps(st, ensure_ascii=False)[:400])

    print("\nURL final:", pg.url)
    pg.screenshot(path=os.path.abspath("output/_login_after_submit.png"), full_page=True)
    print("💾 screenshot → output/_login_after_submit.png")
    ctx.close()
