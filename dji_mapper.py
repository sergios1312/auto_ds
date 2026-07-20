"""
DJI Dealer System — Mapeador completo del portal (SOLO LECTURA).
================================================================
Recorre el portal autenticado partiendo de MyCase y cataloga, por página:
  - URL, título y URL final (tras redirecciones)
  - Formularios e inputs  → cómo INGRESAR / filtrar datos
  - Etiquetas de campos    → qué información se puede LEER
  - Imágenes y adjuntos/PDF descargables

Agrupa las URLs por PLANTILLA (p. ej. todos los `CaseInfo?CASEID=…` cuentan
como UNA sola plantilla) para no recorrer miles de casos idénticos.

Es deliberadamente SOLO LECTURA: navega únicamente por enlaces GET y evita
rutas peligrosas (logout, delete, submit…). Nunca envía formularios ni pulsa
botones de acción.

Salida:  output/site_map.json   (catálogo completo, legible por máquina)
         output/site_map.md     (resumen legible por humanos)

Uso:     python dji_mapper.py
"""
import asyncio
import json
import os
import sys
from collections import deque, OrderedDict
from urllib.parse import urljoin, urlparse, parse_qs
from datetime import datetime

from playwright.async_api import async_playwright

# Forzar UTF-8 en la salida (la consola de Windows usa cp1252 y rompe con emojis)
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ── Configuración ───────────────────────────────────────────────────────
BASE        = "https://dealersystem-abroad.dji.com"
HOST        = "dealersystem-abroad.dji.com"
START_PATHS = ["/en/UserCenter/MyCase", "/en/"]
SESSION_DIR = os.path.abspath("dji_session")
OUT_DIR     = os.path.abspath("output")
CONFIG_FILE = os.path.abspath("dji_config.json")

MAX_PAGES   = 150       # tope de seguridad de plantillas únicas
MAX_DEPTH   = 4         # profundidad máxima de navegación
DELAY_MS    = 700       # cortesía entre páginas (ms)
NAV_TIMEOUT = 30000     # timeout de navegación (ms)
LOGIN_WAIT  = 240000    # espera máx. para login manual / captcha (ms)

# Headless por defecto (modo sin ventana). Para ver la ventana del navegador
# al ejecutar TÚ el script en tu máquina:  set DJI_HEADLESS=0  (Windows)
HEADLESS = os.environ.get("DJI_HEADLESS", "1") != "0"

# URLs que NO se siguen: salir de sesión o acciones que muten estado.
SKIP_KEYWORDS = (
    "logout", "signout", "sign-out", "logoff", "exit",
    "delete", "remove", "drop", "cancel", "reject", "approve",
    "submit", "/save", "javascript:", "mailto:", "tel:", "#",
)
# Extensiones tratadas como adjunto/descargable.
FILE_EXTS = (
    ".pdf", ".xlsx", ".xls", ".csv", ".zip", ".rar", ".7z", ".doc", ".docx",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg",
)
DOWNLOAD_HINTS = ("download", "export", "/print", "attachment", "fileload", "getfile")


