"""
Detecta la URL del modal Print del sistema DJI.
Instrucciones:
  1. Espera que abra Chrome
  2. Haz login manualmente
  3. Entra a cualquier caso
  4. Haz clic en el botón Print
  5. El script imprimirá la URL automáticamente
"""
import re
import os
from playwright.sync_api import sync_playwright

SESSION_DIR = os.path.abspath("dji_user_data")

print("="*60)
print("  DETECTOR DE URL PRINT - DJI")
print("="*60)
print("Abriendo navegador...")

with sync_playwright() as p:
    context = p.chromium.launch_persistent_context(
        SESSION_DIR,
        headless=False,
        args=["--start-maximized"],
        no_viewport=True,
    )

    page = context.pages[0] if context.pages else context.new_page()

    # Escuchar cualquier nueva página/popup que se abra
    captured = []

    def on_new_page(new_page):
        url = new_page.url
        captured.append(url)
        print(f"\n{'='*60}")
        print(f"NUEVA PAGINA DETECTADA!")
        print(f"URL: {url}")
        m = re.search(r'CASEID=([A-Z0-9]+)', url)
        if m:
            caseid = m.group(1)
            patron = url.replace(caseid, '{CASEID}')
            print(f"PATRON: {patron}")
        print(f"{'='*60}\n")

    context.on("page", on_new_page)

    # Navegar al portal
    try:
        page.goto(
            "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase",
            wait_until="domcontentloaded",
            timeout=30000
        )
    except Exception:
        page.goto("https://dealersystem-abroad.dji.com/en/")

    print("\nNavegador abierto.")
    print("\nPor favor haz lo siguiente en la ventana del navegador:")
    print("  1. Si pide login, ingresa tus credenciales")
    print("  2. Entra a cualquier caso desde My Case")
    print("  3. Haz clic en el boton Print")
    print("\nEl script detectara la URL automaticamente.")
    print("Cuando termines presiona ENTER aqui para cerrar.")
    print("-"*60)

    input()  # Esperar a que el usuario presione Enter para cerrar

    if captured:
        print("\nURLs capturadas durante la sesion:")
        for u in captured:
            print(f"  {u}")
    else:
        print("\nNo se capturaron nuevas paginas.")

    context.close()

print("Listo.")
