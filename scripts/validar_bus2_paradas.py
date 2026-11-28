
"""
VALIDAÇÃO DA BASE DE PARADAS DO BUS2

Verifica:
- Quantidade de registros;
- IDs duplicados;
- Campos obrigatórios ausentes;
- Coordenadas inválidas;
- Coordenadas repetidas;
- Distribuição por tile;
- Limites geográficos da coleta.

Gera um relatório JSON de validação.
"""

import csv
import json
from collections import Counter
from pathlib import Path


RAIZ = Path(__file__).resolve().parents[1]
PASTA = RAIZ / "dados" / "bus2" / "tratados"

arquivos = sorted(
    PASTA.glob("bus2_paradas_natal_parnamirim_*.csv")
)

if not arquivos:
    raise FileNotFoundError("CSV do BUS2 não encontrado.")

arquivo_csv = arquivos[-1]
data = arquivo_csv.stem.rsplit("_", 1)[-1]

arquivo_relatorio = (
    PASTA / f"relatorio_coleta_bus2_{data}.json"
)

with arquivo_csv.open(
    encoding="utf-8-sig",
    newline=""
) as arquivo:
    leitor = csv.DictReader(arquivo)
    registros = list(leitor)

campos_obrigatorios = [
    "id",
    "nome",
    "latitude",
    "longitude",
    "fonte",
]

faltantes = []
coordenadas_invalidas = []
ids = Counter()
coordenadas = Counter()
tiles = Counter()

latitudes = []
longitudes = []

for indice, registro in enumerate(registros, start=2):

    for campo in campos_obrigatorios:
        if not registro.get(campo, "").strip():
            faltantes.append({
                "linha": indice,
                "campo": campo
            })

    identificador = registro.get("id", "").strip()
    if identificador:
        ids[identificador] += 1

    try:
        lat = float(registro["latitude"])
        lon = float(registro["longitude"])

        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Coordenada fora dos limites válidos.")

        latitudes.append(lat)
        longitudes.append(lon)
        coordenadas[(lat, lon)] += 1

    except (ValueError, TypeError, KeyError) as erro:
        coordenadas_invalidas.append({
            "linha": indice,
            "erro": str(erro)
        })

    tile = (
        registro.get("tile_x", ""),
        registro.get("tile_y", "")
    )
    tiles[tile] += 1

ids_duplicados = {
    identificador: quantidade
    for identificador, quantidade in ids.items()
    if quantidade > 1
}

coordenadas_repetidas = {
    str(coordenada): quantidade
    for coordenada, quantidade in coordenadas.items()
    if quantidade > 1
}

relatorio_coleta = {}
if arquivo_relatorio.exists():
    relatorio_coleta = json.loads(
        arquivo_relatorio.read_text(encoding="utf-8")
    )

resultado = {
    "arquivo_analisado": arquivo_csv.name,
    "total_registros": len(registros),
    "ids_distintos": len(ids),
    "ids_duplicados": len(ids_duplicados),
    "campos_ausentes": len(faltantes),
    "coordenadas_invalidas": len(coordenadas_invalidas),
    "coordenadas_distintas": len(coordenadas),
    "registros_com_coordenadas_repetidas": (
        sum(coordenadas.values()) - len(coordenadas)
    ),
    "tiles_com_paradas": len(tiles),
    "tiles_sem_paradas": (
        relatorio_coleta.get("tiles_processados", 0) - len(tiles)
    ),
    "limites_geograficos": {
        "latitude_minima": min(latitudes) if latitudes else None,
        "latitude_maxima": max(latitudes) if latitudes else None,
        "longitude_minima": min(longitudes) if longitudes else None,
        "longitude_maxima": max(longitudes) if longitudes else None,
    },
    "ids_duplicados_detalhes": ids_duplicados,
    "campos_ausentes_detalhes": faltantes,
    "coordenadas_invalidas_detalhes": coordenadas_invalidas,
    "tiles": {
        f"x={x}, y={y}": quantidade
        for (x, y), quantidade in sorted(tiles.items())
    }
}

saida = (
    PASTA / f"relatorio_validacao_bus2_{data}.json"
)

saida.write_text(
    json.dumps(resultado, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("=" * 55)
print("VALIDAÇÃO DAS PARADAS BUS2")
print("=" * 55)

print("Arquivo:", arquivo_csv.name)
print("Registros:", len(registros))
print("IDs distintos:", len(ids))
print("IDs duplicados:", len(ids_duplicados))
print("Campos ausentes:", len(faltantes))
print("Coordenadas inválidas:", len(coordenadas_invalidas))
print("Coordenadas distintas:", len(coordenadas))
print("Registros com coordenadas repetidas:",
      resultado["registros_com_coordenadas_repetidas"])
print("Tiles com paradas:", len(tiles))
print("Tiles sem paradas:", resultado["tiles_sem_paradas"])

print("\n=== LIMITES GEOGRÁFICOS ===")
for campo, valor in resultado["limites_geograficos"].items():
    print(f"{campo}: {valor}")

print("\nRelatório salvo em:", saida)
