
"""
CONSOLIDAÇÃO DAS PARADAS BUS2 E GEONATAL

Objetivo:
    Criar uma base única de paradas, associando automaticamente
    somente os pares classificados como correspondência forte.

Regras:
    - Correspondência forte: unir os registros.
    - Correspondência provável: manter separados.
    - Revisão manual: manter separados.
    - Correspondência distante: manter separados.
    - Registros sem par recíproco: preservar individualmente.

Importante:
    As coordenadas originais das duas fontes são preservadas.
    Nenhum registro original é apagado ou sobrescrito.

Entradas:
    dados/bus2/tratados/
    dados/paradas/
    dados/paradas/integradas/

Saídas:
    dados/paradas/consolidadas/
"""

import csv
import json
from collections import Counter
from pathlib import Path


# ============================================================
# 1. CONFIGURAÇÃO DOS CAMINHOS
# ============================================================

RAIZ = Path(__file__).resolve().parents[1]

DATA = "2026-11-28"

ARQUIVO_BUS2 = (
    RAIZ / "dados/bus2/tratados/"
    f"bus2_paradas_natal_parnamirim_{DATA}.csv"
)

ARQUIVO_GEONATAL = (
    RAIZ / "dados/paradas/geonatal_paradas_2025.csv"
)

ARQUIVO_PARES = (
    RAIZ / "dados/paradas/integradas/"
    f"pares_reciprocos_{DATA}.csv"
)

ARQUIVO_INTEGRADAS = (
    RAIZ / "dados/paradas/integradas/"
    f"paradas_integradas_{DATA}.csv"
)

PASTA_SAIDA = RAIZ / "dados/paradas/consolidadas"

ARQUIVO_SAIDA = (
    PASTA_SAIDA / f"paradas_consolidadas_{DATA}.csv"
)

ARQUIVO_RELATORIO = (
    PASTA_SAIDA / f"relatorio_consolidacao_{DATA}.json"
)


# ============================================================
# 2. COLUNAS DA BASE CONSOLIDADA
# ============================================================

COLUNAS = [
    "id_parada_consolidada",
    "status_integracao",
    "fontes_presentes",

    # Dados BUS2
    "id_bus2",
    "nome_bus2",
    "latitude_bus2",
    "longitude_bus2",
    "fonte_bus2",
    "data_referencia_bus2",
    "zoom_bus2",
    "tile_x_bus2",
    "tile_y_bus2",

    # Dados GeoNatal
    "id_geonatal",
    "nome_geonatal",
    "latitude_geonatal",
    "longitude_geonatal",
    "fonte_geonatal",

    # Correspondência confirmada
    "distancia_correspondencia_m",
    "classificacao_correspondencia",

    # Par recíproco não associado automaticamente
    "id_par_reciproco",
    "nome_par_reciproco",
    "classificacao_par_reciproco",
    "distancia_par_reciproco_m",

    # Vizinho mais próximo
    "fonte_candidata",
    "id_candidato_mais_proximo",
    "nome_candidato_mais_proximo",
    "distancia_candidata_m",
    "classificacao_candidata",

    "observacao",
]


# ============================================================
# 3. FUNÇÕES AUXILIARES
# ============================================================

def carregar_csv(caminho):
    """Carrega um CSV preservando os valores como texto."""

    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo não encontrado: {caminho}"
        )

    with caminho.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        return list(csv.DictReader(arquivo))


def indexar(registros, campo, descricao):
    """Cria índice por identificador e verifica duplicidades."""

    resultado = {}

    for registro in registros:

        identificador = registro[campo].strip()

        if not identificador:
            raise ValueError(
                f"Identificador vazio em {descricao}."
            )

        if identificador in resultado:
            raise ValueError(
                f"ID duplicado em {descricao}: {identificador}"
            )

        resultado[identificador] = registro

    return resultado


def distancia_formatada(valor):
    """Formata distâncias com duas casas decimais."""

    if valor in (None, ""):
        return ""

    return f"{float(valor):.2f}"


def nova_linha():
    """Cria uma linha com todas as colunas inicialmente vazias."""

    return {coluna: "" for coluna in COLUNAS}


# ============================================================
# 4. CARREGAMENTO DAS BASES
# ============================================================

