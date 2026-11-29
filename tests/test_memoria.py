
"""
TESTES UNITÁRIOS DO MÓDULO DE MEMÓRIA

Verifica:
- Geração e reutilização de thread_id.
- Criação da configuração do LangGraph.
- Localização do banco SQLite.
- Recuperação de mensagens.
- Abertura do checkpointer.
"""

import asyncio
import uuid

from types import SimpleNamespace

from agente.memoria import (
    abrir_checkpointer,
    criar_configuracao,
    obter_caminho_banco,
    obter_thread_id,
    recuperar_mensagens,
)


class GrafoFalso:
    """Simula o estado de um grafo LangGraph."""

    def __init__(self, values):
        self.values = values
        self.config_recebida = None

    async def aget_state(self, config):
        self.config_recebida = config

        return SimpleNamespace(
            values=self.values
        )


def test_gera_thread_id():
    thread_id = obter_thread_id()

    # Verifica se foi gerado um UUID válido.
    uuid.UUID(thread_id)


def test_reutiliza_thread_id():
    identificador = "conversa-teste-309"

    resultado = obter_thread_id(identificador)

    assert resultado == identificador


def test_rejeita_thread_id_vazio():
    try:
        obter_thread_id("")
        assert False, "Deveria rejeitar o identificador vazio."
    except ValueError:
        pass


def test_cria_configuracao():
    config = criar_configuracao("conversa-309")

    assert config == {
        "configurable": {
            "thread_id": "conversa-309"
        }
    }


def test_caminho_banco_respeita_env(
    tmp_path,
    monkeypatch,
):
    arquivo = tmp_path / "memoria" / "teste.sqlite"

    monkeypatch.setenv(
        "LANGGRAPH_CHECKPOINT_DB",
        str(arquivo),
    )

    resultado = obter_caminho_banco()

    assert resultado == arquivo.resolve()


def test_recupera_mensagens():
    mensagens_esperadas = [
        SimpleNamespace(content="Consultar linha 309."),
        SimpleNamespace(content="Quero os horários."),
    ]

    grafo = GrafoFalso({
        "messages": mensagens_esperadas
    })

    config = criar_configuracao("conversa-309")

    mensagens = asyncio.run(
        recuperar_mensagens(grafo, config)
    )

    assert mensagens == mensagens_esperadas
    assert grafo.config_recebida == config


def test_retorna_lista_vazia_sem_historico():
    grafo = GrafoFalso(None)

    mensagens = asyncio.run(
        recuperar_mensagens(
            grafo,
            criar_configuracao("conversa-nova"),
        )
    )

    assert mensagens == []


def test_abre_checkpointer(
    tmp_path,
    monkeypatch,
):
    arquivo = tmp_path / "dados" / "conversas.sqlite"

    monkeypatch.setenv(
        "LANGGRAPH_CHECKPOINT_DB",
        str(arquivo),
    )

    async def executar():
        async with abrir_checkpointer() as checkpointer:
            assert checkpointer is not None

    asyncio.run(executar())

    assert arquivo.exists()
