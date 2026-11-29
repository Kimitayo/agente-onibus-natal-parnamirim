
"""
CONSULTA CONFERIDA DAS OSOs

Combina os CSVs estruturados derivados das OSOs com os chunks
dos mesmos documentos armazenados no Chroma.

Os CSVs históricos não são consultados.

A conferência verifica se os valores estruturados aparecem
no texto da mesma OSO.

A ausência de um valor no texto recuperado não prova, sozinha,
que exista divergência; por isso o resultado pode ser parcial.
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from tools.linhas import consultar_linhas
from tools.horarios import consultar_horarios
from tools.itinerarios import consultar_itinerarios

from rag.indice import (
    PASTA_BANCO,
    NOME_COLECAO,
    criar_embeddings,
    criar_vector_store,
)


TIPOS_VALIDOS = {
    "completa",
    "identificacao",
    "horarios",
    "itinerarios",
}

K_PADRAO = 8


# ============================================================
# 1. NORMALIZAÇÃO DOS TEXTOS
# ============================================================

def normalizar_texto(valor: Any) -> str:
    """
    Remove acentos, espaços e pontuação para comparar valores.

    Exemplos:
        05:30 -> 0530
        RUA JOSÉ -> RUAJOSE
    """

    texto = unicodedata.normalize(
        "NFKD",
        str(valor or "")
    )

    texto = "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )

    return re.sub(
        r"[^A-Z0-9]",
        "",
        texto.upper(),
    )


def chave_oso(
    registro: Dict[str, Any]
) -> Tuple[str, str, str]:
    """
    Identifica uma OSO por número, vigência e arquivo.
    """

    return tuple(
        str(registro.get(campo) or "").strip().casefold()
        for campo in (
            "numero_oso",
            "vigencia",
            "arquivo_origem",
        )
    )


# ============================================================
# 2. ABERTURA DO CHROMA
# ============================================================

def abrir_banco_rag():
    """
    Abre a coleção Chroma já indexada.

    Não reindexa os documentos.
    """

    embeddings = criar_embeddings()

    vector_store = criar_vector_store(
        embeddings
    )

    amostra = vector_store.get(
        limit=1,
        include=["metadatas"],
    )

    if not amostra.get("ids"):

        raise RuntimeError(
            "A coleção Chroma está vazia. Execute "
            "'python -m rag.indexar_osos' antes desta consulta."
        )

    return vector_store


# ============================================================
# 3. FILTRO DE UMA OSO NO CHROMA
# ============================================================

def criar_filtro_oso(
    registro: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Filtra os chunks para não misturar OSOs diferentes
    de uma mesma linha.
    """

    condicoes = [
        {
            "linha": {
                "$eq": str(
                    registro.get("linha") or ""
                ).strip()
            }
        },
        {
            "numero_oso": {
                "$eq": str(
                    registro.get("numero_oso") or ""
                ).strip()
            }
        },
    ]

    arquivo = str(
        registro.get("arquivo_origem") or ""
    ).strip()

    if arquivo:

        condicoes.append({
            "arquivo_origem": {
                "$eq": arquivo
            }
        })

    return {
        "$and": condicoes
    }


# ============================================================
# 4. RECUPERAÇÃO DOS CHUNKS DA OSO
# ============================================================

def recuperar_chunks_da_oso(
    vector_store,
    registro,
) -> List[Dict[str, Any]]:
    """
    Recupera todos os chunks da OSO pelo filtro de metadados.

    Isso permite conferir o texto completo do documento,
    não apenas os primeiros resultados da busca semântica.
    """

    dados = vector_store.get(
        where=criar_filtro_oso(registro),
        include=[
            "documents",
            "metadatas",
        ],
    )

    documentos = dados.get("documents") or []
    metadados = dados.get("metadatas") or []

    return [
        {
            "conteudo": texto or "",
            "metadados": (
                metadados[i]
                if i < len(metadados)
                else {}
            ),
        }
        for i, texto in enumerate(documentos)
    ]


# ============================================================
# 5. BUSCA SEMÂNTICA NO RAG
# ============================================================

