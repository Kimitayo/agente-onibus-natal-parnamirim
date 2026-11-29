
"""
CONFIGURAÇÃO DO MODELO DE LINGUAGEM

Responsabilidades:
1. Carregar as configurações do arquivo .env.
2. Identificar qual modelo será utilizado.
3. Validar a presença da chave de API.
4. Inicializar o modelo de linguagem.

Modelo atualmente utilizado:
Gemini 3.6 Flash.

A configuração do modelo fica separada do grafo
para permitir trocar o LLM sem alterar a arquitetura.
"""

import os

from pathlib import Path

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model


# ============================================================
# 1. CAMINHO DO PROJETO
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

load_dotenv(RAIZ_PROJETO / ".env")


# ============================================================
# 2. IDENTIFICAÇÃO DO MODELO
# ============================================================

def obter_nome_modelo() -> str:
    """
    Identifica o modelo configurado no ambiente.

    Prioridade:
    1. CHAT_MODEL
    2. GEMINI_MODEL
    3. Gemini 3.6 Flash como padrão.

    Se o provedor não estiver informado,
    adiciona automaticamente google_genai.
    """

    nome_modelo = (
        os.getenv("CHAT_MODEL")
        or os.getenv("GEMINI_MODEL")
        or "gemini-3.6-flash"
    )

    nome_modelo = nome_modelo.strip()

    if not nome_modelo:
        raise ValueError(
            "O nome do modelo não pode estar vazio."
        )

    if ":" not in nome_modelo:
        nome_modelo = f"google_genai:{nome_modelo}"

    return nome_modelo


# ============================================================
# 3. INICIALIZAÇÃO DO MODELO
# ============================================================

def criar_modelo():
    """
    Inicializa o modelo de linguagem configurado.

    Para o Google Gemini, utiliza GOOGLE_API_KEY
    ou GEMINI_API_KEY.

    CHAT_TEMPERATURE é opcional. Quando não estiver
    configurado, utiliza os padrões do provedor.
    """

    nome_modelo = obter_nome_modelo()

    # --------------------------------------------------------
    # VERIFICAÇÃO DA CHAVE DE API
    # --------------------------------------------------------

    if nome_modelo.startswith("google_genai:"):

        api_key = (
            os.getenv("GOOGLE_API_KEY")
            or os.getenv("GEMINI_API_KEY")
        )

        if not api_key:

            raise RuntimeError(
                "Configure GOOGLE_API_KEY ou GEMINI_API_KEY "
                "no arquivo .env."
            )

        # Disponibiliza a chave para a integração Google.
        if not os.getenv("GOOGLE_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = api_key

    # --------------------------------------------------------
    # PARÂMETROS DO MODELO
    # --------------------------------------------------------

    parametros = {}

    temperatura = os.getenv("CHAT_TEMPERATURE")

    if temperatura is not None:

        try:
            parametros["temperature"] = float(temperatura)

        except ValueError as erro:

            raise ValueError(
                "CHAT_TEMPERATURE precisa ser um número."
            ) from erro

    # --------------------------------------------------------
    # CRIAÇÃO DO MODELO
    # --------------------------------------------------------

    modelo = init_chat_model(
        nome_modelo,
        **parametros,
    )

    return modelo
