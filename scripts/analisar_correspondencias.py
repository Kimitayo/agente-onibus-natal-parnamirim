
"""
ANÁLISE DE CORRESPONDÊNCIAS RECÍPROCAS: BUS2 x GEONATAL

Objetivo:
    Identificar paradas que são vizinhas mais próximas
    umas das outras nas duas bases.

Uma correspondência é recíproca quando:
    BUS2 A -> GeoNatal B
    GeoNatal B -> BUS2 A

Nenhuma parada será excluída ou fundida.

Execução:
    python scripts/analisar_correspondencias.py
"""

import argparse
import json
import re
from pathlib import Path

import pandas as pd


RAIZ = Path(__file__).resolve().parents[1]

ARQUIVO_ENTRADA = (
    RAIZ
    / "dados/paradas/integradas/"
    / "paradas_integradas_2026-11-28.csv"
)

PASTA_SAIDA = RAIZ / "dados/paradas/integradas"


# ============================================================
# FUNÇÕES AUXILIARES
# ============================================================

def texto(valor):
    """Converte valores para texto, tratando campos vazios."""

    if pd.isna(valor):
        return ""

    return str(valor).strip()


def numero(valor):
    """Converte um valor para float ou retorna None."""

    if valor is None or texto(valor) == "":
        return None

    try:
        return float(valor)
    except (ValueError, TypeError):
        return None


def classificar(distancia):
    """Classifica uma correspondência pela distância."""

    if distancia is None:
        return "distancia_indisponivel"

    if distancia <= 30:
        return "correspondencia_forte"

    if distancia <= 50:
        return "correspondencia_provavel"

    if distancia <= 100:
        return "revisao_manual"

    return "reciproca_distante_nao_associar"


def verificar_colunas(df):
    """Verifica a estrutura esperada do arquivo integrado."""

    obrigatorias = [
        "fonte_registro",
        "id_original",
        "nome_original",
        "id_candidato_mais_proximo",
        "nome_candidato_mais_proximo",
        "distancia_metros",
        "classificacao"
    ]

    faltantes = [
        coluna
        for coluna in obrigatorias
        if coluna not in df.columns
    ]

    if faltantes:
        raise ValueError(
            f"Colunas ausentes no arquivo: {faltantes}"
        )


# ============================================================
# ÍNDICES DAS BASES
# ============================================================

def criar_indice(df, fonte):
    """
    Cria um dicionário que permite encontrar rapidamente
    uma parada pelo seu identificador original.
    """

    base = df[
        df["fonte_registro"] == fonte
    ]

    if base["id_original"].duplicated().any():
        raise ValueError(
            f"Existem IDs duplicados na fonte {fonte}."
        )

    return {
        texto(registro["id_original"]): registro
        for _, registro in base.iterrows()
    }


# ============================================================
# VERIFICAÇÃO DE RECIPROCIDADE
# ============================================================