def buscar_semanticamente(
    vector_store,
    registro: Dict[str, Any],
    tipo: str,
    k: int,
    pergunta: Optional[str],
) -> Dict[str, Any]:
    """
    Busca os trechos mais relevantes dentro da OSO identificada.
    """

    assuntos = {
        "identificacao": (
            "identificação, empresa, vigência e "
            "características operacionais"
        ),
        "horarios": (
            "quadro de horários, partidas e saídas do terminal"
        ),
        "itinerarios": (
            "itinerário, ruas, avenidas e sentidos de ida e volta"
        ),
        "completa": (
            "identificação, características operacionais, "
            "horários e itinerários"
        ),
    }

    consulta = pergunta or (
        f"OSO {registro.get('numero_oso')}, "
        f"linha {registro.get('linha')}: "
        f"{assuntos[tipo]}."
    )

    try:

        encontrados = vector_store.similarity_search_with_score(
            query=consulta,
            k=k,
            filter=criar_filtro_oso(registro),
        )

        return {
            "status": "OK",
            "consulta": consulta,
            "resultados": [
                {
                    "distancia": float(distancia),
                    "pagina": documento.metadata.get("page"),
                    "trecho": documento.page_content[:900],
                }
                for documento, distancia in encontrados
            ],
        }

    except Exception as erro:

        # A comparação textual ainda funciona sem a busca semântica.
        return {
            "status": "ERRO_NA_BUSCA_SEMANTICA",
            "consulta": consulta,
            "resultados": [],
            "erro": f"{type(erro).__name__}: {erro}",
        }


# ============================================================
# 6. COMPARAÇÃO DOS VALORES
# ============================================================

def comparar_valores(
    valores: List[Any],
    texto_rag: str,
) -> Dict[str, Any]:
    """
    Confere se os valores estruturados aparecem
    no texto da mesma OSO.

    CONFERE:
        Todos os valores aparecem.

    PARCIAL:
        Apenas parte dos valores aparece.

    NAO_CONFIRMADO:
        Nenhum valor aparece.

    SEM_EVIDENCIA_RAG:
        Não há texto para comparar.
    """

    unicos = []
    vistos = set()

    for valor in valores:

        original = str(valor or "").strip()

        normalizado = normalizar_texto(original)

        if normalizado and normalizado not in vistos:

            vistos.add(normalizado)
            unicos.append(original)

    if not unicos:

        status = "SEM_DADOS_ESTRUTURADOS"

        encontrados = []
        ausentes = []

    elif not texto_rag.strip():

        status = "SEM_EVIDENCIA_RAG"

        encontrados = []
        ausentes = unicos

    else:

        texto = normalizar_texto(texto_rag)

        encontrados = [
            valor
            for valor in unicos
            if normalizar_texto(valor) in texto
        ]

        ausentes = [
            valor
            for valor in unicos
            if normalizar_texto(valor) not in texto
        ]

        if not ausentes:
            status = "CONFERE"

        elif encontrados:
            status = "PARCIAL"

        else:
            status = "NAO_CONFIRMADO"

    return {
        "status": status,
        "total_valores": len(unicos),
        "total_encontrados": len(encontrados),
        "valores_encontrados": encontrados,
        "valores_nao_confirmados": ausentes,
    }


# ============================================================
# 7. CONFERÊNCIA DE UMA OSO
# ============================================================

