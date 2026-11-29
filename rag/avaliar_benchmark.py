
"""
AVALIADOR DO BENCHMARK RAG DAS OSOs

Responsabilidades:
1. Carregar perguntas e evidências esperadas.
2. Consultar o Chroma utilizando embeddings.
3. Comparar páginas e arquivos recuperados com o gabarito.
4. Calcular Hit@K, MRR, Precision@K e Recall@K.
5. Calcular a cobertura dos termos esperados.
6. Gerar relatórios CSV e JSON.

Este módulo avalia exclusivamente a recuperação documental.
Não utiliza o LLM para formular respostas.
"""

from __future__ import annotations

import csv
import json
import re
import unicodedata

from pathlib import Path
from statistics import mean

from rag.indice import (
    criar_embeddings,
    criar_vector_store,
)

from rag.recuperar import buscar_trechos


# ============================================================
# 1. CAMINHOS
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

ARQUIVO_BENCHMARK = (
    RAIZ_PROJETO
    / "dados"
    / "avaliacao"
    / "benchmark_rag.json"
)

PASTA_RESULTADOS = (
    RAIZ_PROJETO
    / "dados"
    / "avaliacao"
)

ARQUIVO_CSV = (
    PASTA_RESULTADOS
    / "resultado_benchmark_rag.csv"
)

ARQUIVO_JSON = (
    PASTA_RESULTADOS
    / "resumo_benchmark_rag.json"
)


# ============================================================
# 2. NORMALIZAÇÃO
# ============================================================

def normalizar_texto(texto: str) -> str:
    """
    Remove acentos, espaços e pontuação.

    Exemplo:
        "Gratuidade aos domingos"
        -> "GRATUIDADEAOSDOMINGOS"
    """

    texto = unicodedata.normalize(
        "NFKD",
        str(texto or ""),
    )

    texto = "".join(
        caractere
        for caractere in texto
        if not unicodedata.combining(caractere)
    )

    return re.sub(
        r"[^A-Z0-9]",
        "",
        texto.upper(),
    )


def obter_nome_arquivo(documento) -> str:
    """
    Recupera o nome do arquivo de origem.
    """

    metadados = documento.metadata or {}

    origem = (
        metadados.get("arquivo_origem")
        or metadados.get("source")
        or ""
    )

    return Path(str(origem)).name


def obter_pagina(documento) -> int | None:
    """
    Recupera a página de origem do chunk.
    """

    valor = documento.metadata.get("page")

    if valor is None:
        return None

    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


# ============================================================
# 3. CARREGAMENTO DO BENCHMARK
# ============================================================

def carregar_benchmark() -> dict:
    """
    Carrega as perguntas e evidências esperadas.
    """

    if not ARQUIVO_BENCHMARK.exists():
        raise FileNotFoundError(
            f"Benchmark não encontrado: {ARQUIVO_BENCHMARK}"
        )

    with ARQUIVO_BENCHMARK.open(
        "r",
        encoding="utf-8",
    ) as arquivo:

        dados = json.load(arquivo)

    if not dados.get("casos"):
        raise ValueError(
            "O benchmark não possui casos de avaliação."
        )

    return dados


# ============================================================
# 4. CONEXÃO COM O CHROMA
# ============================================================

def abrir_banco_rag():
    """
    Abre a coleção Chroma já indexada.

    Não reindexa os documentos.
    """

    embeddings = criar_embeddings()

    vector_store = criar_vector_store(
        embeddings
    )

    amostra = vector_store.get(
        limit=1,
        include=["metadatas"],
    )

    if not amostra.get("ids"):
        raise RuntimeError(
            "A coleção Chroma está vazia. "
            "Execute python -m rag.indexar_osos."
        )

    return vector_store


# ============================================================
# 5. AVALIAÇÃO DE UMA PERGUNTA
# ============================================================

