"""
Scraper de Spare Parts Purchase (/UserCenter/Accessories) — ROBUSTO.
====================================================================
Recorre los repuestos MODELO POR MODELO con las APIs internas del portal y
extrae código, nombre, precio, moneda y modelo(s). Deduplica por CÓDIGO y
descarga TODAS las imágenes (máxima resolución) una sola vez.

DISEÑO ANTI-ESTANCAMIENTO (objetivo principal: nunca quedarse parado):
  · Cada llamada de red tiene timeout; nada bloquea indefinidamente.
  · try/except por repuesto y por modelo: un error se salta y se continúa.
  · Watchdog: si no hay progreso en DJI_WATCHDOG s, fuerza salida (reanudable).
  · Imágenes validadas (no vacías/rotas), con reintento y skip marcado.
  · Heartbeat con hora en cada página/repuesto/imagen.
  · Recuperación de sesión si un modelo no carga.
  · Guardado incremental + reanudable (checkpoint.json) tras cada modelo.

Reporte de incidencias para revisión humana:
  · Columna "Incidencias" (marca *) en la hoja Repuestos
  · Hoja "Errores" en el Excel + output/repuestos/errores.txt

Salida:
  output/repuestos/repuestos.xlsx   (hojas: Repuestos, Modelo_Repuesto, Errores)
  output/repuestos/images/<código>_<n>.<ext>
  output/repuestos/errores.txt

Uso:
  python dji_accessories_scraper.py [max_modelos] [max_paginas_por_modelo]
"""
import os
import sys
import re
import json
import math
import time
import threading
from urllib.parse import urlparse

import pandas as pd
from playwright.sync_api import sync_playwright

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ── Rutas / config ───────────────────────────────────────────────────────
SESSION_DIR = os.path.abspath("dji_session")
OUT_DIR = os.path.abspath(os.path.join("output", "repuestos"))
IMG_DIR = os.path.join(OUT_DIR, "images")
EXCEL_PATH = os.path.join(OUT_DIR, "repuestos.xlsx")
CKPT_PATH = os.path.join(OUT_DIR, "checkpoint.json")
ERR_PATH = os.path.join(OUT_DIR, "errores.txt")
DONE_FLAG = os.path.join(OUT_DIR, "DONE.flag")

LOGIN_URL = "https://dealersystem-abroad.dji.com/en/Home/Login"
ACC_URL = "https://dealersystem-abroad.dji.com/en/UserCenter/Accessories"

cfg = json.load(open(os.path.abspath("dji_config.json"), encoding="utf-8"))
USER, PWD = cfg["username"], cfg["password"]

PAGE_SIZE = 20
PRODUCT_CLASS = ""        # "" = "All" (la cabecera muestra todos los modelos)
DELAY = 0.10              # cortesía entre repuestos (s)
WATCHDOG_S = int(os.environ.get("DJI_WATCHDOG", "900"))   # 15 min sin progreso → salir

MAX_MODELS = int(sys.argv[1]) if len(sys.argv) > 1 else None
MAX_PAGES = int(sys.argv[2]) if len(sys.argv) > 2 else None

USER_SEL = "#form-basic_UserName, input[placeholder*='ccount'], input[type='text']"
PASS_SEL = "#form-basic_PassWord, input[placeholder*='assword'], input[type='password']"
BTN_SEL = "button.dui-btn-primary, button[type='submit'], .login-btn, input[type='submit']"


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ── JS (con setTimeout de seguridad: la promesa SIEMPRE resuelve) ─────────
JS_PAGE = r"""
async ({line, cls, page}) => {
  return await new Promise((resolve) => {
    let done = false;
    const fin = (v) => { if (!done) { done = true; resolve(v); } };
    setTimeout(() => fin({ success: false, error: 'js_timeout' }), 40000);
    $.ajax({
      type: 'POST', url: '../UserCenter/GetProductPageList',
      data: { ProductLine: line, ProductClass: cls, Name: '', productCode: '',
              pageIndex: page, pageSize: 20 },
      cache: false, timeout: 30000,
      success: r => fin(r),
      error: (x, s, e) => fin({ success: false, error: String(e || s) }),
    });
  });
}
"""

