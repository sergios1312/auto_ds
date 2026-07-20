import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox
import threading
import asyncio
import queue
import json
import os
import sys
import re
import subprocess
import pandas as pd
from datetime import datetime

# ── Rutas relativas al exe o al script ────────────────────────────────
BASE_DIR    = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "dji_config.json")
SESSION_DIR = os.path.join(BASE_DIR, "dji_session")
BROWSERS_DIR = os.path.join(BASE_DIR, "dji_browsers")
BATCH_SIZE  = 5
SAVE_EVERY  = 25

def resource_path(relative_path):
    """ Obtiene la ruta absoluta de los recursos, compatible con PyInstaller. """
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

# Solo forzar el path local si la carpeta ya existe (portabilidad activada)
if os.path.exists(BROWSERS_DIR) and os.listdir(BROWSERS_DIR):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = BROWSERS_DIR

# ── Configuración por tipo de caso ─────────────────────────────────────
CASE_TYPES_CONFIG = {
    "reparacion": {
        "label":      "Reparación (Normal)",
        "url_fn":     lambda case_no: f"https://dealersystem-abroad.dji.com/en/Print/PrintRepairOrder?caseNo={case_no}",
        "campos":     [
            "Damage Assessment & Repair Order",
            "Product",
            "Craft/Camera SN",
            "Customer Name",
            "Telephone",
            "Customer Email",
            "Dealer Contact Person",
        ],
        "rename":     {"Damage Assessment & Repair Order": "Fecha Ingreso"},
        "extractor":  "normal",  # usa JS_FIELD estándar
    },
    "consulta": {
        "label":      "Consulta (Consult)",
        "url_fn":     lambda case_no: f"https://dealersystem-abroad.dji.com/en/UserCenter/CaseInfo?hideBack=1&CASEID={case_no}&Type=0",
        "campos":     [
            "Dealer Contact Person",
            "Created Date",
            "Returned Items List",
            "SN",
        ],
        "rename":     {},
        "extractor":  "consult",  # usa extractor especial para CaseInfo
    },
}

# ── Script JS genérico (Reparación) ───────────────────────────────────
# Busca el label y devuelve el valor contiguo (td siguiente, sibling, etc.)
JS_FIELD = """
(label) => {
    const nodes = Array.from(document.querySelectorAll('*'));
    let t = nodes.find(el => el.children.length === 0 && el.innerText &&
        el.innerText.trim().replace(/:$/, '').trim() === label);
    if (t) {
        if (t.nextElementSibling && t.nextElementSibling.innerText)
            return t.nextElementSibling.innerText.trim();
        if (t.parentElement && t.parentElement.nextElementSibling &&
            t.parentElement.nextElementSibling.innerText)
            return t.parentElement.nextElementSibling.innerText.trim();
        const td = t.closest('td');
        if (td && td.nextElementSibling) return td.nextElementSibling.innerText.trim();
    }
    t = nodes.find(el => el.children.length === 0 && el.innerText &&
        el.innerText.trim().includes(label) &&
        el.innerText.trim().length < label.length + 30);
    if (t) {
        if (t.nextElementSibling && t.nextElementSibling.innerText)
            return t.nextElementSibling.innerText.trim();
        if (t.parentElement && t.parentElement.nextElementSibling &&
            t.parentElement.nextElementSibling.innerText)
            return t.parentElement.nextElementSibling.innerText.trim();
        const td = t.closest('td');
        if (td && td.nextElementSibling) return td.nextElementSibling.innerText.trim();
    }
    const tds = Array.from(document.querySelectorAll('td'));
    const tdT = tds.find(td => td.innerText &&
        td.innerText.trim().replace(/:$/, '').trim() === label);
    if (tdT && tdT.nextElementSibling) return tdT.nextElementSibling.innerText.trim();
    return null;
}
"""

