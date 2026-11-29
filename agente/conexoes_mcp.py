
"""
GERENCIAMENTO DAS CONEXÕES MCP

Responsabilidades:
1. Configurar os servidores MCP.
2. Definir os comandos de inicialização.
3. Configurar o fuso horário do servidor comunitário.
4. Conectar aos servidores.
5. Disponibilizar suas ferramentas ao agente.

Servidores utilizados:

1. transporte:
   Servidor MCP próprio do projeto.

2. time:
   Servidor MCP comunitário mcp-server-time.
"""

import os
import sys

from pathlib import Path
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from langchain.mcp import MCPAdapter


# ============================================================
# 1. CAMINHO DO PROJETO
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

load_dotenv(RAIZ_PROJETO / ".env")


# ============================================================
# 2. CONFIGURAÇÃO DOS SERVIDORES
# ============================================================

def criar_configuracao_servidores_mcp() -> dict:
    """
    Monta a configuração dos servidores MCP.

    Cada servidor possui:
    - command: executável utilizado.
    - args: argumentos de inicialização.
    - cwd: diretório de execução.

    O fuso horário é configurado pelo arquivo .env.
    """

    fuso_horario = os.getenv(
        "MCP_TIMEZONE",
        "America/Fortaleza",
    )

    servidores = {

        # ----------------------------------------------------
        # MCP PRÓPRIO
        # ----------------------------------------------------

        "transporte": {
            "command": sys.executable,
            "args": [
                "-m",
                "server_mcp.servidor",
            ],
            "cwd": str(RAIZ_PROJETO),
        },

        # ----------------------------------------------------
        # MCP DA COMUNIDADE
        # ----------------------------------------------------

        "time": {
            "command": sys.executable,
            "args": [
                "-m",
                "mcp_server_time",
                f"--local-timezone={fuso_horario}",
            ],
            "cwd": str(RAIZ_PROJETO),
        },
    }

    return servidores


# ============================================================
# 3. CONEXÃO COM OS SERVIDORES MCP
# ============================================================

@asynccontextmanager
async def conectar_servidores_mcp():
    """
    Abre a conexão com os servidores MCP.

    O MCPAdapter administra a comunicação com os servidores
    e disponibiliza suas ferramentas ao LangChain.

    As ferramentas são disponibilizadas enquanto a conexão
    permanece aberta.

    O executor deve executar o agente dentro deste contexto
    para que as ferramentas continuem disponíveis.
    """

    configuracao = {
        "mcpServers": criar_configuracao_servidores_mcp()
    }

    adapter = MCPAdapter(configuracao)

    async with adapter:

        ferramentas = await adapter.list_tools()

        yield ferramentas
