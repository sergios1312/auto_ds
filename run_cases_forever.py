"""
Wrapper de AUTO-REINICIO para el scraper de casos (dji_cases_scraper.py).
Relanza mientras no exista DONE.flag; limpia Chrome huérfano entre intentos.
Uso:  python run_cases_forever.py
"""
import os, sys, json, time, subprocess

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "output", "casos")
CKPT = os.path.join(OUT, "checkpoint.json")
DONE = os.path.join(OUT, "DONE.flag")
SCRAPER = os.path.join(BASE, "dji_cases_scraper.py")
MAX_RESTARTS = 100
LAUNCH_TIMEOUT = 5 * 3600


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def status():
    try:
        d = json.load(open(CKPT, encoding="utf-8"))
        data = d.get("data", {})
        return len(d.get("done_tabs", [])), sum(len(v) for v in data.values())
    except Exception:
        return 0, 0


def kill_orphan_chrome():
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
             "Where-Object { $_.CommandLine -like '*dji_session*' } | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
            capture_output=True, timeout=60)
    except Exception:
        pass


def main():
    log("WRAPPER AUTO-REINICIO — casos (Technical Support + New Local Repair)")
    if os.path.exists(DONE):
        try:
            os.remove(DONE)
            log("DONE.flag previa eliminada.")
        except Exception:
            pass
    for attempt in range(1, MAX_RESTARTS + 1):
        if os.path.exists(DONE):
            break
        dt, total = status()
        log(f"▶ Lanzamiento #{attempt} | pestañas hechas={dt} | casos={total}")
        kill_orphan_chrome()
        rc, t0 = None, time.time()
        try:
            rc = subprocess.run([sys.executable, SCRAPER], cwd=BASE, timeout=LAUNCH_TIMEOUT).returncode
        except subprocess.TimeoutExpired:
            log(f"⏱ Excedió {LAUNCH_TIMEOUT}s → relanzo.")
        except Exception as e:
            log(f"⚠️ Error lanzando: {str(e)[:80]}")
        dt2, total2 = status()
        dur = int(time.time() - t0)
        log(f"  ↳ rc={rc} en {dur//60}m{dur%60:02d}s | pestañas={dt2} | casos={total2}")
        if os.path.exists(DONE):
            break
        time.sleep(20 if (dt2 == dt and total2 == total) else 5)
    dt, total = status()
    if os.path.exists(DONE):
        log(f"✅ COMPLETO: {dt} pestañas | {total} casos.")
    else:
        log(f"⚠️ Tope de reinicios sin completar. Estado: {dt} pestañas, {total} casos.")


if __name__ == "__main__":
    main()