JS_IMAGES = r"""
async (ids) => {
  return await new Promise((resolve) => {
    let done = false;
    const fin = (v) => { if (!done) { done = true; resolve(v); } };
    setTimeout(() => fin({ error: 'js_timeout' }), 40000);
    $.ajax({
      type: 'POST', url: '../UserCenter/GetProductImagesBatch',
      data: JSON.stringify(ids),
      contentType: 'application/json; charset=utf-8',
      cache: false, timeout: 30000,
      success: r => fin(r),
      error: (x, s, e) => fin({ error: String(e || s) }),
    });
  });
}
"""

JS_MODELS = r"""
() => Array.from(document.querySelectorAll('#divProductLine .ProductLine a[dd]'))
        .map(a => {
            const t = a.querySelector('.trade-nav-text');
            const name = ((t ? t.innerText : a.innerText) || '').trim().replace(/\s+/g, ' ');
            return { dd: a.getAttribute('dd'), name };
        })
        .filter(m => m.dd && m.name)
"""

# ── Watchdog anti-estancamiento ──────────────────────────────────────────
_last_progress = [time.time()]
_watchdog_stop = [False]


def beat():
    _last_progress[0] = time.time()


def _watchdog():
    while not _watchdog_stop[0]:
        time.sleep(10)
        idle = time.time() - _last_progress[0]
        if idle > WATCHDOG_S:
            log(f"🚨 WATCHDOG: {int(idle)}s SIN PROGRESO → salida forzada (reanudable).")
            os._exit(2)   # un wrapper externo relanza; el checkpoint está a salvo


_NOARG = object()


def safe_eval(pg, js, arg=_NOARG, default=None, what=""):
    """evaluate con captura de errores: nunca propaga (no cuelga el bucle)."""
    try:
        return pg.evaluate(js) if arg is _NOARG else pg.evaluate(js, arg)
    except Exception as e:
        log(f"⚠️  evaluate falló ({what}): {str(e)[:110]}")
        return default


def sanitize(code):
    return re.sub(r'[\\/:*?"<>|]+', "_", str(code)).strip() or "SIN_CODIGO"


def login(pg):
    """Login robusto (form en iframe que carga async)."""
    try:
        pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    except Exception:
        return False
    target = None
    for _ in range(40):
        for fr in pg.frames:
            try:
                u = fr.locator(USER_SEL).first
                if u.count() > 0 and u.is_visible():
                    target = fr
                    break
            except Exception:
                continue
        if target:
            break
        pg.wait_for_timeout(500)
    if not target:
        return False
    try:
        target.locator(USER_SEL).first.fill(USER, timeout=5000)
        pw = target.locator(PASS_SEL).first
        pw.fill(PWD, timeout=5000)
        try:
            target.locator(BTN_SEL).first.click(timeout=4000)
        except Exception:
            pw.press("Enter")
    except Exception:
        return False
    for _ in range(60):
        if "login" not in pg.url.lower():
            return True
        pg.wait_for_timeout(500)
    return "login" not in pg.url.lower()


def ensure_accessories(pg):
    """Garantiza estar en Accessories con el selector de modelos. Reintenta."""
    for attempt in range(1, 4):
        try:
            pg.goto(ACC_URL, wait_until="domcontentloaded", timeout=60000)
        except Exception:
            pass
        pg.wait_for_timeout(2000)
        if "login" in pg.url.lower():
            log(f"🔐 Login (intento {attempt}/3)...")
            log("   Login: " + ("OK" if login(pg) else "FALLÓ"))
            continue
        try:
            pg.wait_for_function("typeof window.jQuery !== 'undefined'", timeout=20000)
            pg.wait_for_selector("#divProductLine .ProductLine", timeout=20000)
            return True
        except Exception:
            log(f"⚠️  Accessories sin selector de modelos (intento {attempt}/3), reintentando...")
    return False


# ── Persistencia ─────────────────────────────────────────────────────────
def load_ckpt():
    if os.path.exists(CKPT_PATH):
        try:
            d = json.load(open(CKPT_PATH, encoding="utf-8"))
            return (d.get("parts", {}), d.get("model_rows", []),
                    set(d.get("done_models", [])), d.get("errores", []),
                    d.get("model_attempts", {}))
        except Exception:
            pass
    return {}, [], set(), [], {}


