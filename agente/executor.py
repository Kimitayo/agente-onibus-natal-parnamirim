
"""
EXECUTOR DO AGENTE DE TRANSPORTE NATAL–PARNAMIRIM

Responsabilidades:
1. Receber a pergunta.
2. Gerenciar a identificação da conversa.
3. Abrir a memória SQLite.
4. Conectar aos servidores MCP.
5. Inicializar o modelo.
6. Construir e executar o grafo.
7. Registrar ferramentas e skills.
8. Devolver a resposta final.

A validação de entrada e saída é realizada
pelos nós de guardrails do LangGraph.
"""

from __future__ import annotations

from typing import Any

from langchain.messages import HumanMessage

from agente.modelo import criar_modelo

from agente.conexoes_mcp import (
    conectar_servidores_mcp,
)

from agente.grafo import (
    construir_grafo,
    load_skill,
)

from agente.memoria import (
    abrir_checkpointer,
    criar_configuracao,
    obter_thread_id,
    recuperar_mensagens,
)


# ============================================================
# 1. CONVERSÃO DE CONTEÚDO PARA TEXTO
# ============================================================

def extrair_texto(conteudo: Any) -> str:
    """
    Converte diferentes formatos de conteúdo em texto.
    """

    if isinstance(conteudo, str):
        return conteudo

    if isinstance(conteudo, list):

        partes = []

        for bloco in conteudo:

            if isinstance(bloco, dict):

                texto = bloco.get("text")

                if texto:
                    partes.append(texto)

            else:

                texto = getattr(bloco, "text", None)

                if texto:
                    partes.append(texto)

        return "\n".join(partes)

    return str(conteudo or "")


# ============================================================
# 2. EXECUÇÃO DA CONSULTA
# ============================================================

async def executar_consulta(
    pergunta: str,
    thread_id: str | None = None,
) -> dict:
    """
    Executa uma pergunta no agente de transporte.

    Parâmetros:
        pergunta:
            Pergunta enviada pelo usuário.

        thread_id:
            Identificador da conversa.

    Retorno:
        Dicionário contendo:
        - bloqueada
        - resposta
        - ferramentas
        - skills
        - thread_id
    """

    # --------------------------------------------------------
    # 2.1. VALIDAR SE A PERGUNTA ESTÁ VAZIA
    # --------------------------------------------------------

    pergunta = str(pergunta or "").strip()

    if not pergunta:

        raise ValueError(
            "A pergunta não pode estar vazia."
        )

    # --------------------------------------------------------
    # 2.2. IDENTIFICAR A CONVERSA
    # --------------------------------------------------------

    thread_id = obter_thread_id(thread_id)

    # --------------------------------------------------------
    # 2.3. ABRIR A MEMÓRIA SQLITE
    # --------------------------------------------------------

    async with abrir_checkpointer() as checkpointer:

        # ----------------------------------------------------
        # 2.4. CONECTAR AOS SERVIDORES MCP
        # ----------------------------------------------------

        async with conectar_servidores_mcp() as ferramentas_mcp:

            ferramentas = list(ferramentas_mcp) + [
                load_skill
            ]

            # ------------------------------------------------
            # 2.5. INICIALIZAR O MODELO
            # ------------------------------------------------

            modelo = criar_modelo()

            # ------------------------------------------------
            # 2.6. CONSTRUIR O GRAFO
            # ------------------------------------------------

            agente = construir_grafo(
                modelo=modelo,
                ferramentas=ferramentas,
                checkpointer=checkpointer,
            )

            config = criar_configuracao(thread_id)

            # ------------------------------------------------
            # 2.7. RECUPERAR O TAMANHO DO HISTÓRICO ANTERIOR
            # ------------------------------------------------

            mensagens_anteriores = await recuperar_mensagens(
                agente,
                config,
            )

            quantidade_mensagens_anteriores = len(
                mensagens_anteriores
            )

            # ------------------------------------------------
            # 2.8. EXECUTAR O GRAFO
            # ------------------------------------------------

            resultado = await agente.ainvoke(
                {
                    "messages": [
                        HumanMessage(
                            content=pergunta
                        )
                    ]
                },
                config=config,
            )

            mensagens_completas = resultado.get(
                "messages",
                [],
            )

            # ------------------------------------------------
            # 2.9. IDENTIFICAR MENSAGENS NOVAS
            # ------------------------------------------------

            if (
                len(mensagens_completas)
                >= quantidade_mensagens_anteriores
            ):

                mensagens_novas = mensagens_completas[
                    quantidade_mensagens_anteriores:
                ]

            else:

                mensagens_novas = mensagens_completas

            # ------------------------------------------------
            # 2.10. REGISTRAR FERRAMENTAS E SKILLS
            # ------------------------------------------------

            ferramentas_acionadas = []
            skills_carregadas = []

            for mensagem in mensagens_novas:

                chamadas = getattr(
                    mensagem,
                    "tool_calls",
                    [],
                ) or []

                for chamada in chamadas:

                    nome = chamada.get("name")

                    argumentos = chamada.get(
                        "args",
                        {},
                    )

                    ferramentas_acionadas.append({
                        "nome": nome,
                        "argumentos": argumentos,
                    })

                    if nome == "load_skill":

                        skill = argumentos.get("name")

                        if (
                            skill
                            and skill not in skills_carregadas
                        ):

                            skills_carregadas.append(skill)

            # ------------------------------------------------
            # 2.11. LOCALIZAR RESPOSTA FINAL
            # ------------------------------------------------

            mensagem_final = next(
                (
                    mensagem
                    for mensagem in reversed(mensagens_completas)
                    if (
                        getattr(mensagem, "type", None) == "ai"
                        and not getattr(mensagem, "tool_calls", [])
                    )
                ),
                None,
            )

            if mensagem_final is None:

                raise RuntimeError(
                    "O agente não produziu uma resposta final."
                )

            resposta = extrair_texto(
                mensagem_final.content
            )

            # ------------------------------------------------
            # 2.12. IDENTIFICAR SE FOI BLOQUEADA
            # ------------------------------------------------

            bloqueada = bool(
                resultado.get("bloqueada", False)
            )

            # ------------------------------------------------
            # 2.13. RETORNAR RESULTADO
            # ------------------------------------------------

            return {
                "bloqueada": bloqueada,
                "resposta": resposta,
                "ferramentas": ferramentas_acionadas,
                "skills": skills_carregadas,
                "thread_id": thread_id,
            }
