
"""
COMPARAÇÃO DE PARADAS: BUS2 x GEONATAL

Objetivo:
Comparar as paradas recuperadas do BUS2 com as paradas
municipais do GeoNatal, utilizando proximidade geográfica.

O script:
1. Carrega as duas bases CSV.
2. Valida as coordenadas.
3. Encontra a parada geograficamente mais próxima na outra base.
4. Calcula as distâncias em metros usando Haversine.
5. Classifica proximidades em 30, 50 e 100 metros.
6. Gera relatórios CSV e JSON.

IMPORTANTE:
Proximidade geográfica não comprova que duas paradas
são exatamente o mesmo ponto de embarque.
Os resultados são diagnósticos, não uma fusão das bases.
"""

import csv
import json
import math
import statistics

from pathlib import Path


# ============================================================
# CAMINHOS
# ============================================================

RAIZ = Path(__file__).resolve().parents[1]

ARQUIVO_GEONATAL = (
    RAIZ / "dados" / "paradas" / "geonatal_paradas_2025.csv"
)

PASTA_BUS2 = RAIZ / "dados" / "bus2" / "tratados"

arquivos_bus2 = sorted(
    PASTA_BUS2.glob("bus2_paradas_natal_parnamirim_*.csv")
)

if not arquivos_bus2:
    raise FileNotFoundError("CSV de paradas do BUS2 não encontrado.")

ARQUIVO_BUS2 = arquivos_bus2[-1]

DATA = ARQUIVO_BUS2.stem.rsplit("_", 1)[-1]

# ============================================================
# DISTÂNCIA GEOGRÁFICA
# ============================================================

def haversine(lat1, lon1, lat2, lon2):
    """
    Calcula a distância em metros entre duas coordenadas.
    Utiliza a fórmula de Haversine.
    """

    raio_terra = 6371000

    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return 2 * raio_terra * math.asin(math.sqrt(min(1, a)))


# ============================================================
# CARREGAMENTO DAS BASES
# ============================================================