def save_ckpt(parts, model_rows, done_models, errores, model_attempts=None):
    try:
        tmp = CKPT_PATH + ".bak"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"parts": parts, "model_rows": model_rows,
                       "done_models": sorted(done_models), "errores": errores,
                       "model_attempts": model_attempts or {}},
                      f, ensure_ascii=False)
        os.replace(tmp, CKPT_PATH)
    except Exception as e:
        log(f"⚠️  No se pudo guardar checkpoint: {str(e)[:80]}")


def write_excel(parts, model_rows, errores):
    try:
        rep_rows = []
        for code, p in parts.items():
            modelos = p.get("modelos", [])
            rep_rows.append({
                "Código": code,
                "Nombre": p.get("nombre", ""),
                "Precio": p.get("precio", ""),
                "Moneda": p.get("moneda", ""),
                "Modelos": ", ".join(modelos),
                "N_Modelos": len(modelos),
                "N_Imágenes": p.get("nimg", 0),
                "Prefijo_Imagen": sanitize(code),
                "Incidencias": p.get("incidencia", ""),
            })
        df_rep = pd.DataFrame(rep_rows, columns=[
            "Código", "Nombre", "Precio", "Moneda", "Modelos",
            "N_Modelos", "N_Imágenes", "Prefijo_Imagen", "Incidencias"])

        seen = set()
        mr = []
        for row in model_rows:
            key = (row[0], row[1])
            if key in seen:
                continue
            seen.add(key)
            mr.append({"Modelo": row[0], "Código": row[1]})
        df_mr = pd.DataFrame(mr, columns=["Modelo", "Código"])

        df_err = pd.DataFrame(errores, columns=["codigo", "tipo", "detalle"]) \
            if errores else pd.DataFrame(columns=["codigo", "tipo", "detalle"])
        df_err = df_err.rename(columns={"codigo": "Código", "tipo": "Tipo", "detalle": "Detalle"})

        tmp = EXCEL_PATH[:-5] + "._tmp.xlsx"
        with pd.ExcelWriter(tmp, engine="openpyxl") as xw:
            df_rep.to_excel(xw, sheet_name="Repuestos", index=False)
            df_mr.to_excel(xw, sheet_name="Modelo_Repuesto", index=False)
            df_err.to_excel(xw, sheet_name="Errores", index=False)
        os.replace(tmp, EXCEL_PATH)
    except Exception as e:
        log(f"⚠️  No se pudo escribir Excel (se reintentará luego): {str(e)[:90]}")


def write_errores_txt(errores):
    try:
        with open(ERR_PATH, "w", encoding="utf-8") as f:
            f.write(f"Incidencias del scrape de repuestos — {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Total: {len(errores)}\n" + "=" * 50 + "\n")
            for e in errores:
                f.write(f"* [{e.get('tipo','')}] {e.get('codigo','')}: {e.get('detalle','')}\n")
    except Exception:
        pass


# ── Descarga de imágenes (validada, con reintento y reporte) ─────────────
def download_images(ctx, code, urls):
    saved, fails = [], []
    safe = sanitize(code)
    for i, raw in enumerate(urls, 1):
        url = (raw or "").split(";")[0].strip()
        if not url:
            continue
        ext = os.path.splitext(urlparse(url).path)[1] or ".jpg"
        if len(ext) > 5:
            ext = ".jpg"
        fn = f"{safe}_{i}{ext}"
        dest = os.path.join(IMG_DIR, fn)
        if os.path.exists(dest) and os.path.getsize(dest) > 200:
            saved.append(fn)
            beat()
            continue
        ok, reason = False, "?"
        for _ in range(2):
            try:
                resp = ctx.request.get(url, timeout=45000)
                if resp.ok:
                    body = resp.body()
                    if body and len(body) > 200:          # validar no vacío/roto
                        with open(dest, "wb") as f:
                            f.write(body)
                        ok = True
                        break
                    reason = "archivo vacío/roto"
                else:
                    reason = f"HTTP {resp.status}"
            except Exception as e:
                reason = str(e)[:70]
                time.sleep(0.4)
        (saved if ok else fails).append(fn if ok else (i, url, reason))
        beat()
        time.sleep(0.04)
    return saved, fails


