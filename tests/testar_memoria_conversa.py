
"""
TESTE DE MEMÓRIA CONVERSACIONAL DO AGENTE.

Objetivos:
1. Manter a mesma identificação de conversa.
2. Testar continuidade entre mensagens.
3. Testar persistência após encerrar o programa.
4. Verificar se o agente recupera informações anteriores.
"""

import asyncio

from agente.executor import executar_consulta


# Identificador fixo para preservar a conversa entre execuções.
THREAD_ID = "teste-memoria-transporte-309"


async def main():

    print("=" * 60)
    print("TESTE DE MEMÓRIA CONVERSACIONAL")
    print("=" * 60)

    print(f"Thread ID: {THREAD_ID}")

    print("\nDigite 'sair' para encerrar.")
    print("A conversa será mantida no SQLite.")

    while True:

        pergunta = input("\nVocê: ").strip()

        if pergunta.lower() in ["sair", "exit", "quit"]:

            print("\nEncerrando conversa.")
            break

        if not pergunta:
            continue

        try:

            resultado = await executar_consulta(
                pergunta=pergunta,
                thread_id=THREAD_ID,
            )

            print("\nAGENTE:")
            print(resultado["resposta"])

            print("\nFerramentas utilizadas:")

            for ferramenta in resultado["ferramentas"]:
                print(f"- {ferramenta['nome']}")

            print("\nThread ID:", resultado["thread_id"])

        except Exception as erro:

            print("\nERRO NA EXECUÇÃO:")
            print(erro)


if __name__ == "__main__":
    asyncio.run(main())
