"""
Diagnóstico de login DJI (headless): inspecciona la página de login,
detecta posibles captchas e intenta el auto-login con las credenciales
guardadas. Reporta si llega a MyCase.

Uso:  python dji_login_check.py
"""
import os
import json
from playwright.sync_api import sync_playwright

SESSION_DIR = os.path.abspath("dji_session")
LOGIN_URL = "https://dealersystem-abroad.dji.com/en/Home/Login"
MYCASE_URL = "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase"

cfg = json.load(open(os.path.abspath("dji_config.json"), encoding="utf-8"))
USER, PWD = cfg["username"], cfg["password"]

JS_INSPECT = r"""
() => {
    const inputs = Array.from(document.querySelectorAll('input,select,textarea')).map(e => ({
        type: e.type, name: e.name, id: e.id, placeholder: e.placeholder,
    }));
    const iframes = Array.from(document.querySelectorAll('iframe')).map(f => f.src || '(sin src)');
    const html = document.body ? document.body.innerHTML : '';
    const captchaHint = /captcha|verif|slide|drag|puzzle|nc_|geetest|拖动|验证码|滑动/i.test(html);
    const captchaImgs = Array.from(document.querySelectorAll('img'))
        .map(i => i.src).filter(s => /captcha|verify|code|geetest/i.test(s || ''));
    const buttons = Array.from(document.querySelectorAll('button, input[type=submit], .login-btn, .dui-btn-primary'))
        .map(b => (b.innerText || b.value || '').trim()).filter(Boolean).slice(0, 10);
    return { inputs, iframes, captchaHint, captchaImgs, buttons };
}
"""


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(SESSION_DIR, headless=True)
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        print("URL login:", pg.url)

        info = pg.evaluate(JS_INSPECT)
        print("\n--- ESTRUCTURA LOGIN ---")
        print("Inputs   :", json.dumps(info["inputs"], ensure_ascii=False))
        print("Iframes  :", info["iframes"])
        print("Botones  :", info["buttons"])
        print("Captcha? :", info["captchaHint"], "| imgs captcha:", info["captchaImgs"])

        # Intento de auto-login (DOM principal + frames)
        print("\n--- INTENTO AUTO-LOGIN ---")
        filled = False
        for fr in pg.frames:
            try:
                u = fr.locator("#form-basic_UserName, input[placeholder*='ccount'], input[type='text']").first
                if u.count() == 0:
                    continue
                u.fill(USER, timeout=4000)
                pw = fr.locator("#form-basic_PassWord, input[placeholder*='assword'], input[type='password']").first
                pw.fill(PWD, timeout=4000)
                try:
                    fr.locator("button.dui-btn-primary, button[type='submit'], .login-btn, input[type='submit']").first.click(timeout=3000)
                except Exception:
                    pw.press("Enter")
                filled = True
                print("Credenciales enviadas en frame:", fr.url[:60])
                break
            except Exception as e:
                continue

        if not filled:
            print("⚠️  No se encontró el formulario de login para rellenar.")

        pg.wait_for_timeout(5000)
        print("URL tras login:", pg.url)
        logged = "login" not in pg.url.lower()
        print("¿LOGUEADO?:", logged)

        if not logged:
            # ¿Apareció captcha tras intentar?
            info2 = pg.evaluate(JS_INSPECT)
            print("Captcha tras intento?:", info2["captchaHint"], "| imgs:", info2["captchaImgs"])

        ctx.close()


if __name__ == "__main__":
    main()