# ── Script JS para Consulta (CaseInfo) ────────────────────────────────
# La página CaseInfo usa un diseño diferente:
#   - Algunos campos son "Label: Valor" en filas horizontales (ej. Dealer Contact Person)
#   - Returned Items List y SN son encabezados de columna y el valor está en la fila siguiente
JS_FIELD_CONSULT = """
(label) => {
    const allEls = Array.from(document.querySelectorAll('td, th, span, div, p, label, strong, b'));
    
    // CASO ESPECIAL: Tabla (Returned Items List y SN)
    if (label === "Returned Items List" || label === "SN") {
        const allHeaders = Array.from(document.querySelectorAll('th, td'));
        const header = allHeaders.find(h => 
            h.innerText && h.innerText.trim().replace(/:$/, '').trim() === label
        );
        if (header) {
            const row = header.closest('tr');
            const table = header.closest('table');
            if (row && table) {
                const colIndex = Array.from(row.children).indexOf(header);
                const allRows = Array.from(table.querySelectorAll('tr'));
                const headerRowIndex = allRows.indexOf(row);
                // Buscar el valor en la fila de abajo
                for (let i = 1; i <= 2; i++) {
                    const nextRow = allRows[headerRowIndex + i];
                    if (nextRow) {
                        const cells = nextRow.querySelectorAll('td');
                        if (cells.length > colIndex) {
                            const val = cells[colIndex].innerText.trim();
                            if (val && val !== "SN" && val !== "Returned Items List") return val;
                        }
                    }
                }
            }
        }
    }

    // CASO NORMAL: Diseño Horizontal (Label: Valor) para los demás campos
    const exactTd = allEls.find(el =>
        el.innerText && el.innerText.trim().replace(/:$/, '').trim() === label
    );
    if (exactTd) {
        if (exactTd.nextElementSibling && exactTd.nextElementSibling.innerText) {
            const val = exactTd.nextElementSibling.innerText.trim();
            if (val !== "SN") return val;
        }
        if (exactTd.parentElement && exactTd.parentElement.nextElementSibling) {
            return exactTd.parentElement.nextElementSibling.innerText.trim();
        }
    }
    return null;
}
"""


def extraer_fecha(texto):
    if not texto or str(texto).strip() in ("", "No encontrado", "Error", "Error de red"):
        return texto
    for p in [r'\d{1,2}/\d{1,2}/\d{4}', r'\d{4}-\d{2}-\d{2}',
              r'\d{1,2}-\d{1,2}-\d{4}', r'[A-Za-z]+ \d{1,2},? \d{4}']:
        m = re.search(p, str(texto))
        if m:
            return m.group(0)
    return texto


# ── Extracción ────────────────────────────────────────────────────────
async def auto_login(page, username, password):
    if "login" not in page.url.lower():
        return
    try:
        await page.wait_for_selector("input[type='text'], input[name*='account']", timeout=5000)
        await page.fill("input[type='text'], input[name*='account']", username)
        await page.fill("input[type='password']", password)
        await page.click("button[type='submit'], input[type='submit']")
        await page.wait_for_timeout(3000)
    except Exception:
        pass


async def procesar_caso(context, case_no, username, password, case_type):
    """
    Procesa un caso según su tipo (reparacion o consulta).
    Selecciona URL, campos y script JS adecuados.
    """
    cfg    = CASE_TYPES_CONFIG[case_type]
    campos = cfg["campos"]
    url    = cfg["url_fn"](case_no)
    js     = JS_FIELD_CONSULT if cfg["extractor"] == "consult" else JS_FIELD

    page  = await context.new_page()
    datos = {"Casos": case_no}
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2000)
        if "login" in page.url.lower():
            await auto_login(page, username, password)
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2000)

        for campo in campos:
            try:
                val = await page.evaluate(js, campo)
                datos[campo] = val.strip() if val else "No encontrado"
            except Exception:
                datos[campo] = "Error"

        # Post-proceso específico por tipo
        if case_type == "reparacion":
            key = "Damage Assessment & Repair Order"
            if key in datos:
                datos[key] = extraer_fecha(datos[key])

    except Exception:
        for campo in campos:
            datos.setdefault(campo, "Error de red")
    finally:
        try:
            await page.close()
        except Exception:
            pass
    return datos