# ── Procesamiento de un modelo ───────────────────────────────────────────
def fetch_page(pg, dd, page):
    return safe_eval(pg, JS_PAGE, {"line": dd, "cls": PRODUCT_CLASS, "page": page},
                     default=None, what=f"GetProductPageList p{page}")


def process_model(pg, ctx, name, dd, parts, model_rows, errores, done_models, model_attempts):
    """Procesa un modelo completo. Devuelve loaded (bool): si cargó la página 1.
    Nunca lanza."""
    nuevos, img_fails = 0, 0

    # Página 1 con recuperación de sesión
    r = None
    for tries in range(3):
        r = fetch_page(pg, dd, 1)
        if r and r.get("success"):
            break
        log(f"   ↻ {name}: recarga/recupera sesión ({tries + 1}/3)...")
        ensure_accessories(pg)
    if not (r and r.get("success")):
        log(f"   ❌ {name}: no cargó la página 1 tras 3 intentos.")
        return False

    total = int(r.get("total", 0))
    n_pages = max(1, math.ceil(total / PAGE_SIZE))
    if MAX_PAGES:
        n_pages = min(n_pages, MAX_PAGES)
    log(f"   {name}: total={total} repuestos en {n_pages} página(s)")

    for page in range(1, n_pages + 1):
        beat()
        rr = r if page == 1 else fetch_page(pg, dd, page)
        if not (rr and rr.get("success")):
            log(f"   ⚠️  {name} pág {page}/{n_pages}: fallo de carga → página saltada")
            errores.append({"codigo": "-", "tipo": "pagina_fallo", "detalle": f"{name} p{page}"})
            continue
        try:
            rows = json.loads(rr["rows"])
        except Exception:
            rows = []
        for it in rows:
            try:
                code = str(it.get("PRODUCTNUMBER", "")).strip()
                if not code:
                    errores.append({"codigo": "(vacío)", "tipo": "sin_codigo",
                                    "detalle": str(it.get("PRODUCTID", ""))})
                    continue
                pid = it.get("PRODUCTID")
                model_rows.append([name, code])
                beat()
                if code in parts:
                    if name not in parts[code]["modelos"]:
                        parts[code]["modelos"].append(name)
                    continue
                moneda = re.sub(r"\s+", " ",
                                f"{it.get('ISOCURRENCYCODE','')} {it.get('CURRENCYSYMBO','')}").strip()
                entry = {
                    "nombre": str(it.get("SHOWNAME", "")).strip(),
                    "precio": it.get("SHOWPRICE", ""),
                    "moneda": moneda,
                    "modelos": [name],
                    "nimg": 0,
                    "incidencia": "",
                }
                imgs, fails = [], []
                if pid:
                    ir = safe_eval(pg, JS_IMAGES, [pid], default={}, what=f"imgs {code}")
                    data = (ir or {}).get("data") or {}
                    urls = data.get(pid)
                    if urls is None and data:
                        urls = next(iter(data.values()))
                    imgs, fails = download_images(ctx, code, urls or [])
                entry["nimg"] = len(imgs)
                if fails:
                    img_fails += len(fails)
                    entry["incidencia"] = "* " + "; ".join(f"img{f[0]}:{f[2]}" for f in fails)
                    for f in fails:
                        errores.append({"codigo": code, "tipo": "img_fallo",
                                        "detalle": f"img{f[0]} {f[2]}"})
                parts[code] = entry
                nuevos += 1
                time.sleep(DELAY)
            except Exception as e:
                cod = str(it.get("PRODUCTNUMBER", "?"))
                log(f"   ⚠️  repuesto {cod}: {str(e)[:90]} → saltado")
                errores.append({"codigo": cod, "tipo": "excepcion_parte", "detalle": str(e)[:110]})
                continue
        log(f"   {name}: pág {page}/{n_pages} ✓ | únicos acumulados={len(parts)}")
        save_ckpt(parts, model_rows, done_models, errores, model_attempts)  # checkpoint parcial

    # Verificación del modelo
    sin_codigo = sum(1 for e in errores if e["tipo"] == "sin_codigo")
    log(f"   ✔ VERIFICACIÓN {name}: +{nuevos} nuevos | imgs fallidas={img_fails} | "
        f"sin_código(acum)={sin_codigo}")
    return True


