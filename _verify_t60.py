import os, re, sys
import pandas as pd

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

print("=" * 58)
print("VERIFICACIÓN T60")
print("=" * 58)
print(f"Hoja Repuestos       : {rep.shape[0]} filas, columnas={list(rep.columns)}")
print(f"Hoja Modelo_Repuesto : {mr.shape[0]} filas")
print(f"Hoja Errores         : {err.shape[0]} filas")

# Integridad de datos
empty_code = int(rep["Código"].isna().sum() + (rep["Código"].astype(str).str.strip() == "").sum())
empty_name = int(rep["Nombre"].isna().sum() + (rep["Nombre"].astype(str).str.strip() == "").sum())
empty_price = int(rep["Precio"].isna().sum())
dup_codes = int(rep["Código"].duplicated().sum())
print(f"\nCódigos vacíos       : {empty_code}")
print(f"Nombres vacíos       : {empty_name}")
print(f"Precios vacíos       : {empty_price}")
print(f"Códigos duplicados   : {dup_codes}  (debe ser 0 por dedup)")
print(f"Precio min/max       : {rep['Precio'].min()} / {rep['Precio'].max()}")

# Imágenes en disco
files = [f for f in os.listdir(IMG) if os.path.isfile(os.path.join(IMG, f))]
sizes = [os.path.getsize(os.path.join(IMG, f)) for f in files]
broken = [f for f in files if not valid_img(os.path.join(IMG, f))]
empties = [f for f in files if os.path.getsize(os.path.join(IMG, f)) < 200]
print(f"\nImágenes en disco    : {len(files)}")
print(f"Tamaño total         : {sum(sizes)/1024/1024:.1f} MB")
print(f"Tamaño medio         : {sum(sizes)/len(sizes)/1024:.0f} KB" if sizes else "—")
print(f"Imágenes ROTAS       : {len(broken)}  {broken[:5]}")
print(f"Imágenes VACÍAS(<200): {len(empties)}  {empties[:5]}")

# Cruce: N_Imágenes del Excel vs archivos reales por código
mismatches = []
for _, row in rep.iterrows():
    pref = safe(row["Código"])
    pat = re.compile("^" + re.escape(pref) + r"_\d+\.")
    actual = sum(1 for f in files if pat.match(f))
    if actual != int(row["N_Imágenes"]):
        mismatches.append((row["Código"], int(row["N_Imágenes"]), actual))
print(f"\nCruce N_Imágenes vs disco: {len(mismatches)} discrepancias")
for m in mismatches[:8]:
    print("   ", m)

con_img = int((rep["N_Imágenes"] > 0).sum())
sin_img = int((rep["N_Imágenes"] == 0).sum())
print(f"\nRepuestos con imagen : {con_img}")
print(f"Repuestos SIN imagen : {sin_img}  (la API no devolvió foto para ellos)")
print(f"Suma N_Imágenes      : {int(rep['N_Imágenes'].sum())}  (vs {len(files)} archivos)")

print("\n--- Muestra (primeras 5 filas) ---")
print(rep[["Código", "Nombre", "Precio", "Moneda", "Modelos", "N_Imágenes"]].head().to_string())
