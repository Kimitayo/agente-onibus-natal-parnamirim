
"""
TESTE DE INTEGRAÇÃO DO RAG COM O AGENTE.

Verifica:
1. Se o agente utiliza a consulta conferida.
2. Se a consulta combina dados estruturados e RAG.
3. Se a resposta apresenta a justificativa documental.
4. Se identifica a OSO, o arquivo e a página.

A ferramenta consultar_linha_conferida já executa
internamente a recuperação semântica no Chroma.
Por isso, não exigimos uma segunda chamada documental.
"""

import asyncio
import uuid
import unicodedata

from agente.executor import executar_consulta


def normalizar(texto: str) -> str:
    """
    Remove acentos e padroniza o texto para comparação.
    """

    texto = unicodedata.normalize("NFKD", texto)

    return "".join(
        caractere
        for caractere in texto
        if not unicodedata.combining(caractere)
    ).casefold()


async def main():

    pergunta = (
        "Sobre a linha 309, explique por que a operação "
        "ocorre em rodízio aos domingos. "
        "Confirme a identificação da linha utilizando "
        "os dados estruturados e procure a justificativa "
        "no documento original da OSO. Informe o arquivo "
        "e a página."
    )

    resultado = await executar_consulta(
        pergunta,
        thread_id=f"teste-rag-{uuid.uuid4()}",
    )

    resposta = resultado["resposta"]

    resposta_normalizada = normalizar(resposta)

    ferramentas = [
        chamada["nome"]
        for chamada in resultado["ferramentas"]
    ]

    # ========================================================
    # 1. FERRAMENTA DE CONSULTA CONFERIDA
    # ========================================================

    utilizou_consulta_conferida = any(
        nome.endswith("consultar_linha_conferida")
        for nome in ferramentas
    )

    # ========================================================
    # 2. EVIDÊNCIAS DA RESPOSTA
    # ========================================================

    verificacoes = {
        "Consulta estruturada + RAG": (
            utilizou_consulta_conferida
        ),

        "Justificativa do rodízio": (
            "rodizio" in resposta_normalizada
        ),

        "Gratuidade aos domingos": (
            "gratuidade" in resposta_normalizada
        ),

        "Número da OSO": (
            "0002/2026" in resposta_normalizada
        ),

        "Arquivo de origem": (
            "309-opcional-vigencia-26-04-2026"
            in resposta_normalizada
        ),

        "Página do documento": (
            "pagina 1" in resposta_normalizada
        ),
    }

    # ========================================================
    # 3. RESULTADOS
    # ========================================================

    print("\nPERGUNTA:")
    print(pergunta)

    print("\nFERRAMENTAS ACIONADAS:")
    print("=" * 60)

    for nome in ferramentas:
        print("-", nome)

    print("\nVALIDAÇÃO DAS EVIDÊNCIAS:")
    print("=" * 60)

    for verificacao, aprovada in verificacoes.items():

        status = "APROVADO" if aprovada else "FALHOU"

        print(f"{status}: {verificacao}")

    print("\nRESPOSTA FINAL:")
    print("=" * 60)

    print(resposta)

    # ========================================================
    # 4. RESULTADO FINAL
    # ========================================================

    falhas = [
        nome
        for nome, aprovada in verificacoes.items()
        if not aprovada
    ]

    if falhas:

        raise AssertionError(
            "Falhas nas verificações: "
            + ", ".join(falhas)
        )

    print("\nTESTE DE INTEGRAÇÃO RAG + AGENTE: APROVADO")


if __name__ == "__main__":
    asyncio.run(main())