def conferir_oso(
    registro,
    grupo_horarios,
    grupo_itinerarios,
    chunks,
    tipo,
):
    """
    Compara identificação, horários e itinerários
    com os chunks da OSO original.
    """

    texto = "\n\n".join(
        chunk["conteudo"]
        for chunk in chunks
    )

    # --------------------------------------------------------
    # 7.1. IDENTIFICAÇÃO
    # --------------------------------------------------------

    campos = (
        "numero_oso",
        "linha",
        "nome_linha",
        "empresa",
        "periodo_operacao",
        "vigencia",
    )

    identificacao = [
        registro.get(campo)
        for campo in campos
        if registro.get(campo)
    ]

    verificacoes = {
        "identificacao": comparar_valores(
            identificacao,
            texto,
        )
    }

    # --------------------------------------------------------
    # 7.2. HORÁRIOS
    # --------------------------------------------------------

    if tipo in {"completa", "horarios"}:

        horarios = (
            grupo_horarios or {}
        ).get("horarios", [])

        saidas = [
            item.get("saida_terminal")
            for item in horarios
            if item.get("saida_terminal")
        ]

        verificacoes["horarios"] = comparar_valores(
            saidas,
            texto,
        )

        verificacoes["horarios"][
            "total_partidas_estruturadas"
        ] = (
            (grupo_horarios or {}).get(
                "total_partidas",
                len(horarios),
            )
        )

        verificacoes["horarios"][
            "registros_com_status_diferente_de_ok"
        ] = sum(
            1
            for item in horarios
            if str(
                item.get("status_registro", "")
            ).upper() != "OK"
        )

    # --------------------------------------------------------
    # 7.3. ITINERÁRIOS
    # --------------------------------------------------------

    if tipo in {"completa", "itinerarios"}:

        sentidos = (
            grupo_itinerarios or {}
        ).get("sentidos", [])

        ruas = [
            trecho.get("logradouro")
            for sentido in sentidos
            for trecho in sentido.get("logradouros", [])
            if trecho.get("logradouro")
        ]

        verificacoes["itinerarios"] = comparar_valores(
            ruas,
            texto,
        )

        verificacoes["itinerarios"][
            "quantidade_por_sentido"
        ] = {
            item.get("sentido"): item.get(
                "total_registros",
                0,
            )
            for item in sentidos
        }

    # --------------------------------------------------------
    # 7.4. RESULTADO GERAL
    # --------------------------------------------------------

    if not chunks:

        status = "SEM_EVIDENCIA_RAG"

    elif all(
        item["status"] == "CONFERE"
        for item in verificacoes.values()
    ):

        status = "CONFERIDO"

    else:

        status = "CONFERENCIA_INCOMPLETA"

    paginas = sorted({
        str(chunk["metadados"].get("page"))
        for chunk in chunks
        if chunk["metadados"].get("page") is not None
    })

    return {
        "status_geral": status,
        "verificacoes": verificacoes,
        "total_chunks_da_oso": len(chunks),
        "paginas_encontradas_no_rag": paginas,
    }


# ============================================================
# 8. CONSULTA CONFERIDA
# ============================================================