def main():

    print("=" * 60)
    print("CONSOLIDAÇÃO DE PARADAS: BUS2 + GEONATAL")
    print("=" * 60)

    print("\nCarregando bases...")

    bus2 = carregar_csv(ARQUIVO_BUS2)
    geonatal = carregar_csv(ARQUIVO_GEONATAL)
    pares = carregar_csv(ARQUIVO_PARES)
    integradas = carregar_csv(ARQUIVO_INTEGRADAS)

    bus2_por_id = indexar(
        bus2, "id", "BUS2"
    )

    geonatal_por_id = indexar(
        geonatal, "id_geonatal", "GeoNatal"
    )

    integradas_por_id = {}

    for registro in integradas:

        chave = (
            registro["fonte_registro"].strip(),
            registro["id_original"].strip()
        )

        if chave in integradas_por_id:
            raise ValueError(
                f"Registro integrado duplicado: {chave}"
            )

        integradas_por_id[chave] = registro

    print(f"BUS2: {len(bus2)}")
    print(f"GeoNatal: {len(geonatal)}")
    print(f"Pares recíprocos: {len(pares)}")

    # ========================================================
    # 5. IDENTIFICAÇÃO DOS PARES RECÍPROCOS
    # ========================================================

    pares_bus2 = {}
    pares_geonatal = {}

    distribuicao_pares = Counter()

    for par in pares:

        id_bus2 = par["id_bus2"].strip()
        id_geo = par["id_geonatal"].strip()

        classificacao = par["classificacao"].strip()

        if id_bus2 not in bus2_por_id:
            raise ValueError(
                f"ID BUS2 inexistente: {id_bus2}"
            )

        if id_geo not in geonatal_por_id:
            raise ValueError(
                f"ID GeoNatal inexistente: {id_geo}"
            )

        if id_bus2 in pares_bus2:
            raise ValueError(
                f"BUS2 aparece em mais de um par: {id_bus2}"
            )

        if id_geo in pares_geonatal:
            raise ValueError(
                f"GeoNatal aparece em mais de um par: {id_geo}"
            )

        distancia = float(
            par["distancia_conservadora_m"]
        )

        info_bus2 = {
            "id": id_geo,
            "nome": par["nome_geonatal"],
            "classificacao": classificacao,
            "distancia": distancia
        }

        info_geo = {
            "id": id_bus2,
            "nome": par["nome_bus2"],
            "classificacao": classificacao,
            "distancia": distancia
        }

        pares_bus2[id_bus2] = info_bus2
        pares_geonatal[id_geo] = info_geo

        distribuicao_pares[classificacao] += 1

    # ========================================================
    # 6. SELEÇÃO DAS CORRESPONDÊNCIAS FORTES
    # ========================================================

    pares_fortes = [
        par for par in pares
        if par["classificacao"] == "correspondencia_forte"
    ]

    ids_bus2_associados = set()
    ids_geo_associados = set()

    registros_consolidados = []

    for par in pares_fortes:

        id_bus2 = par["id_bus2"].strip()
        id_geo = par["id_geonatal"].strip()

        distancia = float(
            par["distancia_conservadora_m"]
        )

        if distancia > 30:
            raise ValueError(
                f"Correspondência forte acima de 30 m: "
                f"{id_bus2} / {id_geo}"
            )

        if id_bus2 in ids_bus2_associados:
            raise ValueError(
                f"BUS2 associado mais de uma vez: {id_bus2}"
            )

        if id_geo in ids_geo_associados:
            raise ValueError(
                f"GeoNatal associado mais de uma vez: {id_geo}"
            )

        b = bus2_por_id[id_bus2]
        g = geonatal_por_id[id_geo]

        linha = nova_linha()

        linha.update({

            "id_parada_consolidada": f"BUS2:{id_bus2}",

            "status_integracao": "correspondencia_forte",

            "fontes_presentes": "BUS2;GeoNatal",

            # BUS2
            "id_bus2": id_bus2,
            "nome_bus2": b["nome"],
            "latitude_bus2": b["latitude"],
            "longitude_bus2": b["longitude"],
            "fonte_bus2": b["fonte"],
            "data_referencia_bus2": b["data_referencia"],
            "zoom_bus2": b["zoom"],
            "tile_x_bus2": b["tile_x"],
            "tile_y_bus2": b["tile_y"],

            # GeoNatal
            "id_geonatal": id_geo,
            "nome_geonatal": g["nome"],
            "latitude_geonatal": g["latitude"],
            "longitude_geonatal": g["longitude"],
            "fonte_geonatal": g["fonte"],

            # Correspondência
            "distancia_correspondencia_m": (
                distancia_formatada(distancia)
            ),

            "classificacao_correspondencia": (
                "correspondencia_forte"
            ),

            "observacao": (
                "Parada associada automaticamente por "
                "correspondência recíproca forte. "
                "Coordenadas originais preservadas."
            )
        })

        registros_consolidados.append(linha)

        ids_bus2_associados.add(id_bus2)
        ids_geo_associados.add(id_geo)

    # ========================================================
    # 7. PRESERVAÇÃO DAS PARADAS BUS2 NÃO ASSOCIADAS
    # ========================================================

    for id_bus2, b in bus2_por_id.items():

        if id_bus2 in ids_bus2_associados:
            continue

        candidato = integradas_por_id.get(
            ("BUS2", id_bus2), {}
        )

        par = pares_bus2.get(id_bus2)

        linha = nova_linha()

        linha.update({

            "id_parada_consolidada": f"BUS2:{id_bus2}",

            "status_integracao": (
                "mantida_individual_par_reciproco"
                if par else
                "mantida_individual_sem_par_reciproco"
            ),

            "fontes_presentes": "BUS2",

            "id_bus2": id_bus2,
            "nome_bus2": b["nome"],
            "latitude_bus2": b["latitude"],
            "longitude_bus2": b["longitude"],
            "fonte_bus2": b["fonte"],
            "data_referencia_bus2": b["data_referencia"],
            "zoom_bus2": b["zoom"],
            "tile_x_bus2": b["tile_x"],
            "tile_y_bus2": b["tile_y"],

            "id_par_reciproco": (
                par["id"] if par else ""
            ),

            "nome_par_reciproco": (
                par["nome"] if par else ""
            ),

            "classificacao_par_reciproco": (
                par["classificacao"] if par else ""
            ),

            "distancia_par_reciproco_m": (
                distancia_formatada(par["distancia"])
                if par else ""
            ),

            "fonte_candidata": candidato.get(
                "fonte_candidata", ""
            ),

            "id_candidato_mais_proximo": candidato.get(
                "id_candidato_mais_proximo", ""
            ),

            "nome_candidato_mais_proximo": candidato.get(
                "nome_candidato_mais_proximo", ""
            ),

            "distancia_candidata_m": candidato.get(
                "distancia_metros", ""
            ),

            "classificacao_candidata": candidato.get(
                "classificacao", ""
            ),

            "observacao": (
                "Registro BUS2 preservado individualmente. "
                "Não foi associado automaticamente. "
                "Verificar eventual candidato ou par recíproco."
            )
        })

        registros_consolidados.append(linha)

    # ========================================================
    # 8. PRESERVAÇÃO DAS PARADAS GEONATAL NÃO ASSOCIADAS
    # ========================================================

    for id_geo, g in geonatal_por_id.items():

        if id_geo in ids_geo_associados:
            continue

        candidato = integradas_por_id.get(
            ("GeoNatal", id_geo), {}
        )

        par = pares_geonatal.get(id_geo)

        linha = nova_linha()

        linha.update({

            "id_parada_consolidada": f"GEONATAL:{id_geo}",

            "status_integracao": (
                "mantida_individual_par_reciproco"
                if par else
                "mantida_individual_sem_par_reciproco"
            ),

            "fontes_presentes": "GeoNatal",

            "id_geonatal": id_geo,
            "nome_geonatal": g["nome"],
            "latitude_geonatal": g["latitude"],
            "longitude_geonatal": g["longitude"],
            "fonte_geonatal": g["fonte"],

            "id_par_reciproco": (
                par["id"] if par else ""
            ),

            "nome_par_reciproco": (
                par["nome"] if par else ""
            ),

            "classificacao_par_reciproco": (
                par["classificacao"] if par else ""
            ),

            "distancia_par_reciproco_m": (
                distancia_formatada(par["distancia"])
                if par else ""
            ),

            "fonte_candidata": candidato.get(
                "fonte_candidata", ""
            ),

            "id_candidato_mais_proximo": candidato.get(
                "id_candidato_mais_proximo", ""
            ),

            "nome_candidato_mais_proximo": candidato.get(
                "nome_candidato_mais_proximo", ""
            ),

            "distancia_candidata_m": candidato.get(
                "distancia_metros", ""
            ),

            "classificacao_candidata": candidato.get(
                "classificacao", ""
            ),

            "observacao": (
                "Registro GeoNatal preservado individualmente. "
                "Não foi associado automaticamente. "
                "Verificar eventual candidato ou par recíproco."
            )
        })

        registros_consolidados.append(linha)

    # ========================================================
    # 9. VALIDAÇÃO DA BASE CONSOLIDADA
    # ========================================================

    total_esperado = (
        len(bus2) + len(geonatal) - len(pares_fortes)
    )

    total_gerado = len(registros_consolidados)

    ids_consolidados = [
        r["id_parada_consolidada"]
        for r in registros_consolidados
    ]

    if total_gerado != total_esperado:
        raise ValueError(
            f"Quantidade incorreta: esperado {total_esperado}, "
            f"gerado {total_gerado}"
        )

    if len(ids_consolidados) != len(set(ids_consolidados)):
        raise ValueError(
            "Existem IDs consolidados duplicados."
        )

    # ========================================================
    # 10. GRAVAÇÃO DOS ARQUIVOS
    # ========================================================

    PASTA_SAIDA.mkdir(
        parents=True,
        exist_ok=True
    )

    with ARQUIVO_SAIDA.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        writer = csv.DictWriter(
            arquivo,
            fieldnames=COLUNAS
        )

        writer.writeheader()
        writer.writerows(registros_consolidados)

    # ========================================================
    # 11. RELATÓRIO DA CONSOLIDAÇÃO
    # ========================================================

    distribuicao_status = Counter(
        r["status_integracao"]
        for r in registros_consolidados
    )

    distancias_fortes = [
        float(p["distancia_conservadora_m"])
        for p in pares_fortes
    ]

    relatorio = {

        "data_referencia": DATA,

        "fontes": {
            "BUS2": len(bus2),
            "GeoNatal": len(geonatal)
        },

        "integracao": {
            "total_pares_reciprocos": len(pares),
            "pares_fortes_associados": len(pares_fortes),
            "registros_bus2_associados": len(ids_bus2_associados),
            "registros_geonatal_associados": len(ids_geo_associados)
        },

        "distribuicao_pares_reciprocos": dict(
            distribuicao_pares
        ),

        "distribuicao_base_consolidada": dict(
            distribuicao_status
        ),

        "distancia_correspondencias_fortes": {
            "minima_m": min(distancias_fortes),
            "media_m": round(
                sum(distancias_fortes) / len(distancias_fortes), 2
            ),
            "maxima_m": max(distancias_fortes)
        },

        "resultado": {
            "total_esperado": total_esperado,
            "total_gerado": total_gerado,
            "ids_unicos": len(set(ids_consolidados)),
            "validacao": "APROVADA"
        },

        "arquivos": {
            "base_csv": str(ARQUIVO_SAIDA),
            "relatorio_json": str(ARQUIVO_RELATORIO)
        }
    }

    with ARQUIVO_RELATORIO.open(
        "w",
        encoding="utf-8"
    ) as arquivo:

        json.dump(
            relatorio,
            arquivo,
            indent=4,
            ensure_ascii=False
        )

    # ========================================================
    # 12. RESULTADO
    # ========================================================

    print("\n" + "=" * 60)
    print("RESULTADO DA CONSOLIDAÇÃO")
    print("=" * 60)

    print(f"\nBUS2 original: {len(bus2)}")
    print(f"GeoNatal original: {len(geonatal)}")

    print(
        f"\nPares fortes associados: {len(pares_fortes)}"
    )

    print("\nDistribuição da base:")

    for status, quantidade in sorted(
        distribuicao_status.items()
    ):
        print(f"{status}: {quantidade}")

    print("\n" + "-" * 60)

    print(f"Total esperado: {total_esperado}")
    print(f"Total gerado: {total_gerado}")
    print(f"IDs únicos: {len(set(ids_consolidados))}")

    print("\n=== ARQUIVOS GERADOS ===")
    print(f"CSV: {ARQUIVO_SAIDA}")
    print(f"Relatório: {ARQUIVO_RELATORIO}")

    print("\nVALIDAÇÃO: APROVADA")
    print("Consolidação concluída!")


if __name__ == "__main__":
    main()
