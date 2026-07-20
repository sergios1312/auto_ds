import os, re, sys
import pandas as pd
from collections import Counter

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

OUT = os.path.abspath("output/repuestos")
IMG = os.path.join(OUT, "images")
XL = os.path.join(OUT, "repuestos.xlsx")


def safe(c):
    return re.sub(r'[\\/:*?"<>|]+', "_", str(c)).strip()


def valid_img(path):
    try:
        with open(path, "rb") as f:
            h = f.read(16)
    except Exception:
        return False
    return (h.startswith(b"\xff\xd8") or h.startswith(b"\x89PNG") or
            h[:6] in (b"GIF87a", b"GIF89a") or (len(h) >= 12 and h[8:12] == b"WEBP") or
            h.startswith(b"BM"))


rep = pd.read_excel(XL, sheet_name="Repuestos")
mr = pd.read_excel(XL, sheet_name="Modelo_Repuesto")
err = pd.read_excel(XL, sheet_name="Errores")

print("=" * 60)
print("VERIFICACIÓN FINAL — barrido completo")
print("=" * 60)
print(f"Hoja Repuestos       : {rep.shape[0]} repuestos únicos")
print(f"Hoja Modelo_Repuesto : {mr.shape[0]} pares modelo↔repuesto")
print(f"Hoja Errores         : {err.shape[0]} filas")
print(f"Modelos distintos    : {mr['Modelo'].nunique()}")

empty_code = int(rep["Código"].isna().sum() + (rep["Código"].astype(str).str.strip() == "").sum())
empty_name = int(rep["Nombre"].isna().sum() + (rep["Nombre"].astype(str).str.strip() == "").sum())
empty_price = int(rep["Precio"].isna().sum())
dup_codes = int(rep["Código"].duplicated().sum())
print(f"\nCódigos vacíos       : {empty_code}")
print(f"Nombres vacíos       : {empty_name}")
print(f"Precios vacíos       : {empty_price}")
print(f"Códigos duplicados   : {dup_codes}  (0 = dedup OK)")
print(f"Precio min/max       : {rep['Precio'].min()} / {rep['Precio'].max()}")

# Imágenes
files = [f for f in os.listdir(IMG) if os.path.isfile(os.path.join(IMG, f))]
sizes = [os.path.getsize(os.path.join(IMG, f)) for f in files]
broken = [f for f in files if not valid_img(os.path.join(IMG, f))]
empties = [f for f in files if os.path.getsize(os.path.join(IMG, f)) < 200]
print(f"\nImágenes en disco    : {len(files)}")
print(f"Peso total           : {sum(sizes)/1024/1024/1024:.2f} GB")
print(f"Imágenes ROTAS       : {len(broken)}  {broken[:4]}")
print(f"Imágenes VACÍAS      : {len(empties)}  {empties[:4]}")

# Cruce eficiente N_Imágenes vs disco
pref_count = Counter()
pat = re.compile(r"^(.*)_\d+\.[^.]+$")
no_match = 0
for f in files:
    m = pat.match(f)
    if m:
        pref_count[m.group(1)] += 1
    else:
        no_match += 1
mismatches = []
for _, row in rep.iterrows():
    pref = safe(row["Código"])
    actual = pref_count.get(pref, 0)
    if actual != int(row["N_Imágenes"]):
        mismatches.append((row["Código"], int(row["N_Imágenes"]), actual))
print(f"\nArchivos sin patrón  : {no_match}")
print(f"Cruce N_Imágenes↔disco: {len(mismatches)} discrepancias")
for m in mismatches[:8]:
    print("   ", m)
print(f"Suma N_Imágenes      : {int(rep['N_Imágenes'].sum())}  (vs {len(files)} archivos)")

# Dedup payoff
multi = int((rep["N_Modelos"] > 1).sum())
maxm = int(rep["N_Modelos"].max())
ahorro = len(mr) - len(rep)
print(f"\nRepuestos en >1 modelo: {multi}")
print(f"Máx. modelos/repuesto : {maxm}")
print(f"Apariciones totales   : {len(mr)} → únicos {len(rep)} "
      f"(dedup evitó re-procesar {ahorro})")
sin_img = int((rep["N_Imágenes"] == 0).sum())
print(f"Repuestos sin imagen  : {sin_img}")

# Ejemplo de repuesto compartido
top = rep.sort_values("N_Modelos", ascending=False).iloc[0]
print(f"\nEjemplo más compartido: {top['Código']} — {str(top['Nombre'])[:35]} "
      f"→ en {top['N_Modelos']} modelos")