def avaliar_caso(
    caso: dict,
    vector_store,
    k: int,
    limiar_cobertura: float,
) -> dict:
    """
    Recupera chunks e compara com as evidências esperadas.
    """

    resultados = buscar_trechos(
        vector_store=vector_store,
        pergunta=caso["pergunta"],
        k=k,
        linha=caso["linha"],
        numero_oso=caso["numero_oso"],
    )

    arquivo_esperado = (
        caso["arquivo_esperado"]
    )

    paginas_esperadas = {
        int(pagina)
        for pagina in caso["paginas_esperadas"]
    }

    itens_esperados = {
        (arquivo_esperado, pagina)
        for pagina in paginas_esperadas
    }

    itens_recuperados = set()

    evidencias_corretas = []

    detalhes_resultados = []

    primeiro_rank_correto = None

    # --------------------------------------------------------
    # ANALISAR CADA CHUNK RECUPERADO
    # --------------------------------------------------------

    for rank, (documento, distancia) in enumerate(
        resultados,
        start=1,
    ):

        arquivo = obter_nome_arquivo(
            documento
        )

        pagina = obter_pagina(
            documento
        )

        detalhes_resultados.append({
            "rank": rank,
            "arquivo": arquivo,
            "pagina": pagina,
            "distancia": round(float(distancia), 4),
        })

        if pagina is not None:

            itens_recuperados.add(
                (arquivo, pagina)
            )

        identificador = (
            arquivo,
            pagina,
        )

        # Verifica se o resultado corresponde
        # ao arquivo e à página esperados.
        if identificador in itens_esperados:

            if primeiro_rank_correto is None:
                primeiro_rank_correto = rank

            evidencias_corretas.append(
                documento.page_content
            )

    # --------------------------------------------------------
    # HIT@K
    # --------------------------------------------------------

    hit_at_k = int(
        primeiro_rank_correto is not None
    )

    # --------------------------------------------------------
    # MRR
    # --------------------------------------------------------

    mrr = (
        1 / primeiro_rank_correto
        if primeiro_rank_correto
        else 0.0
    )

    # --------------------------------------------------------
    # PRECISION@K E RECALL@K POR PÁGINA
    # --------------------------------------------------------

    relevantes = (
        itens_recuperados & itens_esperados
    )

    precision = (
        len(relevantes) / len(itens_recuperados)
        if itens_recuperados
        else 0.0
    )

    recall = (
        len(relevantes) / len(itens_esperados)
        if itens_esperados
        else 0.0
    )

    # --------------------------------------------------------
    # COBERTURA DOS TERMOS ESPERADOS
    # --------------------------------------------------------

    texto_evidencia = normalizar_texto(
        " ".join(evidencias_corretas)
    )

    termos_esperados = caso[
        "termos_esperados"
    ]

    termos_encontrados = [
        termo
        for termo in termos_esperados
        if normalizar_texto(termo) in texto_evidencia
    ]

    cobertura_termos = (
        len(termos_encontrados)
        / len(termos_esperados)
        if termos_esperados
        else 0.0
    )

    # --------------------------------------------------------
    # CLASSIFICAÇÃO
    # --------------------------------------------------------

    if (
        hit_at_k
        and cobertura_termos >= limiar_cobertura
    ):

        status = "APROVADO"

    elif hit_at_k:

        status = "PARCIAL"

    else:

        status = "REPROVADO"

    # --------------------------------------------------------
    # RESULTADO
    # --------------------------------------------------------

    return {
        "id": caso["id"],
        "pergunta": caso["pergunta"],
        "linha": caso["linha"],
        "numero_oso": caso["numero_oso"],
        "k": k,
        "hit_at_k": hit_at_k,
        "mrr": round(mrr, 4),
        "precision_paginas_at_k": round(precision, 4),
        "recall_paginas_at_k": round(recall, 4),
        "cobertura_termos": round(cobertura_termos, 4),
        "termos_encontrados": termos_encontrados,
        "paginas_esperadas": sorted(paginas_esperadas),
        "paginas_recuperadas": sorted({
            pagina
            for arquivo, pagina in itens_recuperados
            if arquivo == arquivo_esperado
        }),
        "status": status,
        "resultados": detalhes_resultados,
    }


# ============================================================
# 6. SALVAR RELATÓRIO CSV
# ============================================================

def salvar_csv(resultados: list[dict]) -> None:
    """
    Salva os resultados individuais.
    """

    campos = [
        "id",
        "pergunta",
        "linha",
        "numero_oso",
        "k",
        "hit_at_k",
        "mrr",
        "precision_paginas_at_k",
        "recall_paginas_at_k",
        "cobertura_termos",
        "termos_encontrados",
        "paginas_esperadas",
        "paginas_recuperadas",
        "status",
        "resultados",
    ]

    PASTA_RESULTADOS.mkdir(
        parents=True,
        exist_ok=True,
    )

    with ARQUIVO_CSV.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as arquivo:

        escritor = csv.DictWriter(
            arquivo,
            fieldnames=campos,
            delimiter=";",
        )

        escritor.writeheader()

        for resultado in resultados:

            linha = resultado.copy()

            for campo in (
                "termos_encontrados",
                "paginas_esperadas",
                "paginas_recuperadas",
                "resultados",
            ):

                linha[campo] = json.dumps(
                    linha[campo],
                    ensure_ascii=False,
                )

            escritor.writerow(linha)