# ── JS: extrae toda la estructura relevante de la página actual ──────────
JS_SCAN = r"""
() => {
    const abs = (u) => { try { return new URL(u, location.href).href; } catch (e) { return null; } };

    // Enlaces
    const links = Array.from(document.querySelectorAll('a[href]')).map(a => ({
        href: abs(a.getAttribute('href')),
        text: (a.innerText || a.textContent || '').trim().slice(0, 80),
    })).filter(l => l.href);

    // Formularios + inputs (cómo INGRESAR datos)
    const inputInfo = (el) => ({
        tag:  el.tagName.toLowerCase(),
        type: (el.getAttribute('type') || el.tagName.toLowerCase()),
        name: el.getAttribute('name') || '',
        id:   el.id || '',
        placeholder: el.getAttribute('placeholder') || '',
        options: el.tagName.toLowerCase() === 'select'
            ? Array.from(el.options).map(o => (o.text || '').trim()).filter(Boolean).slice(0, 40)
            : undefined,
    });
    const forms = Array.from(document.querySelectorAll('form')).map(f => ({
        action: abs(f.getAttribute('action') || ''),
        method: (f.getAttribute('method') || 'get').toLowerCase(),
        id: f.id || '',
        inputs: Array.from(f.querySelectorAll('input,select,textarea')).map(inputInfo),
    }));
    const looseInputs = Array.from(document.querySelectorAll('input,select,textarea'))
        .filter(el => !el.closest('form'))
        .map(inputInfo);

    // Imágenes
    const images = Array.from(document.querySelectorAll('img[src]'))
        .map(i => abs(i.getAttribute('src')))
        .filter(Boolean);

    // Candidatos a "campo extraíble" (qué se puede LEER)
    const fields = new Set();
    document.querySelectorAll('th').forEach(th => {
        const t = (th.innerText || '').trim();
        if (t && t.length < 60) fields.add(t);
    });
    document.querySelectorAll('label').forEach(l => {
        const t = (l.innerText || '').trim();
        if (t && t.length < 60) fields.add(t);
    });
    document.querySelectorAll('dt').forEach(d => {
        const t = (d.innerText || '').trim();
        if (t && t.length < 60) fields.add(t);
    });
    // Tablas de dos columnas: <td>etiqueta</td><td>valor</td>
    document.querySelectorAll('tr').forEach(tr => {
        const tds = tr.querySelectorAll('td');
        if (tds.length === 2) {
            const k = (tds[0].innerText || '').trim();
            if (k && k.length < 60) fields.add(k);
        }
    });

    // Menús de navegación (para no perder secciones ocultas tras JS)
    const navLinks = Array.from(document.querySelectorAll('nav a[href], .menu a[href], .sidebar a[href], [class*="nav"] a[href]'))
        .map(a => abs(a.getAttribute('href'))).filter(Boolean);

    return {
        title: document.title,
        url: location.href,
        links,
        forms,
        looseInputs,
        images,
        navLinks,
        fields: Array.from(fields),
        textLen: document.body ? document.body.innerText.length : 0,
    };
}
"""


def load_credentials():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg.get("username", ""), cfg.get("password", "")
    except Exception:
        return "", ""


def tpl_key(url):
    """Clave de PLANTILLA: ruta + nombres de parámetros (sin valores)."""
    p = urlparse(url)
    qs = parse_qs(p.query)
    keys = ",".join(sorted(qs.keys()))
    return f"{p.path.lower()}?{keys}" if keys else p.path.lower()


def in_scope(url):
    """¿Debemos seguir esta URL? (mismo host, GET, no peligrosa)."""
    if not url:
        return False
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    if p.netloc and p.netloc.lower() != HOST:
        return False
    low = url.lower()
    if any(k in low for k in SKIP_KEYWORDS):
        return False
    return True


def is_download(href):
    low = href.lower()
    if any(low.split("?")[0].endswith(ext) for ext in FILE_EXTS):
        return True
    return any(h in low for h in DOWNLOAD_HINTS)


async def do_login(page, user, pwd):
    """Login automático (busca el form en iframes y en el DOM principal)."""
    if "login" not in page.url.lower():
        return True
    print("  🔐 Detectado login. Intentando autenticación automática...", flush=True)
    candidates = list(page.frames)  # incluye el frame principal
    for fr in candidates:
        try:
            user_loc = fr.locator(
                "#form-basic_UserName, input[placeholder*='ccount'], input[type='text']"
            ).first
            if await user_loc.count() == 0:
                continue
            await user_loc.fill(user, timeout=5000)
            pass_loc = fr.locator(
                "#form-basic_PassWord, input[placeholder*='assword'], input[type='password']"
            ).first
            await pass_loc.fill(pwd, timeout=5000)
            try:
                await fr.locator(
                    "button.dui-btn-primary, button[type='submit'], .login-btn, input[type='submit']"
                ).first.click(timeout=3000)
            except Exception:
                await pass_loc.press("Enter")
            break
        except Exception:
            continue
    # Esperar a abandonar el login (o que el usuario resuelva captcha a mano)
    try:
        await page.wait_for_url(lambda u: "login" not in u.lower(), timeout=LOGIN_WAIT)
        print("  ✅ Sesión iniciada.", flush=True)
        return True
    except Exception:
        ok = "login" not in page.url.lower()
        if not ok:
            print("  ⚠️  Sigue en login (¿captcha?). Resuélvelo en el navegador.", flush=True)
        return ok


