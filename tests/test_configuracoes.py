
"""
TESTES DAS CONFIGURAÇÕES DO AGENTE

Verifica:
- Prioridade das variáveis de modelo.
- Identificação do provedor Google.
- Modelo padrão.
- Presença dos dois servidores MCP.
- Configuração do fuso horário.
"""

from agente.modelo import obter_nome_modelo

from agente.conexoes_mcp import (
    criar_configuracao_servidores_mcp,
)


# ============================================================
# TESTES DO MODELO
# ============================================================

def test_prioriza_chat_model(monkeypatch):

    monkeypatch.setenv(
        "CHAT_MODEL",
        "google_genai:gemini-3.6-flash",
    )

    monkeypatch.setenv(
        "GEMINI_MODEL",
        "gemini-2.5-flash",
    )

    assert obter_nome_modelo() == (
        "google_genai:gemini-3.6-flash"
    )


def test_utiliza_gemini_model(monkeypatch):

    monkeypatch.delenv(
        "CHAT_MODEL",
        raising=False,
    )

    monkeypatch.setenv(
        "GEMINI_MODEL",
        "gemini-3.6-flash",
    )

    assert obter_nome_modelo() == (
        "google_genai:gemini-3.6-flash"
    )


def test_adiciona_provedor_google(monkeypatch):

    monkeypatch.setenv(
        "CHAT_MODEL",
        "gemini-3.6-flash",
    )

    assert obter_nome_modelo() == (
        "google_genai:gemini-3.6-flash"
    )


def test_modelo_padrao(monkeypatch):

    monkeypatch.delenv(
        "CHAT_MODEL",
        raising=False,
    )

    monkeypatch.delenv(
        "GEMINI_MODEL",
        raising=False,
    )

    assert obter_nome_modelo() == (
        "google_genai:gemini-3.6-flash"
    )


# ============================================================
# TESTES DAS CONEXÕES MCP
# ============================================================

def test_existencia_dos_dois_servidores():

    servidores = criar_configuracao_servidores_mcp()

    assert "transporte" in servidores
    assert "time" in servidores

    assert len(servidores) == 2


def test_configuracao_servidor_transporte():

    servidores = criar_configuracao_servidores_mcp()

    transporte = servidores["transporte"]

    assert transporte["args"] == [
        "-m",
        "server_mcp.servidor",
    ]

    assert transporte["cwd"]


def test_configuracao_servidor_time():

    servidores = criar_configuracao_servidores_mcp()

    time = servidores["time"]

    assert "-m" in time["args"]
    assert "mcp_server_time" in time["args"]


def test_fuso_horario_configuravel(monkeypatch):

    monkeypatch.setenv(
        "MCP_TIMEZONE",
        "America/Fortaleza",
    )

    servidores = criar_configuracao_servidores_mcp()

    argumentos = servidores["time"]["args"]

    assert (
        "--local-timezone=America/Fortaleza"
        in argumentos
    )
