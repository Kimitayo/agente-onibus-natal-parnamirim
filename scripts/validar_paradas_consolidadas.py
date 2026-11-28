
"""
VALIDAÇÃO DA BASE CONSOLIDADA DE PARADAS

Confere a integridade da integração BUS2 + GeoNatal.

Verificações:
1. Quantidade total de registros.
2. Unicidade dos identificadores consolidados.
3. Preservação de todos os IDs BUS2.
4. Preservação de todos os IDs GeoNatal.
5. Integridade das correspondências fortes.
6. Preservação dos nomes e coordenadas originais.
7. Validade das coordenadas.
8. Separação dos pares que não são fortes.

Não modifica nenhum arquivo original ou consolidado.
"""

import csv
import json
import math
from collections import Counter
from pathlib import Path


# ============================================================
# 1. CAMINHOS
# ============================================================

RAIZ = Path(__file__).resolve().parents[1]
DATA = "2026-11-28"

BUS2_PATH = (
    RAIZ / "dados/bus2/tratados/"
    f"bus2_paradas_natal_parnamirim_{DATA}.csv"
)

GEONATAL_PATH = (
    RAIZ / "dados/paradas/"
    "geonatal_paradas_2025.csv"
)

PARES_PATH = (
    RAIZ / "dados/paradas/integradas/"
    f"pares_reciprocos_{DATA}.csv"
)

CONSOLIDADO_PATH = (
    RAIZ / "dados/paradas/consolidadas/"
    f"paradas_consolidadas_{DATA}.csv"
)

RELATORIO_PATH = (
    RAIZ / "dados/paradas/consolidadas/"
    f"relatorio_validacao_consolidada_{DATA}.json"
)


# ============================================================
# 2. LEITURA DOS CSVs
# ============================================================

