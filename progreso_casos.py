"""Visor de progreso del barrido de CASOS.  python progreso_casos.py"""
import os, sys, json, time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "output", "casos")
CKPT = os.path.join(OUT, "checkpoint.json")
DONE = os.path.join(OUT, "DONE.flag")
TARGETS = {"Technical Support": 475, "New Local Repair": 689}
TOTAL = sum(TARGETS.values())


def bar(done, tot):
    pct = (done * 100 // tot) if tot else 0
    return "█" * (pct // 4) + "░" * (25 - pct // 4), pct


def main():
    if not os.path.exists(CKPT):
        print("Aún no hay checkpoint.")
        return
    d = json.load(open(CKPT, encoding="utf-8"))
    data = d.get("data", {})
    errs = len(d.get("errores", []))
    age = time.time() - os.path.getmtime(CKPT)
    estado = ("🏁 COMPLETADO" if os.path.exists(DONE)
              else "✅ ACTIVO" if age < 180 else f"⚠️ sin cambios hace {int(age)}s")
    total_done = sum(len(v) for v in data.values())
    b, pct = bar(total_done, TOTAL)
    print("=" * 50)
    print("   PROGRESO — Casos (My Case)")
    print("=" * 50)
    print(f"   [{b}] {pct}%")
    for k, tot in TARGETS.items():
        print(f"   {k:20s}: {len(data.get(k, [])):4d} / {tot}")
    print(f"   TOTAL              : {total_done} / {TOTAL}")
    print(f"   Incidencias        : {errs}")
    print(f"   Última actualización: hace {int(age)}s")
    print(f"   Estado             : {estado}")
    print("=" * 50)
    print(f"   Excel: {os.path.join(OUT, 'casos_info.xlsx')}")


if __name__ == "__main__":
    main()
