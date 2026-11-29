
"""
INTERFACE STREAMLIT - AGENTE DE TRANSPORTE

Responsabilidades:
1. Apresentar o chat do assistente.
2. Receber perguntas dos usuários.
3. Executar o agente LangGraph.
4. Manter um thread_id por conversa.
5. Permitir iniciar uma nova conversa.
6. Exibir as ferramentas acionadas e seus argumentos.
7. Exibir as skills carregadas.

A interface não executa consultas diretamente.
Toda a inteligência fica no agente/executor.py.

```python -m streamlit run interface/app.py```
"""

from __future__ import annotations

import asyncio
import sys
import traceback

from pathlib import Path
from uuid import uuid4

import streamlit as st

from dotenv import load_dotenv


# ============================================================
# 1. CONFIGURAÇÃO DOS CAMINHOS
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

load_dotenv(RAIZ_PROJETO / ".env")


# ============================================================
# 2. IMPORTAÇÃO DO AGENTE
# ============================================================

from agente.executor import executar_consulta


# ============================================================
# 3. CONFIGURAÇÃO DA PÁGINA
# ============================================================

st.set_page_config(
    page_title="Assistente de Transporte",
    page_icon="🚌",
    layout="centered",
)


# ============================================================
# 4. GERENCIAMENTO DAS CONVERSAS
# ============================================================

def iniciar_conversa() -> None:
    """
    Cria uma nova conversa com identificador próprio.

    O SQLite mantém os estados das conversas anteriores.
    """

    st.session_state.thread_id = str(uuid4())
    st.session_state.historico = []


if "thread_id" not in st.session_state:
    iniciar_conversa()

if "historico" not in st.session_state:
    st.session_state.historico = []


# ============================================================
# 5. EXIBIÇÃO DAS FERRAMENTAS E SKILLS
# ============================================================

def exibir_detalhes(item: dict) -> None:
    """
    Apresenta os recursos utilizados pelo agente.

    Exibe:
    - Nome das ferramentas.
    - Argumentos enviados para cada ferramenta.
    - Skills carregadas.
    """

    chamadas = item.get("ferramentas", [])
    skills = item.get("skills", [])

    with st.expander(
        "🔎 Ferramentas e skills desta resposta"
    ):

        # ----------------------------------------------------
        # FERRAMENTAS ACIONADAS
        # ----------------------------------------------------

        st.markdown("### Ferramentas chamadas")

        if chamadas:

            for indice, chamada in enumerate(
                chamadas,
                start=1,
            ):

                nome = chamada.get(
                    "nome",
                    "Ferramenta não identificada",
                )

                st.markdown(
                    f"**{indice}. `{nome}`**"
                )

                # O executor registra os argumentos
                # utilizando a chave "argumentos".
                argumentos = chamada.get(
                    "argumentos",
                    chamada.get("args", {}),
                )

                if argumentos:

                    st.caption("Argumentos enviados:")

                    # Os argumentos ficam visíveis
                    # diretamente, sem outro expansor.
                    st.json(argumentos)

                else:

                    st.caption(
                        "Esta ferramenta não recebeu argumentos."
                    )

                if indice < len(chamadas):
                    st.divider()

        else:

            st.info(
                "Nenhuma ferramenta foi acionada nesta resposta."
            )

        st.divider()

        # ----------------------------------------------------
        # SKILLS CARREGADAS
        # ----------------------------------------------------

        st.markdown("### Skills carregadas")

        if skills:

            for skill in skills:
                st.markdown(f"- `{skill}`")

        else:

            st.caption(
                "Nenhuma skill foi carregada."
            )


# ============================================================
# 6. EXECUÇÃO DO AGENTE
# ============================================================

def consultar_agente(
    pergunta: str,
    thread_id: str,
) -> dict:
    """
    Executa o agente de forma assíncrona.

    O thread_id mantém a continuidade da conversa
    utilizando o checkpointer SQLite.
    """

    return asyncio.run(
        executar_consulta(
            pergunta=pergunta,
            thread_id=thread_id,
        )
    )


# ============================================================
# 7. CABEÇALHO
# ============================================================

st.title("🚌 Assistente de Transporte")

st.caption(
    "Assistente inteligente para consultas sobre "
    "transporte público de Natal e Parnamirim."
)

st.markdown(
    "Consulte linhas, horários programados, "
    "itinerários e paradas utilizando linguagem natural."
)


# ============================================================
# 8. BARRA LATERAL
# ============================================================

