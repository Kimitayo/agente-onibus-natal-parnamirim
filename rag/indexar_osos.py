
"""
Módulo responsável por indexar as OSOs no Chroma.

Responsabilidades:
1. Carregar os Documents das OSOs.
2. Dividir os documentos em chunks.
3. Configurar os embeddings do Gemini.
4. Criar ou abrir o banco Chroma.
5. Indexar os chunks em pequenos lotes.
6. Respeitar os limites de utilização da API.
7. Retomar a indexação sem reprocessar chunks já salvos.
8. Validar a indexação ao final.

A indexação utiliza IDs determinísticos para identificar
cada chunk e permitir a retomada após interrupções.
"""

from __future__ import annotations

import math
import re
import time

from langchain_core.documents import Document

from rag.documentos import carregar_documentos_osos
from rag.chunking import dividir_documentos
from rag.indice import (
    PASTA_BANCO,
    NOME_COLECAO,
    criar_embeddings,
    criar_vector_store,
)


# ============================================================
# 1. CONFIGURAÇÕES
# ============================================================

# Reduzimos de 50 para 5 chunks por lote.
TAMANHO_LOTE = 5

# Intervalo entre os lotes para controlar o consumo por minuto.
PAUSA_ENTRE_LOTES = 4.0

# Número máximo de tentativas em caso de erro de cota.
MAX_TENTATIVAS = 5

# Tempo adicional ao aguardar a liberação da cota.
TEMPO_EXTRA_ESPERA = 5


# ============================================================
# 2. GERAÇÃO DOS IDENTIFICADORES
# ============================================================

def gerar_ids(chunks: list[Document]) -> list[str]:
    """
    Gera identificadores determinísticos para os chunks.

    Exemplo:
        oso-chunk-00000
        oso-chunk-00001
        oso-chunk-00002

    Mantendo a mesma ordem e configuração do chunking,
    os identificadores serão os mesmos em novas execuções.
    """

    return [
        f"oso-chunk-{indice:05d}"
        for indice in range(len(chunks))
    ]


# ============================================================
# 3. IDENTIFICAÇÃO DE ERROS DE COTA
# ============================================================

def eh_erro_de_cota(erro: Exception) -> bool:
    """
    Identifica erros de limite de utilização da API Gemini.

    Exemplos:
        429 RESOURCE_EXHAUSTED
        Quota exceeded
        Rate limit exceeded
    """

    mensagem = str(erro).lower()

    return (
        "429" in mensagem
        or "resource_exhausted" in mensagem
        or "quota exceeded" in mensagem
        or "rate limit" in mensagem
    )


# ============================================================
# 4. CÁLCULO DO TEMPO DE ESPERA
# ============================================================

def calcular_tempo_espera(
    erro: Exception,
    tentativa: int,
) -> int:
    """
    Procura o tempo recomendado pelo próprio Google na mensagem.

    Exemplo:
        retry in 43.754499165s

    Caso não encontre essa informação, utiliza espera
    progressiva para as próximas tentativas.
    """

    mensagem = str(erro)

    correspondencia = re.search(
        r"retry in\s+([\d.]+)\s*s",
        mensagem,
        flags=re.IGNORECASE,
    )

    if correspondencia:

        segundos = float(correspondencia.group(1))

        return (
            math.ceil(segundos)
            + TEMPO_EXTRA_ESPERA
        )

    # Espera progressiva:
    # 30, 60, 120 e 180 segundos.
    return min(
        30 * (2 ** (tentativa - 1)),
        180,
    )


# ============================================================
# 5. ENVIO COM NOVAS TENTATIVAS
# ============================================================