async def asegurar_navegador(log_q):
    """Verifica si el navegador está disponible, si no, intenta instalarlo localmente."""
    from playwright.async_api import async_playwright
    
    # 1. Intentar ver si el navegador ya funciona (en el sistema o local)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            await browser.close()
            return True
    except Exception:
        log_q.put({"type": "log", "text": "🌐 Navegador no detectado en el sistema."})

    # 2. Si no funciona, intentar instalarlo en la carpeta local del proyecto
    log_q.put({"type": "log", "text": "⏳ Descargando Chromium local (solo la primera vez)..."})
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = BROWSERS_DIR
    os.makedirs(BROWSERS_DIR, exist_ok=True)
    
    try:
        # Usar la API interna para evitar llamar al .exe recursivamente
        from playwright.__main__ import main
        import sys as sys_orig
        
        # Guardar argv original y simular llamada de instalación
        old_argv = sys_orig.argv
        sys_orig.argv = ["playwright", "install", "chromium"]
        try:
            main()
        except SystemExit:
            pass # Playwright suele llamar a exit() al terminar
        finally:
            sys_orig.argv = old_argv
            
        log_q.put({"type": "log", "text": "✅ Navegador instalado en 'dji_browsers'."})
        return True
    except Exception as e:
        log_q.put({"type": "error", "text": f"❌ Error instalando navegador: {e}"})
        return False


