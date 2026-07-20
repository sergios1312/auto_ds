import pandas as pd
df = pd.read_excel('casos_1_finalizados.xlsx')
row = df.iloc[0]
for k, v in row.items():
    if str(v) not in ('No encontrado', 'Error', 'nan', ''):
        print(f"{k}: {v}")
