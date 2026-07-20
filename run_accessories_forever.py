"""
Wrapper de AUTO-REINICIO para el scraper de repuestos.
=======================================================
Objetivo: que el barrido NUNCA se quede estancado sin avanzar.

Relanza dji_accessories_scraper.py mientras no exista la bandera de
finalización (DONE.flag). Si el scraper muere, lo corta el watchdog, o se
cuelga, este wrapper:
  · limpia cualquier Chrome huérfano del perfil dji_session,
  · vuelve a lanzarlo (reanuda desde checkpoint.json),
  · con un tope de reinicios y timeout duro por lanzamiento.

Uso:  python run_accessories_forever.py
"""
import os
import sys
import json
import time
import subprocess

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "output", "repuestos")
CKPT = os.path.join(OUT, "checkpoint.json")
DONE = os.path.join(OUT, "DONE.flag")
SCRAPER = os.path.join(BASE, "dji_accessories_scraper.py")

MAX_RESTARTS = 100
LAUNCH_TIMEOUT = 6 * 3600   # tope duro por lanzamiento (s)


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def status():
    try:
        d = json.load(open(CKPT, encoding="utf-8"))
        return len(d.get("done_models", [])), len(d.get("parts", {}))
    except Exception:
        return 0, 0


def kill_orphan_chrome():
    """Mata Chrome que tenga bloqueado el perfil dji_session (evita lock)."""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
             "Where-Object { $_.CommandLine -like '*dji_session*' } | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
            capture_output=True, timeout=60)
    except Exception as e:
        log(f"(no se pudo limpiar Chrome huérfano: {str(e)[:60]})")


def main():
    log("=" * 56)
    log("WRAPPER AUTO-REINICIO — barrido completo de repuestos")
    log("=" * 56)

    # Bandera previa: en un barrido nuevo, eliminar DONE.flag obsoleta.
    if os.path.exists(DONE):
        try:
            os.remove(DONE)
            log("DONE.flag previa eliminada (barrido nuevo).")
        except Exception:
            pass

    for attempt in range(1, MAX_RESTARTS + 1):
        if os.path.exists(DONE):
            break
        dm, pc = status()
        log(f"▶ Lanzamiento #{attempt} | modelos hechos={dm} | repuestos={pc}")
        kill_orphan_chrome()
        rc = None
        t0 = time.time()
        try:
            rc = subprocess.run(
                [sys.executable, SCRAPER], cwd=BASE, timeout=LAUNCH_TIMEOUT
            ).returncode
        except subprocess.TimeoutExpired:
            log(f"⏱ Lanzamiento excedió {LAUNCH_TIMEOUT}s → se corta y se relanza.")
        except Exception as e:
            log(f"⚠️ Error lanzando el scraper: {str(e)[:80]}")
        dm2, pc2 = status()
        dur = int(time.time() - t0)
        log(f"  ↳ terminó rc={rc} en {dur//60}m{dur%60:02d}s | modelos={dm2} | repuestos={pc2}")

        if os.path.exists(DONE):
            break

        # Si no avanzó NADA en este lanzamiento, esperar un poco más antes de reintentar
        if dm2 == dm and pc2 == pc:
            log("  (sin avance este lanzamiento; espera 20s antes de reintentar)")
            time.sleep(20)
        else:
            time.sleep(5)

    dm, pc = status()
    if os.path.exists(DONE):
        log("=" * 56)
        log(f"✅ BARRIDO COMPLETO: {dm} modelos | {pc} repuestos únicos.")
        log("=" * 56)
    else:
        log("=" * 56)
        log(f"⚠️ Tope de {MAX_RESTARTS} reinicios alcanzado sin completar. "
            f"Estado: {dm} modelos, {pc} repuestos. Revisar manualmente.")
        log("=" * 56)


if __name__ == "__main__":
    main()
