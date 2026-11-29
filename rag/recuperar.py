
"""
Módulo de Retrieval (recuperação de informações) das OSOs.

Responsabilidades:
1. Abrir o banco vetorial Chroma já indexado.
2. Receber perguntas sobre o transporte público.
3. Transformar as perguntas em embeddings.
4. Recuperar os chunks mais próximos por similaridade.
5. Permitir filtros por linha e número da OSO.
6. Apresentar os textos recuperados e suas fontes.

IMPORTANTE:
Este módulo realiza somente a recuperação de informações.
Ainda não utiliza um LLM para gerar respostas.

O banco Chroma já deve ter sido indexado previamente.
"""

from __future__ import annotations

from typing import Optional

from langchain_core.documents import Document

from rag.indice import (
    PASTA_BANCO,
    NOME_COLECAO,
    criar_embeddings,
    criar_vector_store,
)


# ============================================================
# 1. CONFIGURAÇÕES
# ============================================================

# Quantidade padrão de chunks recuperados.
K_PADRAO = 3


# ============================================================
# 2. CONSTRUÇÃO DOS FILTROS DE METADADOS
# ============================================================

def criar_filtro(
    linha: Optional[str] = None,
    numero_oso: Optional[str] = None,
) -> Optional[dict]:
    """
    Cria um filtro para restringir a busca pelos metadados.

    Exemplos:

        criar_filtro(linha="309")

        Resultado:
            {"linha": {"$eq": "309"}}

        criar_filtro(numero_oso="0002/2026")

        Resultado:
            {"numero_oso": {"$eq": "0002/2026"}}

        criar_filtro(
            linha="309",
            numero_oso="0002/2026"
        )

        Resultado:
            {
                "$and": [
                    {"linha": {"$eq": "309"}},
                    {"numero_oso": {"$eq": "0002/2026"}}
                ]
            }

    Se nenhum filtro for informado, retorna None.
    """

    condicoes = []

    if linha:
        condicoes.append(
            {"linha": {"$eq": linha}}
        )

    if numero_oso:
        condicoes.append(
            {"numero_oso": {"$eq": numero_oso}}
        )

    if not condicoes:
        return None

    if len(condicoes) == 1:
        return condicoes[0]

    return {
        "$and": condicoes
    }


# ============================================================
# 3. RECUPERAÇÃO DOS CHUNKS
# ============================================================

def buscar_trechos(
    vector_store,
    pergunta: str,
    k: int = K_PADRAO,
    linha: Optional[str] = None,
    numero_oso: Optional[str] = None,
) -> list[tuple[Document, float]]:
    """
    Recupera os chunks mais próximos semanticamente da pergunta.

    Args:
        vector_store:
            Banco vetorial Chroma.

        pergunta:
            Pergunta realizada pelo usuário.

        k:
            Quantidade de chunks que serão recuperados.

        linha:
            Filtro opcional pelo código da linha.

        numero_oso:
            Filtro opcional pelo número da OSO.

    Returns:
        Lista de pares contendo:
            - Document recuperado.
            - Distância de similaridade.
    """

    if not pergunta or not pergunta.strip():
        raise ValueError(
            "A pergunta não pode estar vazia."
        )

    if k < 1:
        raise ValueError(
            "O valor de k deve ser maior que zero."
        )

    # Monta o filtro com base nos metadados informados.
    filtro = criar_filtro(
        linha=linha,
        numero_oso=numero_oso,
    )

    # Recupera os chunks mais próximos.
    resultados = vector_store.similarity_search_with_score(
        query=pergunta,
        k=k,
        filter=filtro,
    )

    return resultados


# ============================================================
# 4. EXIBIÇÃO DOS RESULTADOS
# ============================================================