def analisar_reciprocidade(
    df,
    bus2,
    geonatal
):
    """
    Analisa as duas direções.

    Retorna:
        pares recíprocos;
        candidatos não recíprocos até 100 metros.
    """

    pares_reciprocos = []
    pares_nao_reciprocos = []

    # --------------------------------------------------------
    # BUS2 -> GEONATAL
    # --------------------------------------------------------

    for _, parada_bus2 in df[
        df["fonte_registro"] == "BUS2"
    ].iterrows():

        id_bus2 = texto(
            parada_bus2["id_original"]
        )

        id_geonatal = texto(
            parada_bus2["id_candidato_mais_proximo"]
        )

        if not id_geonatal:
            continue

        parada_geo = geonatal.get(id_geonatal)

        if parada_geo is None:
            continue

        # A parada GeoNatal também precisa apontar
        # para o ID original da parada BUS2.
        geo_aponta_para_bus2 = (
            texto(
                parada_geo["id_candidato_mais_proximo"]
            ) == id_bus2
        )

        distancia_bus2 = numero(
            parada_bus2["distancia_metros"]
        )

        distancia_geo = numero(
            parada_geo["distancia_metros"]
        )

        if geo_aponta_para_bus2:

            distancias = [
                d for d in [distancia_bus2, distancia_geo]
                if d is not None
            ]

            distancia_conservadora = (
                max(distancias)
                if distancias
                else None
            )

            pares_reciprocos.append({
                "id_bus2": id_bus2,

                "nome_bus2": texto(
                    parada_bus2["nome_original"]
                ),

                "id_geonatal": id_geonatal,

                "nome_geonatal": texto(
                    parada_geo["nome_original"]
                ),

                "distancia_bus2_para_geonatal_m": (
                    distancia_bus2
                ),

                "distancia_geonatal_para_bus2_m": (
                    distancia_geo
                ),

                "distancia_conservadora_m": (
                    round(distancia_conservadora, 2)
                    if distancia_conservadora is not None
                    else None
                ),

                "classificacao": classificar(
                    distancia_conservadora
                )
            })

        elif (
            distancia_bus2 is not None
            and distancia_bus2 <= 100
        ):

            pares_nao_reciprocos.append({
                "fonte_origem": "BUS2",
                "id_origem": id_bus2,
                "nome_origem": texto(
                    parada_bus2["nome_original"]
                ),

                "fonte_destino": "GeoNatal",
                "id_destino": id_geonatal,
                "nome_destino": texto(
                    parada_geo["nome_original"]
                ),

                "distancia_metros": distancia_bus2,

                "classificacao_origem": texto(
                    parada_bus2["classificacao"]
                )
            })

    # --------------------------------------------------------
    # GEONATAL -> BUS2
    # --------------------------------------------------------

    for _, parada_geo in df[
        df["fonte_registro"] == "GeoNatal"
    ].iterrows():

        id_geo = texto(
            parada_geo["id_original"]
        )

        id_bus2 = texto(
            parada_geo["id_candidato_mais_proximo"]
        )

        if not id_bus2:
            continue

        parada_bus2 = bus2.get(id_bus2)

        if parada_bus2 is None:
            continue

        # Se já for recíproca, foi registrada na primeira
        # direção. Não precisamos duplicar o par.
        bus2_aponta_para_geo = (
            texto(
                parada_bus2["id_candidato_mais_proximo"]
            ) == id_geo
        )

        if bus2_aponta_para_geo:
            continue

        distancia = numero(
            parada_geo["distancia_metros"]
        )

        if distancia is not None and distancia <= 100:

            pares_nao_reciprocos.append({
                "fonte_origem": "GeoNatal",
                "id_origem": id_geo,
                "nome_origem": texto(
                    parada_geo["nome_original"]
                ),

                "fonte_destino": "BUS2",
                "id_destino": id_bus2,
                "nome_destino": texto(
                    parada_bus2["nome_original"]
                ),

                "distancia_metros": distancia,

                "classificacao_origem": texto(
                    parada_geo["classificacao"]
                )
            })

    return (
        pares_reciprocos,
        pares_nao_reciprocos
    )


# ============================================================
# EXECUÇÃO PRINCIPAL
# ============================================================