def carregar_csv(caminho):
    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo não encontrado: {caminho}"
        )

    with caminho.open(
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:
        return list(csv.DictReader(arquivo))


# ============================================================
# 3. FUNÇÕES DE VALIDAÇÃO
# ============================================================

def verificar(condicao, descricao, erros, aprovados):

    if condicao:
        aprovados.append(descricao)
        print(f"[OK] {descricao}")
    else:
        erros.append(descricao)
        print(f"[ERRO] {descricao}")


def coordenada_valida(latitude, longitude):

    try:
        lat = float(latitude)
        lon = float(longitude)

        return (
            math.isfinite(lat)
            and math.isfinite(lon)
            and -90 <= lat <= 90
            and -180 <= lon <= 180
        )

    except (TypeError, ValueError):
        return False


# ============================================================
# 4. EXECUÇÃO
# ============================================================

def main():

    print("=" * 65)
    print("VALIDAÇÃO DA BASE CONSOLIDADA DE PARADAS")
    print("=" * 65)

    bus2 = carregar_csv(BUS2_PATH)
    geonatal = carregar_csv(GEONATAL_PATH)
    pares = carregar_csv(PARES_PATH)
    consolidado = carregar_csv(CONSOLIDADO_PATH)

    erros = []
    aprovados = []

    print("\n=== BASES CARREGADAS ===")
    print(f"BUS2: {len(bus2)}")
    print(f"GeoNatal: {len(geonatal)}")
    print(f"Pares recíprocos: {len(pares)}")
    print(f"Consolidado: {len(consolidado)}")

    # --------------------------------------------------------
    # 5. IDENTIFICADORES DAS FONTES
    # --------------------------------------------------------

    ids_bus2_originais = [r["id"] for r in bus2]
    ids_geo_originais = [r["id_geonatal"] for r in geonatal]

    ids_bus2 = [
        r["id_bus2"] for r in consolidado
        if r["id_bus2"]
    ]

    ids_geo = [
        r["id_geonatal"] for r in consolidado
        if r["id_geonatal"]
    ]

    ids_consolidados = [
        r["id_parada_consolidada"]
        for r in consolidado
    ]

    # --------------------------------------------------------
    # 6. QUANTIDADE E UNICIDADE
    # --------------------------------------------------------

    fortes = [
        r for r in consolidado
        if r["status_integracao"] == "correspondencia_forte"
    ]

    individuais_pares = [
        r for r in consolidado
        if r["status_integracao"] ==
        "mantida_individual_par_reciproco"
    ]

    individuais_sem_pares = [
        r for r in consolidado
        if r["status_integracao"] ==
        "mantida_individual_sem_par_reciproco"
    ]

    pares_fortes_origem = [
        p for p in pares
        if p["classificacao"] == "correspondencia_forte"
    ]

    total_esperado = (
        len(bus2) + len(geonatal) - len(pares_fortes_origem)
    )

    print("\n=== QUANTIDADE DE REGISTROS ===")

    verificar(
        len(consolidado) == total_esperado,
        f"Quantidade total: {len(consolidado)} "
        f"(esperado: {total_esperado})",
        erros, aprovados
    )

    verificar(
        len(ids_consolidados) == len(set(ids_consolidados)),
        "IDs consolidados sem duplicidades",
        erros, aprovados
    )

    verificar(
        len(ids_bus2) == len(set(ids_bus2)),
        "IDs BUS2 sem duplicidades",
        erros, aprovados
    )

    verificar(
        len(ids_geo) == len(set(ids_geo)),
        "IDs GeoNatal sem duplicidades",
        erros, aprovados
    )

    # --------------------------------------------------------
    # 7. PRESERVAÇÃO DOS IDS ORIGINAIS
    # --------------------------------------------------------

    verificar(
        set(ids_bus2) == set(ids_bus2_originais)
        and len(ids_bus2) == len(ids_bus2_originais),
        "Todos os 2.087 IDs BUS2 foram preservados",
        erros, aprovados
    )

    verificar(
        set(ids_geo) == set(ids_geo_originais)
        and len(ids_geo) == len(ids_geo_originais),
        "Todos os 1.865 IDs GeoNatal foram preservados",
        erros, aprovados
    )

    # --------------------------------------------------------
    # 8. VERIFICAÇÃO DAS CORRESPONDÊNCIAS FORTES
    # --------------------------------------------------------

    pares_fortes_esperados = {
        (p["id_bus2"], p["id_geonatal"])
        for p in pares_fortes_origem
    }

    pares_fortes_obtidos = {
        (r["id_bus2"], r["id_geonatal"])
        for r in fortes
    }

    verificar(
        len(fortes) == len(pares_fortes_origem),
        f"Quantidade de pares fortes: {len(fortes)}",
        erros, aprovados
    )

    verificar(
        pares_fortes_obtidos == pares_fortes_esperados,
        "Correspondências fortes iguais às da base de origem",
        erros, aprovados
    )

    verificar(
        all(
            r["id_bus2"] and r["id_geonatal"]
            for r in fortes
        ),
        "Todos os pares fortes possuem os dois identificadores",
        erros, aprovados
    )

    distancias_validas = True

    for r in fortes:

        try:
            distancia = float(
                r["distancia_correspondencia_m"]
            )

            if not 0 <= distancia <= 30:
                distancias_validas = False

        except (ValueError, TypeError):
            distancias_validas = False

    verificar(
        distancias_validas,
        "Todas as correspondências fortes respeitam o limite de 30 m",
        erros, aprovados
    )

    # --------------------------------------------------------
    # 9. VERIFICAÇÃO DOS REGISTROS INDIVIDUAIS
    # --------------------------------------------------------

    registros_individuais = (
        individuais_pares + individuais_sem_pares
    )

    verificar(
        all(
            bool(r["id_bus2"]) != bool(r["id_geonatal"])
            for r in registros_individuais
        ),
        "Registros individuais possuem somente uma fonte",
        erros, aprovados
    )

    verificar(
        all(
            r["id_par_reciproco"]
            and r["classificacao_par_reciproco"]
            for r in individuais_pares
        ),
        "Pares não fortes foram preservados individualmente",
        erros, aprovados
    )

    verificar(
        all(
            not r["id_par_reciproco"]
            for r in individuais_sem_pares
        ),
        "Registros sem par recíproco permanecem separados",
        erros, aprovados
    )

    # --------------------------------------------------------
    # 10. PRESERVAÇÃO DOS DADOS ORIGINAIS
    # --------------------------------------------------------

    bus2_por_id = {r["id"]: r for r in bus2}
    geo_por_id = {
        r["id_geonatal"]: r for r in geonatal
    }

    campos_bus2 = {
        "nome_bus2": "nome",
        "latitude_bus2": "latitude",
        "longitude_bus2": "longitude",
        "fonte_bus2": "fonte",
        "data_referencia_bus2": "data_referencia",
        "zoom_bus2": "zoom",
        "tile_x_bus2": "tile_x",
        "tile_y_bus2": "tile_y",
    }

    campos_geo = {
        "nome_geonatal": "nome",
        "latitude_geonatal": "latitude",
        "longitude_geonatal": "longitude",
        "fonte_geonatal": "fonte",
    }

    dados_preservados = True
    coordenadas_validas = True

    for r in consolidado:

        if r["id_bus2"]:

            original = bus2_por_id.get(r["id_bus2"])

            if original is None:
                dados_preservados = False
            else:
                for campo_saida, campo_origem in campos_bus2.items():

                    if r[campo_saida] != original[campo_origem]:
                        dados_preservados = False

            if not coordenada_valida(
                r["latitude_bus2"],
                r["longitude_bus2"]
            ):
                coordenadas_validas = False

        if r["id_geonatal"]:

            original = geo_por_id.get(r["id_geonatal"])

            if original is None:
                dados_preservados = False
            else:
                for campo_saida, campo_origem in campos_geo.items():

                    if r[campo_saida] != original[campo_origem]:
                        dados_preservados = False

            if not coordenada_valida(
                r["latitude_geonatal"],
                r["longitude_geonatal"]
            ):
                coordenadas_validas = False

    verificar(
        dados_preservados,
        "Nomes, coordenadas e metadados originais preservados",
        erros, aprovados
    )

    verificar(
        coordenadas_validas,
        "Todas as coordenadas são válidas",
        erros, aprovados
    )

    # --------------------------------------------------------
    # 11. CONFERÊNCIA DA DISTRIBUIÇÃO
    # --------------------------------------------------------

    distribuicao = Counter(
        r["status_integracao"]
        for r in consolidado
    )

    print("\n=== DISTRIBUIÇÃO FINAL ===")

    for status, quantidade in sorted(distribuicao.items()):
        print(f"{status}: {quantidade}")

    verificar(
        len(individuais_pares) ==
        2 * (
            len(pares) - len(pares_fortes_origem)
        ),
        "Quantidade de registros de pares não fortes correta",
        erros, aprovados
    )

    verificar(
        len(individuais_sem_pares) ==
        len(bus2) + len(geonatal) - 2 * len(pares),
        "Quantidade de registros sem par recíproco correta",
        erros, aprovados
    )

    # --------------------------------------------------------
    # 12. RELATÓRIO
    # --------------------------------------------------------

    resultado = "APROVADA" if not erros else "REPROVADA"

    relatorio = {
        "data_referencia": DATA,
        "resultado": resultado,
        "fontes": {
            "bus2": len(bus2),
            "geonatal": len(geonatal)
        },
        "consolidado": {
            "total": len(consolidado),
            "pares_fortes": len(fortes),
            "individuais_com_par": len(individuais_pares),
            "individuais_sem_par": len(individuais_sem_pares)
        },
        "verificacoes_aprovadas": aprovados,
        "quantidade_aprovada": len(aprovados),
        "erros": erros
    }

    with RELATORIO_PATH.open(
        "w",
        encoding="utf-8"
    ) as arquivo:

        json.dump(
            relatorio,
            arquivo,
            ensure_ascii=False,
            indent=4
        )

    # --------------------------------------------------------
    # 13. RESUMO FINAL
    # --------------------------------------------------------

    print("\n" + "=" * 65)
    print("RESULTADO DA VALIDAÇÃO")
    print("=" * 65)

    print(f"Verificações aprovadas: {len(aprovados)}")
    print(f"Erros encontrados: {len(erros)}")
    print(f"Relatório: {RELATORIO_PATH}")

    print(f"\nVALIDAÇÃO: {resultado}")

    if erros:
        print("\nProblemas encontrados:")

        for erro in erros:
            print(f"- {erro}")

        raise SystemExit(1)

    print("\nBase consolidada validada com sucesso!")


if __name__ == "__main__":
    main()