# ============================================================
# 7. CALCULAR MÉTRICAS GERAIS
# ============================================================

def calcular_resumo(
    resultados: list[dict],
) -> dict:
    """
    Calcula médias das métricas do benchmark.
    """

    quantidade = len(resultados)

    if not quantidade:
        return {
            "total_casos": 0,
            "observacao": "Nenhum caso foi avaliado."
        }

    return {
        "total_casos": quantidade,

        "aprovados": sum(
            r["status"] == "APROVADO"
            for r in resultados
        ),

        "parciais": sum(
            r["status"] == "PARCIAL"
            for r in resultados
        ),

        "reprovados": sum(
            r["status"] == "REPROVADO"
            for r in resultados
        ),

        "hit_rate_at_k": round(
            mean(r["hit_at_k"] for r in resultados),
            4,
        ),

        "mrr_medio": round(
            mean(r["mrr"] for r in resultados),
            4,
        ),

        "precision_media_paginas": round(
            mean(
                r["precision_paginas_at_k"]
                for r in resultados
            ),
            4,
        ),

        "recall_medio_paginas": round(
            mean(
                r["recall_paginas_at_k"]
                for r in resultados
            ),
            4,
        ),

        "cobertura_media_termos": round(
            mean(
                r["cobertura_termos"]
                for r in resultados
            ),
            4,
        ),
    }


# ============================================================
# 8. EXECUÇÃO DO BENCHMARK
# ============================================================

def executar_benchmark() -> None:
    """
    Executa todas as perguntas do benchmark.
    """

    print("\n" + "=" * 65)
    print("BENCHMARK DE RECUPERAÇÃO RAG DAS OSOs")
    print("=" * 65)

    benchmark = carregar_benchmark()

    configuracao = benchmark["configuracao"]

    k = configuracao["k"]

    limiar = configuracao[
        "limiar_cobertura_termos"
    ]

    casos = benchmark["casos"]

    print(f"Benchmark: {benchmark['nome']}")
    print(f"Total de casos: {len(casos)}")
    print(f"Quantidade de resultados: {k}")

    print("\nConectando ao Chroma...")

    vector_store = abrir_banco_rag()

    print("Chroma conectado.")

    resultados = []

    # --------------------------------------------------------
    # EXECUÇÃO INDIVIDUAL
    # --------------------------------------------------------

    for indice, caso in enumerate(
        casos,
        start=1,
    ):

        print("\n" + "-" * 65)

        print(
            f"[{indice}/{len(casos)}] {caso['id']}"
        )

        print("Pergunta:", caso["pergunta"])

        try:

            resultado = avaliar_caso(
                caso=caso,
                vector_store=vector_store,
                k=k,
                limiar_cobertura=limiar,
            )

            resultados.append(resultado)

            print(
                "Hit@K:",
                resultado["hit_at_k"],
            )

            print(
                "MRR:",
                resultado["mrr"],
            )

            print(
                "Cobertura dos termos:",
                resultado["cobertura_termos"],
            )

            print(
                "Status:",
                resultado["status"],
            )

            for item in resultado["resultados"]:

                print(
                    f"  Rank {item['rank']} | "
                    f"Página {item['pagina']} | "
                    f"Distância {item['distancia']}"
                )

        except Exception as erro:

            mensagem = (
                f"{type(erro).__name__}: {erro}"
            )

            print("\nERRO:", mensagem)

            # Evita repetir chamadas quando a API
            # estiver indisponível ou sem cota.
            print(
                "Benchmark interrompido para evitar "
                "chamadas adicionais."
            )

            break

    # --------------------------------------------------------
    # RELATÓRIO
    # --------------------------------------------------------

    salvar_csv(resultados)

    resumo = calcular_resumo(resultados)

    with ARQUIVO_JSON.open(
        "w",
        encoding="utf-8",
    ) as arquivo:

        json.dump(
            resumo,
            arquivo,
            ensure_ascii=False,
            indent=4,
        )

    print("\n" + "=" * 65)
    print("RESUMO DO BENCHMARK")
    print("=" * 65)

    for nome, valor in resumo.items():

        print(f"{nome}: {valor}")

    print("\nARQUIVOS GERADOS:")

    print(ARQUIVO_CSV)
    print(ARQUIVO_JSON)

    print("=" * 65)


if __name__ == "__main__":

    executar_benchmark()