with st.sidebar:

    st.subheader("💬 Conversa")

    if st.button(
        "＋ Nova conversa",
        use_container_width=True,
    ):

        iniciar_conversa()
        st.rerun()

    st.divider()

    st.subheader("📚 Fontes disponíveis")

    st.markdown(
        """
        - **STTU / OSO:** linhas, horários e itinerários.
        - **BUS2 + GeoNatal:** dados geográficos de paradas.
        - **RAG:** documentos originais das OSOs.
        - **MCP comunitário:** consulta de horário local.
        """
    )

    st.divider()

    st.subheader("ℹ️ Sobre o assistente")

    st.caption(
        "O agente utiliza LangGraph, RAG, MCP, "
        "skills, memória e guardrails."
    )

    st.warning(
        "Os horários apresentados são partidas "
        "programadas. Não representam localização "
        "de veículos ou previsões de chegada em tempo real."
    )


# ============================================================
# 9. MENSAGEM INICIAL
# ============================================================

if not st.session_state.historico:

    with st.chat_message("assistant"):

        st.markdown(
            """
            Olá! 👋

            Sou seu assistente de transporte público.

            Posso ajudar a consultar:

            - Linhas e empresas operadoras.
            - Horários programados.
            - Itinerários de ida e volta.
            - Paradas próximas de uma localização.
            - Informações presentes nas OSOs.

            **O que você gostaria de consultar?**
            """
        )


# ============================================================
# 10. RECUPERAÇÃO DO HISTÓRICO VISUAL
# ============================================================

for item in st.session_state.historico:

    with st.chat_message(item["role"]):

        if item["role"] == "user":

            st.markdown(item["content"])

        else:

            if item.get("erro"):

                st.error(item["content"])

            elif item.get("bloqueada"):

                st.warning(item["content"])

            else:

                st.markdown(item["content"])

            exibir_detalhes(item)


# ============================================================
# 11. ENTRADA DO USUÁRIO
# ============================================================

pergunta = st.chat_input(
    "Pergunte sobre uma linha, horário, itinerário ou parada..."
)


# ============================================================
# 12. PROCESSAMENTO DA PERGUNTA
# ============================================================

if pergunta:

    # --------------------------------------------------------
    # 12.1. REGISTRAR PERGUNTA
    # --------------------------------------------------------

    st.session_state.historico.append({
        "role": "user",
        "content": pergunta,
    })

    with st.chat_message("user"):
        st.markdown(pergunta)

    # --------------------------------------------------------
    # 12.2. EXECUTAR AGENTE
    # --------------------------------------------------------

    with st.chat_message("assistant"):

        with st.spinner(
            "Consultando as fontes disponíveis..."
        ):

            try:

                resultado = consultar_agente(
                    pergunta=pergunta,
                    thread_id=st.session_state.thread_id,
                )

                # --------------------------------------------
                # EXTRAIR RESULTADOS
                # --------------------------------------------

                resposta = resultado.get(
                    "resposta",
                    "Não foi possível gerar uma resposta.",
                )

                chamadas = resultado.get(
                    "ferramentas",
                    [],
                )

                skills = resultado.get(
                    "skills",
                    [],
                )

                bloqueada = resultado.get(
                    "bloqueada",
                    False,
                )

                # --------------------------------------------
                # MONTAR REGISTRO
                # --------------------------------------------

                item = {
                    "role": "assistant",
                    "content": resposta,
                    "ferramentas": chamadas,
                    "skills": skills,
                    "bloqueada": bloqueada,
                }

                # --------------------------------------------
                # EXIBIR RESPOSTA
                # --------------------------------------------

                if bloqueada:
                    st.warning(resposta)

                else:
                    st.markdown(resposta)

                # --------------------------------------------
                # EXIBIR DETALHES
                # --------------------------------------------

                exibir_detalhes(item)

                # --------------------------------------------
                # SALVAR HISTÓRICO
                # --------------------------------------------

                st.session_state.historico.append(item)

            except Exception as erro:

                traceback.print_exc()

                mensagem_erro = str(erro).lower()

                if (
                    "429" in mensagem_erro
                    or "resource_exhausted" in mensagem_erro
                    or "quota" in mensagem_erro
                ):

                    mensagem = (
                        "O Gemini atingiu o limite de "
                        "requisições da API. Aguarde a "
                        "liberação da cota e tente novamente."
                    )

                else:

                    mensagem = (
                        "Não consegui concluir a consulta. "
                        "Verifique a configuração da API, "
                        "o índice RAG e as conexões MCP."
                    )

                st.error(mensagem)

                st.caption(
                    f"Erro técnico: {type(erro).__name__}"
                )

                st.session_state.historico.append({
                    "role": "assistant",
                    "content": mensagem,
                    "ferramentas": [],
                    "skills": [],
                    "erro": True,
                })