def adicionar_lote_com_retentativas(
    documentos: list[Document],
    ids: list[str],
    vector_store,
    numero_lote: int,
) -> None:
    """
    Envia um lote ao Chroma.

    Se a API retornar erro 429, aguarda o tempo recomendado
    e tenta novamente.

    Erros diferentes de limite de utilização são propagados
    imediatamente para facilitar o diagnóstico.
    """

    for tentativa in range(1, MAX_TENTATIVAS + 1):

        try:

            vector_store.add_documents(
                documents=documentos,
                ids=ids,
            )

            return

        except Exception as erro:

            if not eh_erro_de_cota(erro):
                raise

            if tentativa == MAX_TENTATIVAS:

                raise RuntimeError(
                    f"O lote {numero_lote} não pôde ser "
                    f"indexado após {MAX_TENTATIVAS} tentativas."
                ) from erro

            espera = calcular_tempo_espera(
                erro,
                tentativa,
            )

            print(
                f"\n[ALERTA] Limite de utilização do Gemini "
                f"no lote {numero_lote}."
            )

            print(
                f"Aguardando {espera} segundos "
                f"antes de tentar novamente..."
            )

            time.sleep(espera)

            print(
                f"Retomando lote {numero_lote} "
                f"(tentativa {tentativa + 1})..."
            )


# ============================================================
# 6. INDEXAÇÃO DOS CHUNKS
# ============================================================

def indexar_chunks(
    chunks: list[Document],
    vector_store,
) -> None:
    """
    Indexa os chunks no Chroma em pequenos lotes.

    Antes de enviar cada lote, verifica quais IDs já existem.

    Assim, se uma execução anterior foi interrompida,
    os chunks já armazenados são ignorados.

    Somente os chunks pendentes são enviados ao Gemini.
    """

    if not chunks:
        raise ValueError(
            "Não existem chunks para indexar."
        )

    ids = gerar_ids(chunks)

    total_chunks = len(chunks)

    total_lotes = math.ceil(
        total_chunks / TAMANHO_LOTE
    )

    total_ignorados = 0
    total_enviados = 0

    print("\nINICIANDO INDEXAÇÃO")
    print("=" * 60)

    print(f"Chunks recebidos: {total_chunks}")
    print(f"Tamanho do lote: {TAMANHO_LOTE}")
    print(f"Total de lotes: {total_lotes}")

    for inicio in range(
        0,
        total_chunks,
        TAMANHO_LOTE,
    ):

        fim = min(
            inicio + TAMANHO_LOTE,
            total_chunks,
        )

        lote = chunks[inicio:fim]
        ids_lote = ids[inicio:fim]

        numero_lote = (
            inicio // TAMANHO_LOTE
        ) + 1

        # ----------------------------------------------------
        # 6.1. CONSULTA OS IDs JÁ EXISTENTES
        # ----------------------------------------------------

        resultado_existentes = vector_store.get(
            ids=ids_lote
        )

        ids_existentes = set(
            resultado_existentes.get("ids", [])
        )

        # ----------------------------------------------------
        # 6.2. SEPARA SOMENTE OS CHUNKS PENDENTES
        # ----------------------------------------------------

        pendentes = [
            (documento, identificador)
            for documento, identificador
            in zip(lote, ids_lote)
            if identificador not in ids_existentes
        ]

        quantidade_existente = (
            len(lote) - len(pendentes)
        )

        total_ignorados += quantidade_existente

        print(
            f"\n[{numero_lote}/{total_lotes}] "
            f"Chunks {inicio + 1} até {fim}"
        )

        if not pendentes:

            print(
                "Todos os chunks deste lote "
                "já estavam armazenados. Pulando."
            )

            continue

        documentos_pendentes = [
            item[0]
            for item in pendentes
        ]

        ids_pendentes = [
            item[1]
            for item in pendentes
        ]

        print(
            f"Novos chunks: {len(documentos_pendentes)}"
        )

        print(
            f"Já existentes: {quantidade_existente}"
        )

        # ----------------------------------------------------
        # 6.3. ENVIA O LOTE AO CHROMA
        # ----------------------------------------------------

        adicionar_lote_com_retentativas(
            documentos=documentos_pendentes,
            ids=ids_pendentes,
            vector_store=vector_store,
            numero_lote=numero_lote,
        )

        total_enviados += len(documentos_pendentes)

        print(
            f"Lote {numero_lote} armazenado com sucesso."
        )

        print(
            f"Progresso: {total_ignorados + total_enviados}"
            f"/{total_chunks} chunks identificados."
        )

        # ----------------------------------------------------
        # 6.4. CONTROLA A FREQUÊNCIA DOS ENVIOS
        # ----------------------------------------------------

        if fim < total_chunks:

            time.sleep(PAUSA_ENTRE_LOTES)

    print("\nRESUMO DO ENVIO")
    print("-" * 60)

    print(f"Novos chunks armazenados: {total_enviados}")
    print(f"Chunks que já existiam: {total_ignorados}")

    print(
        f"Total de chunks identificados: "
        f"{total_enviados + total_ignorados}"
    )


