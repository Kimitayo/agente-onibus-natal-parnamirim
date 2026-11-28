
"""
INTEGRAÇÃO GEOGRÁFICA DE PARADAS: BUS2 E GEONATAL

Objetivo:
    Integrar as bases de paradas do BUS2 e GeoNatal, preservando
    todos os registros e seus identificadores originais.

Funcionamento:
    1. Carrega as duas bases.
    2. Valida as coordenadas geográficas.
    3. Calcula o vizinho mais próximo nas duas direções.
    4. Classifica as possíveis correspondências por distância.
    5. Mantém os registros originais separados.
    6. Gera CSV, JSON e relatório de integração.

IMPORTANTE:
    A proximidade geográfica não comprova que duas paradas
    representam o mesmo ponto operacional.
    Nenhum registro é excluído ou fundido automaticamente.

Execução:
    python scripts/integrar_paradas.py
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


# ============================================================
# CONFIGURAÇÕES
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

ARQUIVO_BUS2 = (
    RAIZ_PROJETO
    / "dados/bus2/tratados/"
    / "bus2_paradas_natal_parnamirim_2026-11-28.csv"
)

ARQUIVO_GEONATAL = (
    RAIZ_PROJETO
    / "dados/paradas/geonatal_paradas_2025.csv"
)

PASTA_SAIDA = (
    RAIZ_PROJETO
    / "dados/paradas/integradas"
)

RAIO_TERRA_METROS = 6_371_000

TAMANHO_LOTE = 128


# ============================================================
# CLASSIFICAÇÃO DAS DISTÂNCIAS
# ============================================================

def classificar_correspondencia(distancia):
    """
    Classifica a possível correspondência de acordo com
    a distância entre duas paradas.
    """

    if distancia is None:
        return "sem_correspondencia"

    if distancia <= 30:
        return "possivel_correspondencia_forte"

    if distancia <= 50:
        return "possivel_correspondencia"

    if distancia <= 100:
        return "revisao_manual"

    return "sem_correspondencia_proxima"


# ============================================================
# LEITURA E VALIDAÇÃO DAS BASES
# ============================================================

def carregar_base(caminho, nome_base):
    """Carrega um CSV e verifica suas colunas obrigatórias."""

    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo não encontrado: {caminho}"
        )

    df = pd.read_csv(
        caminho,
        dtype=str,
        encoding="utf-8-sig"
    )

    colunas_obrigatorias = [
        "nome",
        "latitude",
        "longitude",
        "fonte"
    ]

    if nome_base == "BUS2":
        colunas_obrigatorias.append("id")

    else:
        colunas_obrigatorias.append("id_geonatal")

    faltantes = [
        coluna
        for coluna in colunas_obrigatorias
        if coluna not in df.columns
    ]

    if faltantes:
        raise ValueError(
            f"Colunas ausentes em {nome_base}: {faltantes}"
        )

    # Conversão das coordenadas para números.
    df["_latitude"] = pd.to_numeric(
        df["latitude"],
        errors="coerce"
    )

    df["_longitude"] = pd.to_numeric(
        df["longitude"],
        errors="coerce"
    )

    # Verificação dos limites geográficos.
    df["_coordenadas_validas"] = (
        df["_latitude"].between(-90, 90)
        & df["_longitude"].between(-180, 180)
        & np.isfinite(df["_latitude"])
        & np.isfinite(df["_longitude"])
    )

    print(f"\n{nome_base}:")
    print(f"  Registros: {len(df)}")
    print(
        "  Coordenadas válidas:",
        int(df["_coordenadas_validas"].sum())
    )
    print(
        "  Coordenadas inválidas:",
        int((~df["_coordenadas_validas"]).sum())
    )

    return df.reset_index(drop=True)


# ============================================================
# CÁLCULO DE DISTÂNCIAS HAVERSINE
# ============================================================

def encontrar_mais_proximos(origens, destinos):
    """
    Encontra o ponto de destino geograficamente mais próximo
    de cada origem.

    Processa os dados em lotes para evitar consumo excessivo
    de memória.

    Retorna:
        índices dos vizinhos mais próximos;
        distâncias em metros.
    """

    coordenadas_origem = np.radians(
        origens[["_latitude", "_longitude"]].to_numpy(
            dtype=float
        )
    )

    coordenadas_destino = np.radians(
        destinos[["_latitude", "_longitude"]].to_numpy(
            dtype=float
        )
    )

    indices_resultado = []
    distancias_resultado = []

    for inicio in range(
        0,
        len(coordenadas_origem),
        TAMANHO_LOTE
    ):

        lote = coordenadas_origem[
            inicio:inicio + TAMANHO_LOTE
        ]

        lat1 = lote[:, 0][:, None]
        lon1 = lote[:, 1][:, None]

        lat2 = coordenadas_destino[:, 0][None, :]
        lon2 = coordenadas_destino[:, 1][None, :]

        diferenca_lat = lat2 - lat1
        diferenca_lon = lon2 - lon1

        a = (
            np.sin(diferenca_lat / 2) ** 2
            +
            np.cos(lat1)
            * np.cos(lat2)
            * np.sin(diferenca_lon / 2) ** 2
        )

        c = 2 * np.arcsin(
            np.sqrt(np.clip(a, 0, 1))
        )

        distancias = RAIO_TERRA_METROS * c

        indices = np.argmin(distancias, axis=1)

        menores_distancias = distancias[
            np.arange(len(indices)),
            indices
        ]

        indices_resultado.extend(indices.tolist())

        distancias_resultado.extend(
            menores_distancias.tolist()
        )

    return (
        indices_resultado,
        distancias_resultado
    )


# ============================================================
# INTEGRAÇÃO DE UMA DIREÇÃO
# ============================================================

def integrar_direcao(
    origem,
    destino,
    fonte_origem,
    coluna_id_origem,
    coluna_id_destino,
    fonte_destino
):
    """
    Para cada registro da origem, encontra o vizinho mais
    próximo na base de destino.

    Os registros continuam independentes.
    """

    origem_valida = origem[
        origem["_coordenadas_validas"]
    ].copy()

    origem_valida["_indice_original"] = (
        origem_valida.index
    )

    origem_valida = origem_valida.reset_index(drop=True)

    destino_valido = destino[
        destino["_coordenadas_validas"]
    ].copy()

    destino_valido = destino_valido.reset_index(drop=True)

    # Mapeia os candidatos encontrados.
    candidatos = {}

    if not origem_valida.empty and not destino_valido.empty:

        indices, distancias = encontrar_mais_proximos(
            origem_valida,
            destino_valido
        )

        for posicao in range(len(origem_valida)):

            indice_original = int(
                origem_valida.iloc[posicao][
                    "_indice_original"
                ]
            )

            indice_destino = int(indices[posicao])

            candidatos[indice_original] = (
                destino_valido.iloc[indice_destino],
                float(distancias[posicao])
            )

    registros = []

    # Percorre TODOS os registros originais.
    for indice, parada in origem.iterrows():

        id_original = str(
            parada[coluna_id_origem]
        )

        candidato = candidatos.get(indice)

        id_candidato = ""
        nome_candidato = ""
        distancia = None

        if not parada["_coordenadas_validas"]:

            classificacao = "coordenadas_invalidas"

        elif candidato is None:

            classificacao = "sem_correspondencia"

        else:

            parada_candidata, distancia = candidato

            id_candidato = str(
                parada_candidata[coluna_id_destino]
            )

            nome_candidato = str(
                parada_candidata["nome"]
            )

            classificacao = classificar_correspondencia(
                distancia
            )

        # Preserva os dados originais de cada fonte.
        registro = {
            "id_registro": (
                f"{fonte_origem}:{id_original}"
            ),

            "fonte_registro": fonte_origem,

            "id_original": id_original,

            "nome_original": parada["nome"],

            "latitude": (
                float(parada["_latitude"])
                if parada["_coordenadas_validas"]
                else None
            ),

            "longitude": (
                float(parada["_longitude"])
                if parada["_coordenadas_validas"]
                else None
            ),

            "fonte_original": parada["fonte"],

            "data_referencia": parada.get(
                "data_referencia", ""
            ),

            "zoom": parada.get("zoom", ""),

            "tile_x": parada.get("tile_x", ""),

            "tile_y": parada.get("tile_y", ""),

            "fonte_candidata": (
                fonte_destino if id_candidato else ""
            ),

            "id_candidato_mais_proximo": id_candidato,

            "nome_candidato_mais_proximo": nome_candidato,

            "distancia_metros": (
                round(distancia, 2)
                if distancia is not None
                else None
            ),

            "classificacao": classificacao,

            "observacao": (
                "Vizinho geográfico mais próximo. "
                "A proximidade não confirma equivalência "
                "entre as paradas."
            )
        }

        registros.append(registro)

    return registros


# ============================================================
# RELATÓRIO DE QUALIDADE
# ============================================================

def gerar_resumo(df, fonte):
    """Gera estatísticas para cada fonte."""

    dados = df[df["fonte_registro"] == fonte]

    distancias = pd.to_numeric(
        dados["distancia_metros"],
        errors="coerce"
    ).dropna()

    classificacoes = {
        str(chave): int(valor)
        for chave, valor in (
            dados["classificacao"]
            .value_counts()
            .items()
        )
    }

    return {
        "total_registros": int(len(dados)),

        "classificacoes": classificacoes,

        "candidatas_ate_100_metros": int(
            (distancias <= 100).sum()
        ),

        "distancia_media_metros": (
            round(float(distancias.mean()), 2)
            if not distancias.empty
            else None
        ),

        "distancia_mediana_metros": (
            round(float(distancias.median()), 2)
            if not distancias.empty
            else None
        )
    }


# ============================================================
# EXECUÇÃO PRINCIPAL
# ============================================================

def integrar(
    caminho_bus2=ARQUIVO_BUS2,
    caminho_geonatal=ARQUIVO_GEONATAL,
    pasta_saida=PASTA_SAIDA
):

    print("=" * 60)
    print("INTEGRAÇÃO DE PARADAS: BUS2 x GEONATAL")
    print("=" * 60)

    # 1. Carregamento.
    print("\nCarregando bases...")

    bus2 = carregar_base(
        caminho_bus2,
        "BUS2"
    )

    geonatal = carregar_base(
        caminho_geonatal,
        "GEONATAL"
    )

    # 2. BUS2 -> GeoNatal.
    print("\nCalculando BUS2 -> GeoNatal...")

    registros_bus2 = integrar_direcao(
        origem=bus2,
        destino=geonatal,
        fonte_origem="BUS2",
        coluna_id_origem="id",
        coluna_id_destino="id_geonatal",
        fonte_destino="GeoNatal"
    )

    # 3. GeoNatal -> BUS2.
    print("\nCalculando GeoNatal -> BUS2...")

    registros_geonatal = integrar_direcao(
        origem=geonatal,
        destino=bus2,
        fonte_origem="GeoNatal",
        coluna_id_origem="id_geonatal",
        coluna_id_destino="id",
        fonte_destino="BUS2"
    )

    # 4. Junta os registros sem fundir as paradas.
    registros = registros_bus2 + registros_geonatal

    df_integrado = pd.DataFrame(registros)

    # 5. Identifica a data de referência.
    datas = (
        bus2["data_referencia"].dropna().unique()
        if "data_referencia" in bus2.columns
        else []
    )

    data_referencia = (
        str(datas[0])
        if len(datas) > 0
        else "sem_data"
    )

    pasta_saida.mkdir(
        parents=True,
        exist_ok=True
    )

    arquivo_csv = (
        pasta_saida
        / f"paradas_integradas_{data_referencia}.csv"
    )

    arquivo_json = (
        pasta_saida
        / f"paradas_integradas_{data_referencia}.json"
    )

    arquivo_candidatas = (
        pasta_saida
        / f"correspondencias_candidatas_{data_referencia}.csv"
    )

    arquivo_relatorio = (
        pasta_saida
        / f"relatorio_integracao_{data_referencia}.json"
    )

    # 6. Geração do CSV completo.
    df_integrado.to_csv(
        arquivo_csv,
        index=False,
        encoding="utf-8-sig"
    )

    # 7. Geração do JSON completo.
    def converter_json(valor):
        if pd.isna(valor):
            return None

        if isinstance(valor, np.generic):
            return valor.item()

        return valor

    registros_json = [
        {
            chave: converter_json(valor)
            for chave, valor in registro.items()
        }
        for registro in df_integrado.to_dict(
            orient="records"
        )
    ]

    with arquivo_json.open(
        "w",
        encoding="utf-8"
    ) as arquivo:

        json.dump(
            registros_json,
            arquivo,
            indent=2,
            ensure_ascii=False
        )

    # 8. Geração de CSV apenas com candidatos até 100 m.
    distancias = pd.to_numeric(
        df_integrado["distancia_metros"],
        errors="coerce"
    )

    df_candidatas = df_integrado[
        distancias <= 100
    ].copy()

    df_candidatas.to_csv(
        arquivo_candidatas,
        index=False,
        encoding="utf-8-sig"
    )

    # 9. Relatório de qualidade.
    relatorio = {
        "projeto": "Agente de Transporte Natal-Parnamirim",

        "data_referencia": data_referencia,

        "fontes": {
            "BUS2": gerar_resumo(
                df_integrado,
                "BUS2"
            ),

            "GeoNatal": gerar_resumo(
                df_integrado,
                "GeoNatal"
            )
        },

        "total_registros_integrados": int(
            len(df_integrado)
        ),

        "total_candidatas_ate_100_metros": int(
            len(df_candidatas)
        ),

        "criterios_distancia": {
            "ate_30_metros": (
                "Possível correspondência forte"
            ),

            "ate_50_metros": (
                "Possível correspondência"
            ),

            "ate_100_metros": (
                "Necessita verificação"
            ),

            "acima_100_metros": (
                "Sem correspondência geográfica próxima"
            )
        },

        "registros_fundidos": 0,

        "registros_excluidos": 0,

        "observacao": (
            "As correspondências são baseadas no vizinho "
            "geográfico mais próximo. Não representam "
            "confirmação de equivalência operacional."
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

    # 10. Resultado.
    print("\n" + "=" * 60)
    print("RESULTADO DA INTEGRAÇÃO")
    print("=" * 60)

    print(f"Registros BUS2: {len(bus2)}")
    print(f"Registros GeoNatal: {len(geonatal)}")

    print(
        "Total integrado:",
        len(df_integrado)
    )

    print(
        "Possíveis correspondências até 100 m:",
        len(df_candidatas)
    )

    print("\n=== CLASSIFICAÇÃO ===")

    print(
        df_integrado["classificacao"]
        .value_counts()
        .to_string()
    )

    print("\n=== ARQUIVOS GERADOS ===")

    print(f"CSV: {arquivo_csv}")
    print(f"JSON: {arquivo_json}")
    print(f"Candidatas: {arquivo_candidatas}")
    print(f"Relatório: {arquivo_relatorio}")

    print("\nIntegração concluída!")


# ============================================================
# INTERFACE DE EXECUÇÃO
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Integração de paradas BUS2 e GeoNatal."
    )

    parser.add_argument(
        "--bus2",
        type=Path,
        default=ARQUIVO_BUS2
    )

    parser.add_argument(
        "--geonatal",
        type=Path,
        default=ARQUIVO_GEONATAL
    )

    parser.add_argument(
        "--saida",
        type=Path,
        default=PASTA_SAIDA
    )

    args = parser.parse_args()

    integrar(
        caminho_bus2=args.bus2,
        caminho_geonatal=args.geonatal,
        pasta_saida=args.saida
    )


if __name__ == "__main__":
    main()
