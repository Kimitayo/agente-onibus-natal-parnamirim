
"""
Módulo de configuração dos embeddings e do banco vetorial.

Responsabilidades:
1. Carregar a chave de API do Gemini.
2. Configurar o modelo Gemini Embeddings.
3. Configurar o banco vetorial Chroma.
4. Definir onde o banco será armazenado no projeto.

Este módulo centraliza as configurações para que outros
módulos possam reutilizar o mesmo modelo e banco vetorial.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_chroma import Chroma


# ============================================================
# 1. CAMINHOS E CONFIGURAÇÕES
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

# Diretório onde o Chroma armazenará os dados permanentemente.
PASTA_BANCO = (
    RAIZ_PROJETO
    / "dados"
    / "rag"
    / "chroma_osos"
)

# Nome da coleção dentro do Chroma.
NOME_COLECAO = "osos_sttu_v1"

# Modelo utilizado para gerar os embeddings.
MODELO_EMBEDDING = "gemini-embedding-001"

# Métrica utilizada para comparar os vetores.
METRICA_DISTANCIA = "cosine"


# ============================================================
# 2. CARREGAMENTO DAS VARIÁVEIS DE AMBIENTE
# ============================================================

# Carrega as variáveis do arquivo .env localizado na raiz.
load_dotenv(RAIZ_PROJETO / ".env")


def obter_chave_api() -> str:
    """
    Recupera a chave de API do Google.

    Aceita os nomes:
    - GOOGLE_API_KEY
    - GEMINI_API_KEY

    A chave não é impressa nem armazenada no código.
    """

    chave = (
        os.getenv("GOOGLE_API_KEY")
        or os.getenv("GEMINI_API_KEY")
    )

    if not chave:
        raise RuntimeError(
            "Chave de API do Gemini não encontrada.\n"
            "Configure GOOGLE_API_KEY ou GEMINI_API_KEY "
            "no arquivo .env da raiz do projeto."
        )

    return chave


# ============================================================
# 3. CRIAÇÃO DO MODELO DE EMBEDDINGS
# ============================================================

def criar_embeddings() -> GoogleGenerativeAIEmbeddings:
    """
    Configura o modelo Gemini responsável pelos embeddings.

    O modelo será utilizado para:
    - Transformar os chunks em vetores.
    - Transformar futuras perguntas em vetores de consulta.

    A integração diferencia automaticamente os tipos de tarefa
    quando utilizamos embed_documents() e embed_query().
    """

    embeddings = GoogleGenerativeAIEmbeddings(
        model=MODELO_EMBEDDING,
        google_api_key=obter_chave_api(),
    )

    return embeddings


# ============================================================
# 4. CRIAÇÃO DO BANCO VETORIAL
# ============================================================

def criar_vector_store(
    embeddings: GoogleGenerativeAIEmbeddings | None = None,
) -> Chroma:
    """
    Cria ou abre o banco vetorial Chroma.

    Se o banco ainda não existir, será criado.
    Se já existir, será reutilizado.

    Args:
        embeddings:
            Modelo utilizado para gerar os vetores.

    Returns:
        Instância do banco vetorial Chroma.
    """

    # Cria a pasta de armazenamento, caso ainda não exista.
    PASTA_BANCO.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Se nenhum modelo for recebido, cria um novo.
    if embeddings is None:
        embeddings = criar_embeddings()

    vector_store = Chroma(
        collection_name=NOME_COLECAO,
        embedding_function=embeddings,
        persist_directory=str(PASTA_BANCO),
        collection_metadata={
            "hnsw:space": METRICA_DISTANCIA
        },
    )

    return vector_store


# ============================================================
# 5. EXECUÇÃO DE TESTE
# ============================================================

if __name__ == "__main__":

    print("\nCONFIGURAÇÃO DO RAG")
    print("=" * 60)

    print(f"Modelo: {MODELO_EMBEDDING}")
    print(f"Coleção: {NOME_COLECAO}")
    print(f"Banco: {PASTA_BANCO}")

    # Testa a conexão com o modelo.
    embeddings = criar_embeddings()

    vetor = embeddings.embed_query(
        "Teste de embeddings para consulta das OSOs."
    )

    print("\nCONEXÃO COM GEMINI")
    print("-" * 60)

    print("Embedding gerado com sucesso!")
    print(f"Dimensões do vetor: {len(vetor)}")

    # Cria ou abre o banco vetorial.
    vector_store = criar_vector_store(embeddings)

    quantidade = len(
        vector_store.get()["ids"]
    )

    print("\nBANCO VETORIAL")
    print("-" * 60)

    print(f"Coleção: {NOME_COLECAO}")
    print(f"Registros já armazenados: {quantidade}")
    print(f"Diretório: {PASTA_BANCO}")

    print("=" * 60)