def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    parts, model_rows, done_models, errores, model_attempts = load_ckpt()
    if parts:
        log(f"↻ Reanudando: {len(parts)} repuestos, {len(done_models)} modelos hechos, "
            f"{len(errores)} incidencias.")

    threading.Thread(target=_watchdog, daemon=True).start()
    log(f"🛡  Watchdog activo: salida si {WATCHDOG_S}s sin progreso.")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            SESSION_DIR, headless=True, viewport={"width": 1400, "height": 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        if not ensure_accessories(pg):
            log("❌ No se pudo abrir Accessories (login/selector). Abortando.")
            _watchdog_stop[0] = True
            ctx.close()
            return

        models = safe_eval(pg, JS_MODELS, default=[], what="lista de modelos")
        if not models:
            log("❌ No se detectaron modelos. Abortando.")
            _watchdog_stop[0] = True
            ctx.close()
            return
        log(f"📋 {len(models)} modelos detectados.")
        if MAX_MODELS:
            models = models[:MAX_MODELS]
            log(f"   (limitado a {len(models)} para esta corrida)")

        consecutive_fail = 0
        for mi, m in enumerate(models, 1):
            name, dd = m["name"], m["dd"]
            if dd in done_models:
                log(f"  [{mi}/{len(models)}] {name}: ya hecho, saltando.")
                continue
            beat()
            log(f"  ▶ [{mi}/{len(models)}] {name}")
            loaded = False
            try:
                loaded = process_model(pg, ctx, name, dd, parts, model_rows,
                                       errores, done_models, model_attempts)
            except Exception as e:
                log(f"  ⚠️  modelo {name} excepción no prevista: {str(e)[:100]} → continuo")
                errores.append({"codigo": "-", "tipo": "excepcion_modelo",
                                "detalle": f"{name}: {str(e)[:90]}"})
                loaded = False

            if loaded:
                done_models.add(dd)
                consecutive_fail = 0
            else:
                model_attempts[dd] = model_attempts.get(dd, 0) + 1
                consecutive_fail += 1
                if model_attempts[dd] >= 3:
                    log(f"  ⛔ {name}: falló {model_attempts[dd]} veces → descartado (no se reintenta más).")
                    errores.append({"codigo": "-", "tipo": "modelo_descartado", "detalle": name})
                    done_models.add(dd)
                    consecutive_fail = 0

            save_ckpt(parts, model_rows, done_models, errores, model_attempts)
            write_excel(parts, model_rows, errores)
            write_errores_txt(errores)
            log(f"  💾 Guardado: {len(parts)} repuestos | {len(done_models)} modelos | "
                f"{len(errores)} incidencias")

            if consecutive_fail >= 3:
                log("🚨 3 modelos seguidos fallaron → salida para REINICIO LIMPIO (el wrapper relanza).")
                save_ckpt(parts, model_rows, done_models, errores, model_attempts)
                _watchdog_stop[0] = True
                try:
                    ctx.close()
                except Exception:
                    pass
                os._exit(3)

        # Barrido completo (solo en corrida sin límite de modelos)
        if MAX_MODELS is None and all(m["dd"] in done_models for m in models):
            try:
                with open(DONE_FLAG, "w", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S"))
                log("🏁 DONE.flag escrito — barrido completo.")
            except Exception:
                pass

        _watchdog_stop[0] = True
        ctx.close()

    write_excel(parts, model_rows, errores)
    write_errores_txt(errores)
    total_imgs = sum(p.get("nimg", 0) for p in parts.values())
    log("=" * 60)
    log(f"✅ FIN: {len(parts)} repuestos únicos | {total_imgs} imágenes | {len(errores)} incidencias")
    log(f"   Excel : {EXCEL_PATH}")
    log(f"   Imgs  : {IMG_DIR}")
    log(f"   Errores: {ERR_PATH}")
    log("=" * 60)


if __name__ == "__main__":
    main()