# ============================================================
# 7. VALIDAÇÃO FINAL
# ============================================================

def validar_indexacao(
    chunks: list[Document],
    vector_store,
) -> None:
    """
    Confere se todos os IDs esperados estão presentes
    na coleção do Chroma.

    Não considera suficiente apenas verificar se a coleção
    possui uma quantidade maior ou igual à esperada.
    """

    ids_esperados = gerar_ids(chunks)

    resultado = vector_store.get(
        ids=ids_esperados
    )

    ids_encontrados = set(
        resultado.get("ids", [])
    )

    ids_esperados_set = set(ids_esperados)

    ids_faltantes = (
        ids_esperados_set - ids_encontrados
    )

    registros_totais = len(
        vector_store.get().get("ids", [])
    )

    print("\n" + "=" * 60)
    print("VALIDAÇÃO DA INDEXAÇÃO")
    print("=" * 60)

    print(
        f"Chunks esperados: {len(ids_esperados)}"
    )

    print(
        f"Chunks encontrados: {len(ids_encontrados)}"
    )

    print(
        f"Registros totais na coleção: {registros_totais}"
    )

    if ids_faltantes:

        print(
            f"\nChunks ausentes: {len(ids_faltantes)}"
        )

        raise RuntimeError(
            "A indexação não foi concluída. "
            "Existem chunks ausentes no Chroma."
        )

    print(
        "\nTodos os chunks esperados foram encontrados!"
    )

    print("=" * 60)


# ============================================================
# 8. EXECUÇÃO COMPLETA
# ============================================================

def executar_indexacao() -> None:
    """
    Executa o pipeline completo de indexação das OSOs.
    """

    print("\n" + "=" * 60)
    print("INDEXAÇÃO DAS OSOs NO CHROMA")
    print("=" * 60)

    # --------------------------------------------------------
    # ETAPA 1: LOADING
    # --------------------------------------------------------

    print("\nETAPA 1 - CARREGANDO DOCUMENTOS")

    documentos = carregar_documentos_osos()

    print(
        f"Documents carregados: {len(documentos)}"
    )

    # --------------------------------------------------------
    # ETAPA 2: CHUNKING
    # --------------------------------------------------------

    print("\nETAPA 2 - DIVIDINDO DOCUMENTOS")

    chunks = dividir_documentos(documentos)

    print(
        f"Chunks produzidos: {len(chunks)}"
    )

    # --------------------------------------------------------
    # ETAPA 3: EMBEDDINGS
    # --------------------------------------------------------

    print("\nETAPA 3 - CONFIGURANDO EMBEDDINGS")

    embeddings = criar_embeddings()

    print(
        "Modelo Gemini configurado com sucesso."
    )

    # Não fazemos uma requisição extra de teste aqui.
    # A primeira indexação dos chunks já validará a conexão.

    # --------------------------------------------------------
    # ETAPA 4: CHROMA
    # --------------------------------------------------------

    print("\nETAPA 4 - CONECTANDO AO CHROMA")

    vector_store = criar_vector_store(
        embeddings
    )

    print(f"Coleção: {NOME_COLECAO}")
    print(f"Banco: {PASTA_BANCO}")

    # --------------------------------------------------------
    # ETAPA 5: INDEXAÇÃO
    # --------------------------------------------------------

    print("\nETAPA 5 - INDEXANDO OS CHUNKS")

    indexar_chunks(
        chunks=chunks,
        vector_store=vector_store,
    )

    # --------------------------------------------------------
    # ETAPA 6: VALIDAÇÃO
    # --------------------------------------------------------

    validar_indexacao(
        chunks=chunks,
        vector_store=vector_store,
    )

    print("\nPROCESSO FINALIZADO COM SUCESSO!")


# ============================================================
# 9. EXECUÇÃO PELO TERMINAL
# ============================================================

if __name__ == "__main__":
    executar_indexacao()
