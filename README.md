# 🔍 Auto_DS — Extractor y Scraper Automatizado para DJI Dealer System

Este proyecto es una aplicación de escritorio diseñada para automatizar la recopilación, mapeo y análisis de datos desde el portal oficial **DJI Dealer System**. A través de una interfaz gráfica (GUI) intuitiva en Tkinter y el uso de **Playwright**, los usuarios pueden extraer registros masivos de órdenes de reparación y consultas de garantías de drones DJI en cuestión de segundos, exportando la información a archivos Excel.

---

## 🚀 Características Clave

* **Soporte de Extracción para Múltiples Flujos de Caso:**
  * **Casos de Reparación (Normal):** Automatiza la apertura y captura de datos desde las órdenes oficiales de reparación imprimibles (`PrintRepairOrder?caseNo=...`), extrayendo fechas de ingreso, números de serie, contactos del cliente y estados.
  * **Casos de Consulta (Consult):** Extrae datos de la vista interactiva de información del caso (`CaseInfo?CASEID=...`), ideal para comprobar estados de componentes específicos y listados de repuestos retornados.
* **Extracción Inteligente por Inyección de JS (`JS_FIELD`):** Debido a que la web objetivo carece de atributos CSS estáticos y consistentes (los IDs cambian o son dinámicos), se diseñó un buscador de campos en JavaScript que localiza etiquetas de texto específicas dentro del DOM y extrae recursivamente el valor del contenedor contiguo (hermano o celda vecina `td`).
* **Interfaz Gráfica Multihilo (GUI):** Panel interactivo construido en Tkinter que permite:
  * Elegir el tipo de consulta.
  * Cargar un archivo Excel con la lista de códigos de casos a extraer.
  * Monitorear el progreso en tiempo real con barras y cuadros de log descriptivos.
  * Ejecutar el scraping en segundo plano (`threading.Thread`) para evitar congelamientos de la ventana del sistema.
* **Mapeo Automático de Datos:** Limpia y renombra las columnas raw extraídas a nombres de campos contables estandarizados mediante pandas.

---

## 🛠️ Stack Tecnológico

* **Automatización Web**: Playwright (ejecutando Chromium en modo headless/headed).
* **Interfaz de Usuario**: Tkinter (librería nativa de GUI en Python) junto con `ttk` para estilos visuales.
* **Procesamiento de Datos**: Python, pandas y openpyxl.
* **Portabilidad y Distribución**: Diseñado para ser compilado con `PyInstaller` en un ejecutable `.exe` portátil de Windows sin dependencias externas.

---

## 📐 Estructura de Scripts Principales

| Archivo | Rol e Implementación |
| :--- | :--- |
| [`dji_extractor_gui.py`](file:///d:/proyectos/auto_ds/dji_extractor_gui.py) | Punto de entrada. Orquesta la UI de Tkinter, lee los parámetros seleccionados y lanza el hilo del scraper de forma asíncrona. |
| [`dji_cases_scraper.py`](file:///d:/proyectos/auto_ds/dji_cases_scraper.py) | Lógica de Playwright para iniciar sesión, navegar por las URLs y ejecutar scripts de extracción JavaScript personalizados. |
| [`dji_mapper.py`](file:///d:/proyectos/auto_ds/dji_mapper.py) | Mapea las claves extraídas de la UI del Dealer System a columnas estructuradas para el negocio. |
| [`run_cases_forever.py`](file:///d:/proyectos/auto_ds/run_cases_forever.py) | Script auxiliar CLI para procesar interminablemente colas de casos pendientes en lote con políticas de reintento. |

---

## 🧠 Habilidades Técnicas & Aprendizajes

* **Scraping Robusto en Plataformas Corporativas**: Estrategias para evadir bloqueos por velocidad y administrar sesiones concurrentes. Uso de rutas dinámicas de navegadores de Playwright (`playwright install chromium`) empaquetados dentro de carpetas locales para lograr la total portabilidad del ejecutable.
* **Control de Asincronía en GUIs**: Uso de colas de mensajes (`queue.Queue`) para transferir estados de progreso e impresiones de logs desde el hilo de ejecución de Playwright hacia el hilo principal de Tkinter, evitando colisiones de memoria en el pintado de la interfaz.
* **Tratamiento del DOM Complejo**: Diseño de selectores XPath y selectores de texto en cascada que soportan traducciones de idioma de la web de DJI (inglés y español) sin romper los scripts de mapeo.

---

## 🔧 Instrucciones de Configuración y Uso

1. Instala Python 3.11+.
2. Instala las dependencias y Playwright:
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```
3. Ejecuta la interfaz gráfica:
   ```bash
   python dji_extractor_gui.py
   ```
4. Carga tu archivo Excel de casos en la UI, selecciona el tipo de consulta y haz clic en **Iniciar Extracción**. Los resultados se consolidarán automáticamente en archivos Excel en la carpeta `output/`.
