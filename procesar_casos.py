import pandas as pd
import os

def procesar_casos(input_file="casos.xlsx", output_file="casos_procesados.xlsx"):
    print(f"Buscando archivo: {input_file}...")
    
    if not os.path.exists(input_file):
        print(f"Error: No se encontró el archivo '{input_file}'. Asegúrate de que esté en la misma carpeta que el script.")
        return

    try:
        # Leer solo la columna B (índice 1 o 'B') del Excel.
        # header=None se usa por si la columna no tiene un encabezado o para no perder el primer registro.
        # skiprows=1 se podría usar si sabemos que hay un encabezado a ignorar, 
        # pero para asegurar que extraemos todo, lo leemos y removemos posibles encabezados antiguos.
        
        # Leemos el archivo completo o solo column B
        # Vamos a leer asumiendo que la fila 0 puede ser un encabezado y vamos a tomar la columna B
        df = pd.read_excel(input_file, usecols="B")
        
        # Renombrar la columna a 'codigo de caso'
        df.columns = ["codigo de caso"]
        
        # Eliminar datos repetidos
        original_count = len(df)
        df = df.drop_duplicates(subset=["codigo de caso"], keep='first').reset_index(drop=True)
        final_count = len(df)
        
        print(f"Se eliminaron {original_count - final_count} registros duplicados.")
        
        # Crear nuevas columnas vacías para 'tecnico' y 'fecha'
        df["tecnico"] = ""
        df["fecha"] = ""
        
        # Guardar en un nuevo archivo Excel
        df.to_excel(output_file, index=False)
        print(f"¡Éxito! Archivo guardado como '{output_file}' con {final_count} códigos únicos.")
        
    except Exception as e:
        print(f"Ocurrió un error al procesar el archivo: {e}")

if __name__ == "__main__":
    procesar_casos()
