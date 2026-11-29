
"""
Servidor MCP próprio do assistente de transporte.

Disponibiliza sete ferramentas, dois recursos e um prompt
reutilizável.

As ferramentas utilizam as funções implementadas em tools/.

PARADAS:
- Busca por proximidade.
- Busca por nome.
- Busca por identificador BUS2 ou GeoNatal.

LINHAS:
- Consulta de linhas.
- Consulta de horários.
- Consulta de itinerários.
- Consulta conferida entre dados estruturados e RAG.

O servidor utiliza stdio para comunicação com o agente.
"""

import json

from fastmcp import FastMCP

from tools.paradas import (
    buscar_paradas_proximas,
    buscar_paradas_por_nome as consultar_paradas_por_nome,
    buscar_parada_por_id as consultar_parada_por_id,
)

from tools.linhas import consultar_linhas
from tools.horarios import consultar_horarios
from tools.itinerarios import consultar_itinerarios
from tools.consulta_conferida import consultar_conferido


# ============================================================
# INICIALIZAÇÃO DO SERVIDOR
# ============================================================

mcp = FastMCP("transporte-natal-parnamirim")


# ============================================================
# FERRAMENTAS DE PARADAS
# ============================================================

@mcp.tool()
def buscar_paradas(
    latitude: float,
    longitude: float,
    limite: int = 5
) -> list[dict]:
    """
    Busca as paradas de ônibus mais próximas de uma localização.

    Utiliza a base consolidada BUS2 + GeoNatal.

    Retorna identificadores, nomes, coordenadas, fontes
    e distâncias geográficas em metros.

    A distância é calculada em linha reta.
    """

    return buscar_paradas_proximas(
        latitude=latitude,
        longitude=longitude,
        limite=limite,
    )


@mcp.tool()
def buscar_paradas_por_nome(
    termo: str,
    limite: int = 10
) -> list[dict]:
    """
    Busca paradas pelo nome ou parte do nome.

    Pesquisa nos nomes originais do BUS2 e do GeoNatal.
    """

    return consultar_paradas_por_nome(
        termo=termo,
        limite=limite,
    )


@mcp.tool()
def buscar_parada_por_id(
    identificador: str
) -> dict | None:
    """
    Busca uma parada pelo identificador.

    Aceita ID consolidado, BUS2 ou GeoNatal.
    """

    return consultar_parada_por_id(
        identificador=identificador,
    )


# ============================================================
# FERRAMENTAS DE LINHAS
# ============================================================

@mcp.tool()
def buscar_linhas(codigo: str) -> list[dict]:
    """
    Consulta identificação, empresa, período, vigência
    e origem das OSOs de uma linha.
    """

    return consultar_linhas(codigo)


@mcp.tool()
def buscar_horarios(codigo: str) -> dict:
    """
    Consulta partidas programadas de uma linha nas OSOs.

    Não são previsões em tempo real.
    """

    return consultar_horarios(codigo)


@mcp.tool()
def buscar_itinerarios(
    codigo: str,
    sentido: str | None = None
) -> dict:
    """
    Consulta logradouros do itinerário de uma linha.

    Aceita IDA, VOLTA ou ambos.
    """

    return consultar_itinerarios(
        codigo=codigo,
        sentido=sentido,
    )


# ============================================================
# NOVA FERRAMENTA: CONSULTA CONFERIDA
# ============================================================

@mcp.tool()
def consultar_linha_conferida(
    codigo: str,
    tipo: str = "completa",
    sentido: str | None = None,
    k: int = 8,
    pergunta: str | None = None,
) -> dict:
    """
    Consulta dados estruturados das OSOs e confere com o RAG.

    Tipos disponíveis:
    - completa
    - identificacao
    - horarios
    - itinerarios

    A conferência utiliza chunks da mesma OSO,
    evitando misturar documentos diferentes.

    Retorna os dados estruturados, os resultados da
    conferência e os trechos semanticamente relevantes.

    Os CSVs históricos não são utilizados.
    """

    return consultar_conferido(
        codigo=codigo,
        tipo=tipo,
        sentido=sentido,
        k=k,
        pergunta=pergunta,
    )


# ============================================================
# RECURSOS MCP
# ============================================================

@mcp.resource("transporte://catalogo/linhas")
def recurso_catalogo_linhas() -> str:
    """
    Lista registros de linhas e OSOs disponíveis na base local.
    """

    registros = consultar_linhas()

    return json.dumps(
        {
            "fonte": "STTU - OSO",
            "total_registros": len(registros),
            "registros": registros,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.resource("transporte://linha/{codigo}")
def recurso_ficha_linha(codigo: str) -> str:
    """
    Reúne metadados, horários e itinerários de uma linha.
    """

    resultado = {
        "linha": consultar_linhas(codigo),
        "horarios": consultar_horarios(codigo),
        "itinerarios": consultar_itinerarios(codigo),
        "observacao": (
            "Horários são partidas programadas das OSOs. "
            "Itinerários são logradouros; não comprovam quais "
            "paradas são atendidas nem operação em tempo real."
        ),
    }

    return json.dumps(
        resultado,
        ensure_ascii=False,
        indent=2,
    )


# ============================================================
# PROMPT REUTILIZÁVEL
# ============================================================

@mcp.prompt()
def orientar_consulta_linha(
    codigo: str,
    necessidade: str = "completa"
) -> str:
    """
    Monta instruções reutilizáveis para consultar uma linha.
    """

    return (
        f"Consulte a linha {codigo} para a necessidade: {necessidade}. "

        "Para consultas completas, utilize preferencialmente "
        "consultar_linha_conferida, que combina os dados "
        "estruturados das OSOs com os documentos indexados no RAG. "

        "Utilize as ferramentas específicas de horários e "
        "itinerários quando necessário. "

        "Quando precisar identificar paradas, utilize as "
        "ferramentas de busca por proximidade, nome ou identificador. "

        "Separe registros de OSOs diferentes e informe a fonte "
        "e a vigência dos dados. "

        "Não trate horários programados como previsões em tempo real. "

        "Não deduza quais paradas são atendidas apenas com base "
        "nos logradouros. "

        "Um resultado PARCIAL ou NAO_CONFIRMADO na conferência "
        "não significa automaticamente que exista erro na OSO."
    )


# ============================================================
# EXECUÇÃO DO SERVIDOR
# ============================================================

if __name__ == "__main__":

    # O servidor utiliza stdio.
    # Não adicionar banners ou mensagens extras ao protocolo.

    mcp.run(show_banner=False)