def imprimir_resultados(
    resultados: list[tuple[Document, float]],
) -> None:
    """
    Exibe os documentos recuperados e suas respectivas fontes.

    A distância é apresentada para permitir analisar
    a proximidade entre a pergunta e os chunks encontrados.
    """

    print("\n" + "=" * 65)
    print("RESULTADOS DA RECUPERAÇÃO")
    print("=" * 65)

    if not resultados:

        print(
            "Nenhum trecho encontrado com os filtros informados."
        )

        print("=" * 65)

        return

    print(
        f"Total de trechos recuperados: {len(resultados)}"
    )

    for indice, (documento, distancia) in enumerate(
        resultados,
        start=1,
    ):

        metadados = documento.metadata

        print("\n" + "-" * 65)

        print(f"RESULTADO {indice}")

        print("-" * 65)

        # Distância retornada pelo Chroma.
        print(
            f"Distância de cosseno: {distancia:.4f}"
        )

        # Informações da OSO.
        print(
            f"OSO: {metadados.get('numero_oso', 'Não informada')}"
        )

        print(
            f"Linha: {metadados.get('linha', 'Não informada')}"
        )

        print(
            f"Nome da linha: {metadados.get('nome_linha', 'Não informado')}"
        )

        print(
            f"Empresa: {metadados.get('empresa', 'Não informada')}"
        )

        print(
            f"Vigência: {metadados.get('vigencia', 'Não informada')}"
        )

        # Origem e página.
        arquivo = (
            metadados.get("arquivo_origem")
            or metadados.get("source")
            or "Não informado"
        )

        print(f"Arquivo: {arquivo}")

        print(
            f"Página: {metadados.get('page', 'Não informada')}"
        )

        # Conteúdo recuperado.
        print("\nCONTEÚDO RECUPERADO:")

        print(documento.page_content)

    print("\n" + "=" * 65)


# ============================================================
# 5. EXECUÇÃO INTERATIVA
# ============================================================

def executar_busca() -> None:
    """
    Abre o Chroma e permite realizar perguntas pelo terminal.

    O usuário pode escolher:
    - A pergunta.
    - Quantidade de resultados.
    - Filtro por linha.
    - Filtro por número da OSO.

    Digite 'sair' para encerrar.
    """

    print("\n" + "=" * 65)
    print("RAG - RECUPERAÇÃO DE INFORMAÇÕES DAS OSOs")
    print("=" * 65)

    print(f"Coleção: {NOME_COLECAO}")
    print(f"Banco: {PASTA_BANCO}")

    # --------------------------------------------------------
    # 5.1. ABRE O MODELO E O BANCO
    # --------------------------------------------------------

    print("\nCarregando modelo de embeddings...")

    embeddings = criar_embeddings()

    print("Modelo carregado.")

    print("\nAbrindo banco vetorial...")

    vector_store = criar_vector_store(
        embeddings
    )

    print("Chroma conectado com sucesso!")

    # --------------------------------------------------------
    # 5.2. RECEBE AS PERGUNTAS
    # --------------------------------------------------------

    while True:

        print("\n" + "=" * 65)

        pergunta = input(
            "\nDigite sua pergunta (ou 'sair'): "
        ).strip()

        if pergunta.lower() in {"sair", "exit"}:
            print("\nEncerrando a recuperação.")
            break

        if not pergunta:
            print("Digite uma pergunta válida.")
            continue

        # ----------------------------------------------------
        # 5.3. RECEBE O VALOR DE K
        # ----------------------------------------------------

        entrada_k = input(
            f"Quantidade de trechos [padrão {K_PADRAO}]: "
        ).strip()

        try:

            k = (
                int(entrada_k)
                if entrada_k
                else K_PADRAO
            )

            if k < 1:
                raise ValueError

        except ValueError:

            print(
                "Valor de k inválido. Utilize um inteiro positivo."
            )

            continue

        # ----------------------------------------------------
        # 5.4. RECEBE OS FILTROS
        # ----------------------------------------------------

        linha = input(
            "Filtrar por linha? (ex.: 309 ou L-54; Enter para ignorar): "
        ).strip() or None

        numero_oso = input(
            "Filtrar por número da OSO? (ex.: 0002/2026; Enter para ignorar): "
        ).strip() or None

        # ----------------------------------------------------
        # 5.5. EXECUTA A RECUPERAÇÃO
        # ----------------------------------------------------

        print("\nPesquisando no Chroma...")

        try:

            resultados = buscar_trechos(
                vector_store=vector_store,
                pergunta=pergunta,
                k=k,
                linha=linha,
                numero_oso=numero_oso,
            )

            imprimir_resultados(resultados)

        except Exception as erro:

            print("\nERRO DURANTE A RECUPERAÇÃO")

            print(f"Tipo: {type(erro).__name__}")

            print(f"Detalhes: {erro}")

            print(
                "\nVerifique a conexão com o Gemini, "
                "a chave de API e os filtros informados."
            )


# ============================================================
# 6. EXECUÇÃO PELO TERMINAL
# ============================================================

if __name__ == "__main__":

    executar_busca()