def carregar_base(caminho, tipo):

    registros = []
    invalidos = 0

    with caminho.open(
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        leitor = csv.DictReader(arquivo)

        for linha, registro in enumerate(leitor, start=2):

            try:

                if tipo == "BUS2":
                    identificador = registro["id"]
                else:
                    identificador = registro["id_geonatal"]

                nome = registro["nome"]

                latitude = float(registro["latitude"])
                longitude = float(registro["longitude"])

                if not identificador or not nome:
                    raise ValueError("Identificador ou nome ausente.")

                if not (
                    -90 <= latitude <= 90
                    and -180 <= longitude <= 180
                ):
                    raise ValueError("Coordenadas fora dos limites.")

                registros.append({
                    "id": str(identificador),
                    "nome": str(nome),
                    "latitude": latitude,
                    "longitude": longitude
                })

            except (ValueError, KeyError, TypeError):
                invalidos += 1

    return registros, invalidos


# ============================================================
# ENCONTRAR A PARADA MAIS PRÓXIMA
# ============================================================

def encontrar_mais_proximas(origem, destino):

    resultado = []

    # Converte as coordenadas da base de destino uma única vez.
    destino_preparado = []

    for parada in destino:

        lat_rad = math.radians(parada["latitude"])
        lon_rad = math.radians(parada["longitude"])

        destino_preparado.append((
            parada,
            lat_rad,
            lon_rad,
            math.cos(lat_rad)
        ))

    for indice, parada in enumerate(origem, start=1):

        lat1 = math.radians(parada["latitude"])
        lon1 = math.radians(parada["longitude"])
        cos1 = math.cos(lat1)

        menor_distancia = float("inf")
        mais_proxima = None

        for candidata, lat2, lon2, cos2 in destino_preparado:

            dlat = lat2 - lat1
            dlon = lon2 - lon1

            a = (
                math.sin(dlat / 2) ** 2
                + cos1 * cos2 * math.sin(dlon / 2) ** 2
            )

            distancia = (
                2 * 6371000
                * math.asin(math.sqrt(min(1, a)))
            )

            if distancia < menor_distancia:

                menor_distancia = distancia
                mais_proxima = candidata

        resultado.append({
            **parada,
            "id_mais_proximo": mais_proxima["id"],
            "nome_mais_proximo": mais_proxima["nome"],
            "distancia_metros": round(menor_distancia, 2),
            "ate_30m": menor_distancia <= 30,
            "ate_50m": menor_distancia <= 50,
            "ate_100m": menor_distancia <= 100
        })

        if indice % 250 == 0:
            print(f"  Processados: {indice}/{len(origem)}")

    return resultado


# ============================================================
# RESUMO DAS PROXIMIDADES
# ============================================================

def resumir_proximidades(registros):

    distancias = [
        item["distancia_metros"]
        for item in registros
    ]

    return {
        "total_analisado": len(registros),
        "ate_30_metros": sum(
            item["ate_30m"] for item in registros
        ),
        "ate_50_metros": sum(
            item["ate_50m"] for item in registros
        ),
        "ate_100_metros": sum(
            item["ate_100m"] for item in registros
        ),
        "acima_de_100_metros": sum(
            not item["ate_100m"] for item in registros
        ),
        "distancia_media_metros": (
            round(statistics.mean(distancias), 2)
            if distancias else None
        ),
        "distancia_mediana_metros": (
            round(statistics.median(distancias), 2)
            if distancias else None
        )
    }


# ============================================================
# SALVAMENTO DOS RESULTADOS
# ============================================================

def salvar_csv(caminho, registros):

    if not registros:
        return

    with caminho.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        escritor = csv.DictWriter(
            arquivo,
            fieldnames=list(registros[0].keys())
        )

        escritor.writeheader()
        escritor.writerows(registros)


# ============================================================
# EXECUÇÃO PRINCIPAL
# ============================================================

def main():

    print("=" * 60)
    print("COMPARAÇÃO DE PARADAS: BUS2 x GEONATAL")
    print("=" * 60)

    if not ARQUIVO_GEONATAL.exists():
        raise FileNotFoundError(
            f"GeoNatal não encontrado: {ARQUIVO_GEONATAL}"
        )

    print("\nCarregando BUS2...")
    bus2, invalidos_bus2 = carregar_base(
        ARQUIVO_BUS2,
        "BUS2"
    )

    print("Carregando GeoNatal...")
    geonatal, invalidos_geonatal = carregar_base(
        ARQUIVO_GEONATAL,
        "GEONATAL"
    )

    if not bus2 or not geonatal:
        raise ValueError("Uma das bases não possui registros válidos.")

    print("\n=== BASES CARREGADAS ===")
    print("BUS2:", len(bus2))
    print("GeoNatal:", len(geonatal))
    print("Inválidos BUS2:", invalidos_bus2)
    print("Inválidos GeoNatal:", invalidos_geonatal)

    print("\nCalculando BUS2 -> GeoNatal...")
    bus2_para_geonatal = encontrar_mais_proximas(
        bus2,
        geonatal
    )

    print("\nCalculando GeoNatal -> BUS2...")
    geonatal_para_bus2 = encontrar_mais_proximas(
        geonatal,
        bus2
    )

    resumo_bus2 = resumir_proximidades(
        bus2_para_geonatal
    )

    resumo_geonatal = resumir_proximidades(
        geonatal_para_bus2
    )

    PASTA_BUS2.mkdir(parents=True, exist_ok=True)

    csv_bus2 = (
        PASTA_BUS2 /
        f"comparacao_bus2_para_geonatal_{DATA}.csv"
    )

    csv_geonatal = (
        PASTA_BUS2 /
        f"comparacao_geonatal_para_bus2_{DATA}.csv"
    )

    json_saida = (
        PASTA_BUS2 /
        f"relatorio_comparacao_bus2_geonatal_{DATA}.json"
    )

    salvar_csv(csv_bus2, bus2_para_geonatal)
    salvar_csv(csv_geonatal, geonatal_para_bus2)

    relatorio = {
        "fonte_bus2": ARQUIVO_BUS2.name,
        "fonte_geonatal": ARQUIVO_GEONATAL.name,
        "registros_bus2": len(bus2),
        "registros_geonatal": len(geonatal),
        "invalidos_bus2": invalidos_bus2,
        "invalidos_geonatal": invalidos_geonatal,
        "bus2_para_geonatal": resumo_bus2,
        "geonatal_para_bus2": resumo_geonatal,
        "criterio": (
            "Proximidade geográfica calculada por Haversine. "
            "Não representa confirmação de identidade das paradas."
        )
    }

    json_saida.write_text(
        json.dumps(
            relatorio,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 60)
    print("RESULTADO DA COMPARAÇÃO")
    print("=" * 60)

    for nome, resumo in [
        ("BUS2 -> GEONATAL", resumo_bus2),
        ("GEONATAL -> BUS2", resumo_geonatal)
    ]:

        print(f"\n=== {nome} ===")

        print("Total analisado:", resumo["total_analisado"])
        print("Até 30 metros:", resumo["ate_30_metros"])
        print("Até 50 metros:", resumo["ate_50_metros"])
        print("Até 100 metros:", resumo["ate_100_metros"])
        print("Acima de 100 metros:", resumo["acima_de_100_metros"])
        print("Distância média:", resumo["distancia_media_metros"])
        print("Distância mediana:", resumo["distancia_mediana_metros"])

    print("\n=== ARQUIVOS GERADOS ===")
    print("BUS2 -> GeoNatal:", csv_bus2)
    print("GeoNatal -> BUS2:", csv_geonatal)
    print("Relatório:", json_saida)

    print("\nComparação concluída!")


if __name__ == "__main__":
    main()
