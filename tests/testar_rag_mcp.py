
import asyncio
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


RAIZ_PROJETO = Path(__file__).resolve().parents[1]


async def main():

    transporte = StdioTransport(
        command=sys.executable,
        args=["-m", "server_mcp.servidor"],
        cwd=str(RAIZ_PROJETO),
    )

    async with Client(transporte) as cliente:

        # Verifica se a ferramenta está disponível.
        ferramentas = await cliente.list_tools()

        nomes = {
            ferramenta.name
            for ferramenta in ferramentas
        }

        assert "consultar_documentos_oso" in nomes

        print("FERRAMENTA RAG: ENCONTRADA")

        # Realiza uma busca documental.
        resultado = await cliente.call_tool(
            "consultar_documentos_oso",
            {
                "pergunta": (
                    "Rodízio dos permissionários "
                    "e gratuidade aos domingos"
                ),
                "k": 5,
                "linha": "309",
            },
        )

        if resultado.is_error:
            raise RuntimeError(
                f"Erro na consulta: {resultado}"
            )

        dados = resultado.data

        print("\nRESULTADO DA BUSCA")
        print("=" * 60)

        print("Status:", dados["status"])
        print("Total:", dados["total_resultados"])

        if dados["total_resultados"] == 0:
            raise RuntimeError(
                "Nenhum trecho foi recuperado."
            )

        for item in dados["resultados"]:

            print("\nArquivo:", item["arquivo_origem"])
            print("Página:", item["pagina"])
            print("OSO:", item["numero_oso"])
            print("Distância:", item["distancia"])

            print("\nTrecho:")
            print(item["trecho"][:400])

        print("\nTESTE RAG MCP: APROVADO")


if __name__ == "__main__":
    asyncio.run(main())