def analisar(entrada, saida):

    print("=" * 60)
    print("ANÁLISE DE CORRESPONDÊNCIAS RECÍPROCAS")
    print("=" * 60)

    # 1. Carregar arquivo integrado.
    if not entrada.exists():
        raise FileNotFoundError(
            f"Arquivo não encontrado: {entrada}"
        )

    df = pd.read_csv(
        entrada,
        dtype=str,
        encoding="utf-8-sig",
        keep_default_na=False
    )

    verificar_colunas(df)

    print("\n=== BASE CARREGADA ===")

    print(f"Registros: {len(df)}")

    print(
        df["fonte_registro"]
        .value_counts()
        .to_string()
    )

    # 2. Criar índices.
    bus2 = criar_indice(df, "BUS2")
    geonatal = criar_indice(df, "GeoNatal")

    # 3. Analisar reciprocidade.
    print("\nAnalisando BUS2 -> GeoNatal...")
    print("Analisando GeoNatal -> BUS2...")

    reciprocas, nao_reciprocas = (
        analisar_reciprocidade(
            df,
            bus2,
            geonatal
        )
    )

    df_reciprocas = pd.DataFrame(reciprocas)

    colunas_reciprocas = [
        "id_bus2",
        "nome_bus2",
        "id_geonatal",
        "nome_geonatal",
        "distancia_bus2_para_geonatal_m",
        "distancia_geonatal_para_bus2_m",
        "distancia_conservadora_m",
        "classificacao"
    ]

    df_reciprocas = pd.DataFrame(
        reciprocas,
        columns=colunas_reciprocas
    )

    colunas_nao_reciprocas = [
        "fonte_origem",
        "id_origem",
        "nome_origem",
        "fonte_destino",
        "id_destino",
        "nome_destino",
        "distancia_metros",
        "classificacao_origem"
    ]

    df_nao_reciprocas = pd.DataFrame(
        nao_reciprocas,
        columns=colunas_nao_reciprocas
    )

    # 4. Estatísticas.
    total_bus2 = len(bus2)
    total_geo = len(geonatal)

    distancia = pd.to_numeric(
        df_reciprocas["distancia_conservadora_m"],
        errors="coerce"
    )

    classificacoes = {
        str(chave): int(valor)
        for chave, valor in (
            df_reciprocas["classificacao"]
            .value_counts()
            .items()
        )
    }

    contagem_nao_reciprocas = {
        fonte: int(
            (
                df_nao_reciprocas["fonte_origem"]
                == fonte
            ).sum()
        )
        for fonte in ["BUS2", "GeoNatal"]
    }

    total_ate_100 = int(
        (distancia <= 100).sum()
    )

    # 5. Identificar a data no nome do arquivo.
    correspondencia = re.search(
        r"\d{4}-\d{2}-\d{2}",
        entrada.name
    )

    data = (
        correspondencia.group()
        if correspondencia
        else "sem_data"
    )

    saida.mkdir(
        parents=True,
        exist_ok=True
    )

    # 6. Salvar arquivos.
    arquivo_reciprocas = (
        saida
        / f"pares_reciprocos_{data}.csv"
    )

    arquivo_nao_reciprocas = (
        saida
        / f"pares_nao_reciprocos_{data}.csv"
    )

    arquivo_relatorio = (
        saida
        / f"relatorio_correspondencias_{data}.json"
    )

    df_reciprocas.to_csv(
        arquivo_reciprocas,
        index=False,
        encoding="utf-8-sig"
    )

    df_nao_reciprocas.to_csv(
        arquivo_nao_reciprocas,
        index=False,
        encoding="utf-8-sig"
    )

    # 7. Gerar relatório.
    relatorio = {
        "data_referencia": data,

        "total_registros": int(len(df)),

        "total_bus2": total_bus2,

        "total_geonatal": total_geo,

        "total_pares_reciprocos": len(
            df_reciprocas
        ),

        "pares_reciprocos_ate_100_metros": (
            total_ate_100
        ),

        "pares_reciprocos_acima_100_metros": (
            len(df_reciprocas) - total_ate_100
        ),

        "classificacao_reciprocas": classificacoes,

        "candidatas_nao_reciprocas_ate_100_metros": (
            len(df_nao_reciprocas)
        ),

        "nao_reciprocas_por_direcao": (
            contagem_nao_reciprocas
        ),

        "criterio": (
            "Um par é recíproco quando as duas paradas "
            "apontam uma para a outra como vizinhas "
            "geográficas mais próximas."
        ),

        "observacao": (
            "Reciprocidade geográfica não comprova "
            "equivalência operacional. Nenhum registro "
            "foi fundido ou excluído."
        )
    }

    with arquivo_relatorio.open(
        "w",
        encoding="utf-8"
    ) as arquivo:

        json.dump(
            relatorio,
            arquivo,
            indent=2,
            ensure_ascii=False
        )

    # 8. Resultado.
    print("\n" + "=" * 60)
    print("RESULTADO DA ANÁLISE")
    print("=" * 60)

    print(f"Registros BUS2: {total_bus2}")
    print(f"Registros GeoNatal: {total_geo}")

    print(
        f"\nPares recíprocos: {len(df_reciprocas)}"
    )

    print(
        f"Recíprocos até 100 m: {total_ate_100}"
    )

    print(
        "Recíprocos acima de 100 m:",
        len(df_reciprocas) - total_ate_100
    )

    print(
        "\nCandidatos não recíprocos até 100 m:",
        len(df_nao_reciprocas)
    )

    print("\n=== CLASSIFICAÇÃO DOS PARES RECÍPROCOS ===")

    print(
        df_reciprocas["classificacao"]
        .value_counts()
        .to_string()
        if not df_reciprocas.empty
        else "Nenhum par recíproco encontrado."
    )

    print("\n=== ARQUIVOS GERADOS ===")

    print(f"Recíprocos: {arquivo_reciprocas}")
    print(f"Não recíprocos: {arquivo_nao_reciprocas}")
    print(f"Relatório: {arquivo_relatorio}")

    print("\nAnálise concluída!")


# ============================================================
# INTERFACE DE EXECUÇÃO
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Analisa correspondências recíprocas "
            "entre BUS2 e GeoNatal."
        )
    )

    parser.add_argument(
        "--entrada",
        type=Path,
        default=ARQUIVO_ENTRADA
    )

    parser.add_argument(
        "--saida",
        type=Path,
        default=PASTA_SAIDA
    )

    args = parser.parse_args()

    analisar(
        entrada=args.entrada,
        saida=args.saida
    )


if __name__ == "__main__":
    main()