def consultar_conferido(
    codigo: str,
    tipo: str = "completa",
    sentido: Optional[str] = None,
    k: int = K_PADRAO,
    pergunta: Optional[str] = None,
    vector_store=None,
) -> Dict[str, Any]:
    """
    Consulta os dados estruturados e confere os valores com o RAG.

    Tipos:
        completa
        identificacao
        horarios
        itinerarios

    Os CSVs históricos não são utilizados.
    """

    if not codigo or not codigo.strip():

        raise ValueError(
            "Informe o código da linha."
        )

    tipo = tipo.strip().lower()

    if tipo not in TIPOS_VALIDOS:

        raise ValueError(
            f"Tipo inválido. Opções: {sorted(TIPOS_VALIDOS)}"
        )

    if not 1 <= k <= 20:

        raise ValueError(
            "k deve estar entre 1 e 20."
        )

    if sentido is not None:

        sentido = sentido.strip().upper()

        if sentido not in {"IDA", "VOLTA"}:

            raise ValueError(
                "O sentido deve ser IDA ou VOLTA."
            )

    # --------------------------------------------------------
    # 8.1. DADOS ESTRUTURADOS DAS OSOs
    # --------------------------------------------------------

    registros_linha = consultar_linhas(codigo)

    if not registros_linha:

        return {
            "status_geral": "LINHA_NAO_ENCONTRADA_NAS_OSOS",
            "linha_consultada": codigo,
            "resultados": [],
            "observacao": (
                "Linha não encontrada nas OSOs estruturadas. "
                "Os CSVs históricos não são usados como substitutos."
            ),
        }

    dados_horarios = (
        consultar_horarios(codigo)
        if tipo in {"completa", "horarios"}
        else None
    )

    dados_itinerarios = (
        consultar_itinerarios(codigo, sentido)
        if tipo in {"completa", "itinerarios"}
        else None
    )

    # Organiza os resultados pela identificação da OSO.
    horarios_por_oso = {
        chave_oso(item): item
        for item in (dados_horarios or {}).get("osos", [])
    }

    itinerarios_por_oso = {
        chave_oso(item): item
        for item in (dados_itinerarios or {}).get("osos", [])
    }

    # --------------------------------------------------------
    # 8.2. ABRE O CHROMA
    # --------------------------------------------------------

    if vector_store is None:

        vector_store = abrir_banco_rag()

    resultados = []

    # --------------------------------------------------------
    # 8.3. PROCESSA CADA OSO SEPARADAMENTE
    # --------------------------------------------------------

    for registro in registros_linha:

        chave = chave_oso(registro)

        grupo_horarios = horarios_por_oso.get(chave)

        grupo_itinerarios = itinerarios_por_oso.get(chave)

        # Recupera todos os chunks da mesma OSO.
        chunks = recuperar_chunks_da_oso(
            vector_store,
            registro,
        )

        # Confere os valores estruturados com o texto.
        conferencia = conferir_oso(
            registro,
            grupo_horarios,
            grupo_itinerarios,
            chunks,
            tipo,
        )

        # Recupera os trechos semanticamente relevantes.
        busca_rag = buscar_semanticamente(
            vector_store,
            registro,
            tipo,
            k,
            pergunta,
        )

        resultados.append({

            "identificacao": registro,

            "dados_estruturados": {
                "horarios": grupo_horarios,
                "itinerarios": grupo_itinerarios,
            },

            "conferencia": conferencia,

            "busca_semantica_rag": busca_rag,

            "fonte_oficial": {
                "nome": "STTU - OSO",
                "numero_oso": registro.get("numero_oso"),
                "vigencia": registro.get("vigencia"),
                "arquivo_origem": registro.get("arquivo_origem"),
            },
        })

    # --------------------------------------------------------
    # 8.4. STATUS GERAL DA CONSULTA
    # --------------------------------------------------------

    status_os = [
        item["conferencia"]["status_geral"]
        for item in resultados
    ]

    if all(status == "CONFERIDO" for status in status_os):

        status_geral = "TODAS_AS_OSOS_CONFERIDAS"

    elif all(
        status == "SEM_EVIDENCIA_RAG"
        for status in status_os
    ):

        status_geral = "SEM_EVIDENCIA_RAG"

    else:

        status_geral = "CONFERENCIA_INCOMPLETA"

    return {

        "status_geral": status_geral,

        "consulta": {
            "linha": codigo,
            "tipo": tipo,
            "sentido": sentido,
            "pergunta": pergunta,
            "k": k,
        },

        "politica_fontes": {
            "fonte_principal": "STTU - OSO",
            "dados_estruturados": (
                "CSVs derivados das OSOs oficiais."
            ),
            "rag": (
                "Chunks dos textos das mesmas OSOs."
            ),
            "csv_historicos": (
                "Não consultados; apenas base histórica auxiliar."
            ),
        },

        "colecao_chroma": NOME_COLECAO,

        "banco_chroma": str(PASTA_BANCO),

        "total_osos_encontradas": len(resultados),

        "resultados": resultados,

        "observacao": (
            "CONFERE significa que os valores estruturados aparecem "
            "no texto da mesma OSO. PARCIAL ou NAO_CONFIRMADO não "
            "comprovam divergência; indicam que nem todos os valores "
            "foram localizados no texto."
        ),
    }


# ============================================================
# 9. EXECUÇÃO PELO TERMINAL
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Conferir dados estruturados das OSOs com o RAG."
        )
    )

    parser.add_argument(
        "--linha",
        required=True,
        help="Ex.: 309 ou L-54",
    )

    parser.add_argument(
        "--tipo",
        choices=sorted(TIPOS_VALIDOS),
        default="completa",
    )

    parser.add_argument(
        "--sentido",
        type=str.upper,
        choices=["IDA", "VOLTA"],
        default=None,
    )

    parser.add_argument(
        "--k",
        type=int,
        default=K_PADRAO,
    )

    parser.add_argument(
        "--pergunta",
        default=None,
    )

    args = parser.parse_args()

    resultado = consultar_conferido(
        codigo=args.linha,
        tipo=args.tipo,
        sentido=args.sentido,
        k=args.k,
        pergunta=args.pergunta,
    )

    print(
        json.dumps(
            resultado,
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
