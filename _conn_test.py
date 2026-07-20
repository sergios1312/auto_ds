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
MYCASE_URL = "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase"
cfg = json.load(open(os.path.abspath("dji_config.json"), encoding="utf-8"))
USER, PWD = cfg["username"], cfg["password"]


def find_login_frame(pg):
    for _ in range(30):
        for fr in pg.frames:
            try:
                if fr.locator("#form-basic_UserName").count() > 0 and fr.locator("#form-basic_UserName").first.is_visible():
                    return fr
            except Exception:
                continue
        pg.wait_for_timeout(500)
    return None


with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        SESSION_DIR, headless=True, viewport={"width": 1400, "height": 950})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()

    # 1) ¿Sesión ya válida?
    pg.goto(ACC_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3000)
    if "login" not in pg.url.lower():
        print("✅ SESIÓN YA VÁLIDA (sin necesidad de login).")
    else:
        print("Sesión expirada → intento login (1 vez)...")
        fr = find_login_frame(pg)
        if not fr:
            print("❌ No se encontró el formulario de login.")
            ctx.close(); sys.exit()
        fr.locator("#form-basic_UserName").first.fill(USER)
        fr.locator("#form-basic_PassWord").first.fill(PWD)
        pg.wait_for_timeout(400)
        try:
            fr.locator("button:has-text('Login'), .dui-btn-primary").first.click(timeout=4000)
        except Exception:
            fr.locator("#form-basic_PassWord").first.press("Enter")

        # Observar 12s: ¿entra, o pide 2FA?
        twofa = False
        for i in range(12):
            pg.wait_for_timeout(1000)
            if "login" not in pg.url.lower():
                break
            for f in pg.frames:
                try:
                    if "Verification Code" in (f.evaluate("() => document.body ? document.body.innerText : ''") or ""):
                        twofa = True
                except Exception:
                    pass
            if twofa:
                break

        if "login" not in pg.url.lower():
            print("✅ LOGIN EXITOSO sin 2FA.")
        elif twofa:
            print("⛔ SIGUE PIDIENDO CÓDIGO 2FA (verificación por correo).")
            ctx.close(); sys.exit()
        else:
            print("❌ Login no completó (sin 2FA visible).")
            ctx.close(); sys.exit()

    # 2) Probar navegación
    print("\n--- Prueba de navegación ---")
    pg.goto(ACC_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    try:
        pg.wait_for_selector("#divProductLine .ProductLine", timeout=15000)
        n = pg.evaluate("() => document.querySelectorAll('#divProductLine .ProductLine a[dd]').length")
        print(f"  Accessories OK — {n} modelos visibles | URL: {pg.url}")
    except Exception:
        print("  ⚠️ Accessories cargó pero sin selector de modelos | URL:", pg.url)

    pg.goto(MYCASE_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    print(f"  MyCase → {'OK' if 'login' not in pg.url.lower() else 'redirigió a login'} | título: {pg.title()[:50]}")

    print("\n✅ PUEDO ENTRAR Y NAVEGAR.")
    ctx.close()
