"""
Visor de progreso del barrido de repuestos. Ejecuta cuando quieras:
    python progreso.py
(o doble clic en ver_progreso.bat)
Lee el avance real desde checkpoint.json + carpeta de imágenes.
"""
import os
import sys
import json
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "output", "repuestos")
CKPT = os.path.join(OUT, "checkpoint.json")
IMG = os.path.join(OUT, "images")
DONE = os.path.join(OUT, "DONE.flag")
TOTAL_MODELOS = 68


def main():
    if not os.path.exists(CKPT):
        print("Aún no hay checkpoint (el barrido no ha guardado todavía).")
        return
    d = json.load(open(CKPT, encoding="utf-8"))
    done = len(d.get("done_models", []))
    parts = len(d.get("parts", {}))
    errs = len(d.get("errores", []))

    n_img, size = 0, 0
    if os.path.isdir(IMG):
        for f in os.listdir(IMG):
            p = os.path.join(IMG, f)
            if os.path.isfile(p):
                n_img += 1
                size += os.path.getsize(p)

    age = time.time() - os.path.getmtime(CKPT)
    if os.path.exists(DONE):
        estado = "🏁 COMPLETADO"
    elif age < 180:
        estado = "✅ ACTIVO (avanzando)"
    else:
        estado = f"⚠️ sin cambios hace {int(age)}s — revisar"

    pct = done * 100 // TOTAL_MODELOS
    barra = "█" * (pct // 4) + "░" * (25 - pct // 4)

    print("=" * 50)
    print("   PROGRESO — Scrape de repuestos DJI")
    print("=" * 50)
    print(f"   [{barra}] {pct}%")
    print(f"   Modelos procesados  : {done}/{TOTAL_MODELOS}")
    print(f"   Repuestos únicos    : {parts}")
    print(f"   Imágenes en disco   : {n_img}   ({size/1024/1024:.1f} MB)")
    print(f"   Incidencias         : {errs}")
    print(f"   Última actualización: hace {int(age)}s")
    print(f"   Estado              : {estado}")
    print("=" * 50)
    print(f"   Excel   : {os.path.join(OUT, 'repuestos.xlsx')}")
    print(f"   Imágenes: {IMG}")


if __name__ == "__main__":
    main()
