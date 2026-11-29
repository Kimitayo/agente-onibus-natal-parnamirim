
"""
GERENCIAMENTO DA MEMÓRIA CONVERSACIONAL

Responsabilidades:
1. Definir onde o banco SQLite será armazenado.
2. Abrir e configurar o checkpointer do LangGraph.
3. Gerenciar a identificação de cada conversa (thread_id).
4. Criar a configuração necessária para recuperar uma conversa.
5. Recuperar as mensagens anteriores de uma conversa.

O SQLite permite persistir os estados do agente entre execuções.
O thread_id permite separar o histórico de diferentes conversas.
"""

from __future__ import annotations

import os
import uuid

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver


# ============================================================
# 1. CAMINHOS DO PROJETO
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

# Carrega as configurações da raiz do projeto.
load_dotenv(RAIZ_PROJETO / ".env")

# Mantém o caminho antigo como padrão para preservar
# a continuidade com o banco utilizado anteriormente.
CAMINHO_PADRAO_BANCO = "dados/agente/checkpoints.sqlite"


# ============================================================
# 2. LOCALIZAÇÃO DO BANCO SQLITE
# ============================================================

def obter_caminho_banco() -> Path:
    """
    Define o caminho do banco SQLite.

    A variável LANGGRAPH_CHECKPOINT_DB pode ser configurada
    no arquivo .env.

    Se o caminho for relativo, será interpretado a partir
    da raiz do projeto.

    Se não existir configuração, utiliza o caminho padrão.
    """

    caminho_configurado = os.getenv(
        "LANGGRAPH_CHECKPOINT_DB",
        CAMINHO_PADRAO_BANCO,
    )

    caminho = Path(caminho_configurado).expanduser()

    if not caminho.is_absolute():
        caminho = RAIZ_PROJETO / caminho

    return caminho.resolve()


# ============================================================
# 3. ABERTURA DO CHECKPOINTER
# ============================================================

@asynccontextmanager
async def abrir_checkpointer() -> AsyncIterator[AsyncSqliteSaver]:
    """
    Abre o banco SQLite e disponibiliza o checkpointer.

    O checkpointer é responsável por salvar e recuperar
    os estados do grafo LangGraph.

    O banco é criado automaticamente caso ainda não exista.
    """

    caminho_banco = obter_caminho_banco()

    # Cria a pasta de destino, caso necessário.
    caminho_banco.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Abre a conexão assíncrona com o SQLite.
    async with AsyncSqliteSaver.from_conn_string(
        str(caminho_banco)
    ) as checkpointer:

        # Prepara a estrutura interna do banco.
        await checkpointer.setup()

        # Disponibiliza o checkpointer para o agente.
        yield checkpointer


# ============================================================
# 4. IDENTIFICAÇÃO DA CONVERSA
# ============================================================

def obter_thread_id(
    thread_id: str | None = None,
) -> str:
    """
    Obtém o identificador de uma conversa.

    Se nenhum identificador for informado, gera um UUID.

    Se um identificador existente for informado,
    ele será preservado para recuperar a conversa anterior.
    """

    if thread_id is None:
        return str(uuid.uuid4())

    thread_id = str(thread_id).strip()

    if not thread_id:
        raise ValueError(
            "O thread_id não pode ser vazio."
        )

    return thread_id


# ============================================================
# 5. CONFIGURAÇÃO DA CONVERSA
# ============================================================

def criar_configuracao(
    thread_id: str,
) -> dict[str, dict[str, str]]:
    """
    Cria a configuração exigida pelo LangGraph
    para identificar a conversa.

    O thread_id informa ao checkpointer qual histórico
    deve ser recuperado ou atualizado.
    """

    return {
        "configurable": {
            "thread_id": obter_thread_id(thread_id)
        }
    }


# ============================================================
# 6. RECUPERAÇÃO DAS MENSAGENS
# ============================================================

async def recuperar_mensagens(
    grafo: Any,
    config: dict[str, Any],
) -> list[Any]:
    """
    Recupera as mensagens anteriores de uma conversa.

    Utiliza a configuração da sessão para consultar
    o estado persistido pelo checkpointer.

    Se ainda não existir histórico, retorna uma lista vazia.
    """

    snapshot = await grafo.aget_state(config)

    if snapshot is None or not snapshot.values:
        return []

    mensagens = snapshot.values.get(
        "messages",
        [],
    )

    return list(mensagens)