async def scan_page(context, url):
    """Navega a una URL (solo lectura) y devuelve su estructura."""
    page = await context.new_page()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
        await page.wait_for_timeout(DELAY_MS)
        if "login" in page.url.lower():
            await do_login(page, *load_credentials())
            await page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
            await page.wait_for_timeout(DELAY_MS)
        data = await page.evaluate(JS_SCAN)
        data["final_url"] = page.url
        return data
    except Exception as e:
        return {"url": url, "error": str(e)}
    finally:
        try:
            await page.close()
        except Exception:
            pass


def summarize_md(meta, pages, g):
    lines = []
    lines.append(f"# Mapa del portal DJI Dealer System\n")
    lines.append(f"_Generado: {meta['generated']} — {meta['pages']} plantillas de página_\n")
    lines.append(f"\n## Plantillas de página descubiertas ({len(pages)})\n")
    lines.append("| # | Plantilla | Título | Forms | Inputs | Imgs | Adjuntos |")
    lines.append("|---|-----------|--------|-------|--------|------|----------|")
    for i, p in enumerate(pages, 1):
        if p.get("error"):
            lines.append(f"| {i} | `{p.get('template','?')}` | ⚠️ {p['error'][:40]} | - | - | - | - |")
            continue
        lines.append(
            f"| {i} | `{p['template']}` | {p.get('title','')[:40]} | "
            f"{len(p.get('forms',[]))} | {p.get('n_inputs',0)} | "
            f"{len(p.get('images',[]))} | {len(p.get('downloads',[]))} |"
        )
    lines.append(f"\n## Campos extraíbles únicos ({len(g['fields'])})\n")
    lines.append(", ".join(f"`{x}`" for x in sorted(g["fields"])) or "(ninguno)")
    lines.append(f"\n\n## Inputs / parámetros de entrada únicos ({len(g['inputs'])})\n")
    lines.append(", ".join(f"`{x}`" for x in sorted(g["inputs"])) or "(ninguno)")
    lines.append(f"\n\n## Tipos de adjuntos detectados\n")
    lines.append(", ".join(f"`{x}`" for x in sorted(g["download_exts"])) or "(ninguno)")
    return "\n".join(lines)


