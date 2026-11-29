
"""
Módulo de chunking das OSOs para o RAG.

Responsabilidades:
1. Carregar os Documents produzidos pelo módulo documentos.py.
2. Dividir cada página em trechos menores (chunks).
3. Preservar os metadados de cada Document.
4. Apresentar estatísticas para validar a divisão.

Estratégia:
- RecursiveCharacterTextSplitter
- chunk_size = 1000
- chunk_overlap = 150

Os chunks permanecem em memória nesta etapa.
A persistência será realizada posteriormente no Chroma.
"""

from collections import Counter
from typing import List

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag.documentos import carregar_documentos_osos


# ============================================================
# 1. CONFIGURAÇÕES DO CHUNKING
# ============================================================

# Tamanho máximo desejado de cada chunk, em caracteres.
CHUNK_SIZE = 1000

# Quantidade de caracteres repetidos entre chunks consecutivos.
CHUNK_OVERLAP = 150


# ============================================================
# 2. CRIAÇÃO DO TEXT SPLITTER
# ============================================================

def criar_text_splitter() -> RecursiveCharacterTextSplitter:
    """
    Cria o divisor de texto utilizado pelo RAG.

    O RecursiveCharacterTextSplitter tenta preservar a estrutura
    do texto, utilizando diferentes separadores antes de recorrer
    a cortes menores.

    Retorna:
        Uma instância de RecursiveCharacterTextSplitter.
    """

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )

    return splitter


# ============================================================
# 3. DIVISÃO DOS DOCUMENTS EM CHUNKS
# ============================================================

def dividir_documentos(
    documentos: List[Document]
) -> List[Document]:
    """
    Recebe os Documents carregados e divide seu conteúdo em chunks.

    O método split_documents preserva os metadados originais.

    Exemplo:

        Document original:
            page_content = "Texto da página..."
            metadata = {
                "source": "oso_309.pdf",
                "page": 1,
                "linha": "309"
            }

        Após a divisão:

            Chunk 1:
                page_content = "Primeiro trecho..."
                metadata = {
                    "source": "oso_309.pdf",
                    "page": 1,
                    "linha": "309"
                }

            Chunk 2:
                page_content = "Segundo trecho..."
                metadata = {
                    "source": "oso_309.pdf",
                    "page": 1,
                    "linha": "309"
                }

    Retorna:
        Lista de Documents menores (chunks).
    """

    if not documentos:
        raise ValueError(
            "Nenhum Document foi recebido para realizar o chunking."
        )

    splitter = criar_text_splitter()

    chunks = splitter.split_documents(documentos)

    return chunks


# ============================================================
# 4. VALIDAÇÃO DOS CHUNKS
# ============================================================

def validar_chunks(chunks: List[Document]) -> None:
    """
    Verifica se os chunks foram criados corretamente.

    Confere:
    - Se existem chunks.
    - Se não existem chunks vazios.
    - Se os metadados de origem foram preservados.
    - Se os tamanhos respeitam o limite configurado.
    """

    if not chunks:
        raise ValueError(
            "O chunking não produziu nenhum trecho."
        )

    chunks_vazios = [
        chunk for chunk in chunks
        if not chunk.page_content.strip()
    ]

    chunks_sem_origem = [
        chunk for chunk in chunks
        if not chunk.metadata.get("source")
    ]

    chunks_sem_pagina = [
        chunk for chunk in chunks
        if "page" not in chunk.metadata
    ]

    chunks_acima_limite = [
        chunk for chunk in chunks
        if len(chunk.page_content) > CHUNK_SIZE
    ]

    print("\n" + "=" * 60)
    print("VALIDAÇÃO DOS CHUNKS")
    print("=" * 60)

    print(f"Chunks vazios: {len(chunks_vazios)}")
    print(f"Chunks sem arquivo de origem: {len(chunks_sem_origem)}")
    print(f"Chunks sem página: {len(chunks_sem_pagina)}")
    print(f"Chunks acima do limite: {len(chunks_acima_limite)}")

    if (
        chunks_vazios
        or chunks_sem_origem
        or chunks_sem_pagina
        or chunks_acima_limite
    ):
        print("\nATENÇÃO: foram encontrados problemas.")

    else:
        print("\nTodos os testes básicos foram aprovados!")

    print("=" * 60)


# ============================================================
# 5. RELATÓRIO DO CHUNKING
# ============================================================

def imprimir_resumo(
    documentos: List[Document],
    chunks: List[Document],
) -> None:
    """
    Apresenta estatísticas sobre a divisão dos documentos.

    Permite comparar a quantidade de Documents originais
    com a quantidade de chunks produzidos.
    """

    tamanhos = [
        len(chunk.page_content)
        for chunk in chunks
    ]

    arquivos = {
        documento.metadata.get("source")
        for documento in documentos
    }

    paginas = {
        (
            documento.metadata.get("source"),
            documento.metadata.get("page"),
        )
        for documento in documentos
    }

    chunks_por_arquivo = Counter(
        chunk.metadata.get("source", "SEM ORIGEM")
        for chunk in chunks
    )

    print("\n" + "=" * 60)
    print("RELATÓRIO DE CHUNKING DAS OSOs")
    print("=" * 60)

    print(f"Arquivos originais: {len(arquivos)}")
    print(f"Documents de entrada: {len(documentos)}")
    print(f"Páginas de origem: {len(paginas)}")
    print(f"Chunks produzidos: {len(chunks)}")

    print("\nCONFIGURAÇÕES")
    print("-" * 60)

    print(f"Chunk size: {CHUNK_SIZE}")
    print(f"Chunk overlap: {CHUNK_OVERLAP}")

    print("\nTAMANHO DOS CHUNKS")
    print("-" * 60)

    print(f"Menor chunk: {min(tamanhos)} caracteres")
    print(f"Maior chunk: {max(tamanhos)} caracteres")

    media = sum(tamanhos) / len(tamanhos)

    print(f"Tamanho médio: {media:.2f} caracteres")

    print("\nCHUNKS POR DOCUMENTO")
    print("-" * 60)

    for arquivo, quantidade in chunks_por_arquivo.most_common(5):
        print(f"{arquivo}: {quantidade} chunks")

    print("\nEXEMPLO DE CHUNK")
    print("-" * 60)

    exemplo = chunks[0]

    print("Metadados preservados:")

    for campo, valor in exemplo.metadata.items():
        print(f"{campo}: {valor}")

    print("\nConteúdo do chunk:")
    print(exemplo.page_content[:500])

    print("\n" + "=" * 60)


# ============================================================
# 6. EXECUÇÃO DIRETA DO MÓDULO
# ============================================================

if __name__ == "__main__":

    # Primeiro, carrega os 86 Documents.
    documentos = carregar_documentos_osos()

    # Depois, divide os Documents em chunks.
    chunks = dividir_documentos(documentos)

    # Valida a qualidade da divisão.
    validar_chunks(chunks)

    # Apresenta o relatório.
    imprimir_resumo(documentos, chunks)