async def run_extraction(excel_path, username, password, log_q, stop_event, case_type):
    from playwright.async_api import async_playwright

    # Asegurar que el navegador existe antes de empezar
    if not await asegurar_navegador(log_q):
        return

    cfg    = CASE_TYPES_CONFIG[case_type]
    campos = cfg["campos"]
    rename = cfg["rename"]

    df_full = pd.read_excel(excel_path)

    # Lógica de detección inteligente de la columna de casos
    col_match = None
    
    # 1. Si solo hay una columna, asumimos que es esa
    if len(df_full.columns) == 1:
        col_match = df_full.columns[0]
    
    # 2. Si no, buscar una columna llamada "Casos" (o similar)
    if not col_match:
        col_match = next((c for c in df_full.columns if c.strip().lower() == "casos"), None)
        
    # 3. Si no, buscar una columna cuyos valores empiecen por CAS-, FWR- o WRC-
    if not col_match:
        for col in df_full.columns:
            # Revisar los primeros 3 valores no nulos para detectar el patrón
            sample = df_full[col].dropna().head(3).astype(str).tolist()
            for val in sample:
                v = val.strip().upper()
                if v.startswith("CAS") or v.startswith("FWR") or v.startswith("WRC"):
                    col_match = col
                    break
            if col_match: break

    if col_match is None:
        log_q.put({"type": "error",
                   "text": f"❌ No se pudo identificar la columna de casos.\n"
                           f"   Asegúrate de que la columna se llame 'Casos' o contenga códigos válidos.\n"
                           f"   Columnas detectadas: {list(df_full.columns)}"})
        return

    casos = df_full[col_match].dropna().astype(str).tolist()
    total = len(casos)
    log_q.put({"type": "log", "text": f"🔎 Columna detectada: '{col_match}'"})

    output_file = os.path.join(
        os.path.dirname(excel_path),
        f"resultado_{case_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    )

    log_q.put({"type": "total", "value": total})
    log_q.put({"type": "log",   "text":  f"📋 {total} casos ({cfg['label']}). Abriendo navegador..."})
    os.makedirs(SESSION_DIR, exist_ok=True)
    resultados = []

    async with async_playwright() as pw:
        log_q.put({"type": "log", "text": "🌐 Iniciando Chromium..."})
        context = await pw.chromium.launch_persistent_context(
            SESSION_DIR, headless=False,
            args=["--start-maximized", "--no-sandbox"], no_viewport=True,
        )
        log_q.put({"type": "log", "text": "✅ Navegador abierto."})

        anchor = context.pages[0] if context.pages else await context.new_page()

        try:
            await anchor.goto(
                "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase",
                wait_until="domcontentloaded", timeout=60000)
        except Exception:
            try:
                await anchor.goto("https://dealersystem-abroad.dji.com/en/", timeout=30000)
            except Exception:
                pass

        if "login" in anchor.url.lower():
            log_q.put({"type": "log", "text": "🔐 Iniciando sesión automáticamente..."})
            await auto_login(anchor, username, password)
            try:
                await anchor.wait_for_url("**/MyCase*", timeout=60000)
            except Exception:
                pass

        if "MyCase" not in anchor.url:
            log_q.put({"type": "log", "text": "⏳ Inicia sesión en el navegador y navega a 'My Case'."})
            try:
                await anchor.wait_for_url("**/MyCase*", timeout=300000)
            except Exception:
                log_q.put({"type": "error", "text": "❌ Tiempo agotado esperando login."})
                await context.close()
                return

        log_q.put({"type": "log", "text": "✅ Sesión activa. Extrayendo casos..."})
        await anchor.goto("about:blank")

        for lote_i in range(0, total, BATCH_SIZE):
            if stop_event.is_set():
                log_q.put({"type": "log", "text": "⏹ Detenido por el usuario."})
                break

            lote = casos[lote_i: lote_i + BATCH_SIZE]
            tareas = [procesar_caso(context, c, username, password, case_type) for c in lote]
            lote_res = await asyncio.gather(*tareas, return_exceptions=True)

            for item in lote_res:
                if isinstance(item, Exception):
                    resultados.append({"Casos": "Error", **{c: "Error" for c in campos}})
                    continue
                resultados.append(item)
                idx = len(resultados)
                ok  = sum(1 for k, v in item.items()
                          if k != "Casos" and v not in ("No encontrado", "Error", "Error de red", None, ""))
                log_q.put({"type": "progress", "current": idx})
                log_q.put({"type": "log",
                           "text": f"  [{idx:>3}/{total}] {item['Casos']} → {ok}/{len(campos)} campos"})

            if len(resultados) % SAVE_EVERY < BATCH_SIZE or len(resultados) >= total:
                col_order = ["Casos"] + campos
                df_out = pd.DataFrame(resultados)
                for col in col_order:
                    if col not in df_out.columns:
                        df_out[col] = "No encontrado"
                try:
                    df_out[col_order].rename(columns=rename).to_excel(output_file, index=False)
                    log_q.put({"type": "log", "text": f"  💾 Guardado: {len(resultados)}/{total}"})
                except Exception:
                    pass

        try:
            await anchor.close()
        except Exception:
            pass
        await context.close()

    log_q.put({"type": "done", "file": output_file, "total": len(resultados)})


# ── GUI ───────────────────────────────────────────────────────────────
class App:
    def __init__(self, root):
        self.root = root
        self.root.title("DJI Case Extractor")
        
        # Cargar icono de la ventana
        try:
            icon_path = resource_path("jesus.ico")
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception:
            pass

        self.root.resizable(False, False)
        self.root.configure(bg="#1e1e2e")
        self.log_q    = queue.Queue()
        self.stop_evt = threading.Event()
        self.running  = False
        self.total    = 0
        self.output_file = None
        self._build_ui()
        self._load_config()
        self._poll()

    def _build_ui(self):
        BG, BG2, FG, ACC, BTN = "#1e1e2e", "#2a2a3e", "#cdd6f4", "#89b4fa", "#313244"
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TProgressbar", troughcolor=BG2, background=ACC, thickness=16)

        tk.Label(self.root, text="🛸  DJI Case Extractor", bg=BG, fg=ACC,
                 font=("Segoe UI", 16, "bold")).pack(pady=(18, 4))

        # ── Tipo de caso ──────────────────────────────────────────────
        ft = tk.LabelFrame(self.root, text=" Tipo de Caso ", bg=BG, fg=FG,
                           font=("Segoe UI", 9), bd=1, relief="groove")
        ft.pack(fill="x", padx=14, pady=6)

        self.var_type = tk.StringVar(value="reparacion")

        for key, cfg in CASE_TYPES_CONFIG.items():
            tk.Radiobutton(
                ft, text=cfg["label"], variable=self.var_type, value=key,
                bg=BG, fg=FG, selectcolor=BG2,
                activebackground=BG, activeforeground=ACC,
                font=("Segoe UI", 9), cursor="hand2"
            ).pack(anchor="w", padx=12, pady=2)

        # Descripción dinámica de campos
        self.lbl_campos = tk.Label(ft, text="", bg=BG, fg="#a6adc8",
                                   font=("Segoe UI", 8), wraplength=340, justify="left")
        self.lbl_campos.pack(anchor="w", padx=14, pady=(0, 6))
        self.var_type.trace_add("write", self._update_campos_label)
        self._update_campos_label()

        # ── Credenciales ──────────────────────────────────────────────
        fc = tk.LabelFrame(self.root, text=" Credenciales DJI ", bg=BG, fg=FG,
                           font=("Segoe UI", 9), bd=1, relief="groove")
        fc.pack(fill="x", padx=14, pady=6)
        tk.Label(fc, text="Usuario:", bg=BG, fg=FG, font=("Segoe UI", 9)).grid(
            row=0, column=0, sticky="e", padx=8, pady=4)
        self.var_user = tk.StringVar()
        tk.Entry(fc, textvariable=self.var_user, width=30, bg=BG2, fg=FG,
                 insertbackground=FG, font=("Segoe UI", 9)).grid(row=0, column=1, padx=4)
        tk.Label(fc, text="Contraseña:", bg=BG, fg=FG, font=("Segoe UI", 9)).grid(
            row=1, column=0, sticky="e", padx=8, pady=4)
        self.var_pass = tk.StringVar()
        tk.Entry(fc, textvariable=self.var_pass, width=30, bg=BG2, fg=FG,
                 insertbackground=FG, font=("Segoe UI", 9), show="").grid(row=1, column=1, padx=4)
        tk.Button(fc, text="💾 Guardar credenciales", bg=BTN, fg=FG,
                  font=("Segoe UI", 8), relief="flat", cursor="hand2",
                  command=self._save_config).grid(row=2, column=0, columnspan=2, pady=6)

        # ── Archivo ───────────────────────────────────────────────────
        ff = tk.LabelFrame(self.root, text=" Archivo Excel (columna: Casos) ", bg=BG, fg=FG,
                           font=("Segoe UI", 9), bd=1, relief="groove")
        ff.pack(fill="x", padx=14, pady=6)
        self.var_file = tk.StringVar(value="(ningún archivo seleccionado)")
        tk.Label(ff, textvariable=self.var_file, bg=BG, fg=FG,
                 font=("Segoe UI", 8), wraplength=330).pack(side="left", padx=8, pady=6)
        tk.Button(ff, text="📁 Seleccionar...", bg=BTN, fg=FG,
                  font=("Segoe UI", 9), relief="flat", cursor="hand2",
                  command=self._browse).pack(side="right", padx=8, pady=6)

        # ── Botones ───────────────────────────────────────────────────
        fb = tk.Frame(self.root, bg=BG)
        fb.pack(pady=8)
        self.btn_start = tk.Button(fb, text="▶  INICIAR EXTRACCIÓN", bg="#40a02b", fg="white",
                                   font=("Segoe UI", 10, "bold"), relief="flat", width=22,
                                   cursor="hand2", command=self._start)
        self.btn_start.grid(row=0, column=0, padx=6)
        self.btn_stop = tk.Button(fb, text="⏹  Detener", bg="#e64553", fg="white",
                                  font=("Segoe UI", 10, "bold"), relief="flat", width=12,
                                  cursor="hand2", state="disabled", command=self._stop)
        self.btn_stop.grid(row=0, column=1, padx=6)

        # ── Progreso ──────────────────────────────────────────────────
        fp = tk.Frame(self.root, bg=BG)
        fp.pack(fill="x", padx=14, pady=4)
        self.lbl_prog = tk.Label(fp, text="0 / 0 casos", bg=BG, fg=FG, font=("Segoe UI", 9))
        self.lbl_prog.pack(anchor="w")
        self.progress = ttk.Progressbar(fp, length=440, mode="determinate")
        self.progress.pack(fill="x", pady=2)

        # ── Log ───────────────────────────────────────────────────────
        tk.Label(self.root, text="Log:", bg=BG, fg=FG,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=14)
        self.log = scrolledtext.ScrolledText(self.root, width=60, height=14,
                                              bg=BG2, fg=FG, font=("Consolas", 8),
                                              state="disabled", relief="flat")
        self.log.pack(padx=14, pady=4)

        # ── Resultado ─────────────────────────────────────────────────
        self.btn_open = tk.Button(self.root, text="📂  Abrir resultado en Excel",
                                  bg=ACC, fg="#1e1e2e", font=("Segoe UI", 9, "bold"),
                                  relief="flat", cursor="hand2", state="disabled",
                                  command=self._open_result)
        self.btn_open.pack(pady=(4, 14))

    def _update_campos_label(self, *_):
        """Actualiza el texto descriptivo de campos según el tipo seleccionado."""
        key    = self.var_type.get()
        campos = CASE_TYPES_CONFIG[key]["campos"]
        self.lbl_campos.config(text="Campos: " + ", ".join(campos))

    def _load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                cfg = json.loads(open(CONFIG_FILE, encoding="utf-8").read())
                self.var_user.set(cfg.get("username", ""))
                self.var_pass.set(cfg.get("password", ""))
                # Restaurar tipo de caso si se guardó
                saved_type = cfg.get("case_type", "reparacion")
                if saved_type in CASE_TYPES_CONFIG:
                    self.var_type.set(saved_type)
            except Exception:
                pass

    def _save_config(self):
        cfg = {
            "username":  self.var_user.get(),
            "password":  self.var_pass.get(),
            "case_type": self.var_type.get(),
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        messagebox.showinfo("Guardado", "Credenciales y tipo de caso guardados correctamente.")

    def _browse(self):
        path = filedialog.askopenfilename(
            title="Seleccionar Excel",
            filetypes=[("Excel files", "*.xlsx *.xls"), ("All files", "*.*")])
        if path:
            self.var_file.set(path)

    def _start(self):
        path = self.var_file.get()
        if not os.path.exists(path):
            messagebox.showerror("Error", "Selecciona un archivo Excel válido.")
            return
        user = self.var_user.get().strip()
        pwd  = self.var_pass.get().strip()
        if not user or not pwd:
            messagebox.showerror("Error", "Ingresa usuario y contraseña.")
            return

        case_type = self.var_type.get()

        self.stop_evt.clear()
        self.running = True
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.btn_open.config(state="disabled")
        self.progress["value"] = 0
        self._log_clear()
        self._log_append(f"▶ Iniciando ({CASE_TYPES_CONFIG[case_type]['label']})...")

        def thread_fn():
            if sys.platform == "win32":
                asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(
                    run_extraction(path, user, pwd, self.log_q, self.stop_evt, case_type))
            except Exception as e:
                self.log_q.put({"type": "error", "text": f"❌ Error inesperado: {e}"})
            finally:
                loop.close()

        threading.Thread(target=thread_fn, daemon=True).start()

    def _stop(self):
        self.stop_evt.set()
        self.btn_stop.config(state="disabled")
        self._log_append("⏹ Señal de parada enviada...")

    def _poll(self):
        try:
            while True:
                msg = self.log_q.get_nowait()
                t   = msg["type"]
                if t == "total":
                    self.total = msg["value"]
                    self.progress["maximum"] = msg["value"]
                elif t == "progress":
                    self.progress["value"] = msg["current"]
                    self.lbl_prog.config(text=f"{msg['current']} / {self.total} casos")
                elif t == "log":
                    self._log_append(msg["text"])
                elif t == "error":
                    self._log_append(msg["text"])
                    self._finish(None)
                elif t == "done":
                    self.output_file = msg["file"]
                    self._log_append(f"\n✅ Completado: {msg['total']} casos")
                    self._log_append(f"📁 {msg['file']}")
                    self._finish(msg["file"])
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _finish(self, outfile):
        self.running = False
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        if outfile and os.path.exists(outfile):
            self.btn_open.config(state="normal")

    def _log_append(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _log_clear(self):
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")

    def _open_result(self):
        if self.output_file and os.path.exists(self.output_file):
            os.startfile(self.output_file)


if __name__ == "__main__":
    root = tk.Tk()
    root.minsize(480, 620)
    App(root)
    root.mainloop()