async def main():
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    # Overrides opcionales por CLI:  python dji_mapper.py [max_pages] [max_depth]
    global MAX_PAGES, MAX_DEPTH
    if len(sys.argv) > 1:
        MAX_PAGES = int(sys.argv[1])
    if len(sys.argv) > 2:
        MAX_DEPTH = int(sys.argv[2])

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(SESSION_DIR, exist_ok=True)

    print("=" * 64)
    print("  MAPEADOR DJI — recorrido SOLO LECTURA del portal")
    print(f"  Tope: {MAX_PAGES} plantillas | profundidad {MAX_DEPTH}")
    print("=" * 64)

    visited = set()
    pages = []
    queue = deque((urljoin(BASE, sp), 0) for sp in START_PATHS)

    # Acumuladores globales
    g = {"fields": set(), "inputs": set(), "download_exts": set()}

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            SESSION_DIR,
            headless=HEADLESS,
            args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
            no_viewport=True,
        )

        # Login inicial / verificación de sesión
        boot = context.pages[0] if context.pages else await context.new_page()
        try:
            await boot.goto(urljoin(BASE, "/en/UserCenter/MyCase"),
                            wait_until="domcontentloaded", timeout=60000)
        except Exception:
            try:
                await boot.goto(BASE, timeout=30000)
            except Exception:
                pass
        if "login" in boot.url.lower():
            await do_login(boot, *load_credentials())
        if "login" in boot.url.lower():
            print("⏳ Esperando login manual (resuelve captcha y navega a MyCase)...")
            try:
                await boot.wait_for_url("**/MyCase*", timeout=LOGIN_WAIT)
            except Exception:
                print("❌ No se completó el login. Abortando.")
                await context.close()
                return
        print("✅ Sesión activa. Iniciando recorrido...\n")
        await boot.goto("about:blank")

        # ── BFS por plantillas ────────────────────────────────────────
        while queue and len(pages) < MAX_PAGES:
            url, depth = queue.popleft()
            key = tpl_key(url)
            if key in visited:
                continue
            visited.add(key)

            data = await scan_page(context, url)

            if data.get("error"):
                pages.append({"template": key, "url": url, "error": data["error"]})
                print(f"  [{len(pages):>3}] ⚠️  {key}  ({data['error'][:50]})", flush=True)
                continue

            # Clasificar enlaces: navegables vs. descargables
            downloads, child_links = [], []
            for l in data.get("links", []):
                href = l["href"]
                if is_download(href):
                    downloads.append(href)
                    ext = os.path.splitext(urlparse(href).path)[1].lower()
                    if ext:
                        g["download_exts"].add(ext)
                elif in_scope(href):
                    child_links.append(href)

            inputs_here = []
            for f in data.get("forms", []):
                inputs_here += f.get("inputs", [])
            inputs_here += data.get("looseInputs", [])
            input_names = [i.get("name") or i.get("id") or i.get("placeholder")
                           for i in inputs_here if (i.get("name") or i.get("id") or i.get("placeholder"))]

            rec = {
                "template": key,
                "url": url,
                "final_url": data.get("final_url"),
                "title": data.get("title", ""),
                "forms": data.get("forms", []),
                "n_inputs": len(inputs_here),
                "input_names": input_names,
                "fields": data.get("fields", []),
                "images": data.get("images", []),
                "downloads": sorted(set(downloads)),
                "text_len": data.get("textLen", 0),
            }
            pages.append(rec)
            g["fields"].update(rec["fields"])
            g["inputs"].update(input_names)

            print(
                f"  [{len(pages):>3}] {key}  "
                f"(forms:{len(rec['forms'])} inputs:{rec['n_inputs']} "
                f"img:{len(rec['images'])} adj:{len(rec['downloads'])} campos:{len(rec['fields'])})",
                flush=True,
            )

            # Encolar hijos
            if depth < MAX_DEPTH:
                for href in child_links:
                    if tpl_key(href) not in visited:
                        queue.append((href, depth + 1))

        await context.close()

    # ── Guardar resultados ────────────────────────────────────────────
    meta = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "base": BASE,
        "pages": len(pages),
        "max_pages": MAX_PAGES,
        "max_depth": MAX_DEPTH,
    }
    out = {
        "meta": meta,
        "pages": pages,
        "globals": {
            "fields": sorted(g["fields"]),
            "inputs": sorted(g["inputs"]),
            "download_exts": sorted(g["download_exts"]),
        },
    }
    json_path = os.path.join(OUT_DIR, "site_map.json")
    md_path = os.path.join(OUT_DIR, "site_map.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(summarize_md(meta, pages, g))

    print("\n" + "=" * 64)
    print(f"✅ MAPEO COMPLETO: {len(pages)} plantillas de página")
    print(f"   Campos únicos     : {len(g['fields'])}")
    print(f"   Inputs únicos      : {len(g['inputs'])}")
    print(f"   Tipos de adjunto   : {sorted(g['download_exts'])}")
    print(f"   JSON  → {json_path}")
    print(f"   Resumen → {md_path}")
    print("=" * 64)


if __name__ == "__main__":
    asyncio.run(main())
