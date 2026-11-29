
"""
Teste de integração do servidor MCP próprio.

Verifica:
- Disponibilidade das sete ferramentas.
- Execução das consultas principais.
- Execução da nova consulta conferida com RAG.
- Disponibilidade dos recursos.
- Disponibilidade do prompt reutilizável.
"""

import asyncio
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


RAIZ_PROJETO = Path(__file__).resolve().parents[1]


FERRAMENTAS_ESPERADAS = {
    "buscar_paradas",
    "buscar_paradas_por_nome",
    "buscar_parada_por_id",
    "buscar_linhas",
    "buscar_horarios",
    "buscar_itinerarios",
    "consultar_linha_conferida",
}


async def main():

    transporte = StdioTransport(
        command=sys.executable,
        args=["-m", "server_mcp.servidor"],
        cwd=str(RAIZ_PROJETO),
    )

    async with Client(transporte) as cliente:

        # ============================================
        # 1. LISTAGEM DAS FERRAMENTAS
        # ============================================

        ferramentas = await cliente.list_tools()

        nomes = {
            item.name
            for item in ferramentas
        }

        print("\nFERRAMENTAS ENCONTRADAS")
        print("=" * 50)

        for nome in sorted(nomes):
            print("-", nome)

        faltantes = FERRAMENTAS_ESPERADAS - nomes

        if faltantes:
            raise RuntimeError(
                f"Ferramentas não encontradas: {faltantes}"
            )

        print("\nTOTAL:", len(nomes))
        print("LISTAGEM: APROVADA")

        # ============================================
        # 2. TESTES DAS FERRAMENTAS
        # ============================================

        testes = [
            (
                "buscar_paradas",
                {
                    "latitude": -5.7999937,
                    "longitude": -35.1825303,
                    "limite": 3,
                },
            ),
            (
                "buscar_linhas",
                {"codigo": "309"},
            ),
            (
                "buscar_horarios",
                {"codigo": "309"},
            ),
            (
                "buscar_itinerarios",
                {
                    "codigo": "309",
                    "sentido": "IDA",
                },
            ),
            (
                "consultar_linha_conferida",
                {
                    "codigo": "309",
                    "tipo": "completa",
                    "k": 8,
                },
            ),
        ]

        aprovados = 0

        print("\nEXECUÇÃO DAS FERRAMENTAS")
        print("=" * 50)

        for nome, argumentos in testes:

            resultado = await cliente.call_tool(
                nome,
                argumentos,
            )

            if resultado.is_error or resultado.data is None:

                print(f"FALHOU: {nome}")
                print(resultado)

                continue

            if nome == "consultar_linha_conferida":

                status = resultado.data.get(
                    "status_geral"
                )

                if status != "TODAS_AS_OSOS_CONFERIDAS":

                    print(
                        "FALHOU: conferência retornou",
                        status,
                    )

                    continue

                print(
                    "CONFERÊNCIA RAG + OSO:",
                    status,
                )

            aprovados += 1

            print(f"APROVADO: {nome}")

        # ============================================
        # 3. TESTES DOS RECURSOS
        # ============================================

        recursos = await cliente.list_resources()

        modelos = await cliente.list_resource_templates()

        catalogo = await cliente.read_resource(
            "transporte://catalogo/linhas"
        )

        ficha = await cliente.read_resource(
            "transporte://linha/309"
        )

        assert catalogo
        assert ficha

        assert any(
            str(item.uri) == "transporte://catalogo/linhas"
            for item in recursos
        )

        assert any(
            "transporte://linha/{codigo}" in item.uri_template
            for item in modelos
        )

        print("\nRECURSOS: APROVADOS")

        # ============================================
        # 4. TESTE DO PROMPT
        # ============================================

        prompts = await cliente.list_prompts()

        assert any(
            item.name == "orientar_consulta_linha"
            for item in prompts
        )

        prompt = await cliente.get_prompt(
            "orientar_consulta_linha",
            {
                "codigo": "309",
                "necessidade": "horários e itinerário",
            },
        )

        assert prompt.messages

        print("PROMPT: APROVADO")

        # ============================================
        # 5. RESULTADO FINAL
        # ============================================

        print("\n" + "=" * 50)
        print("RESULTADO DOS TESTES")
        print("=" * 50)

        print(
            f"Ferramentas executadas: {aprovados}/5"
        )

        print(
            f"Ferramentas disponíveis: {len(nomes)}/7"
        )

        if aprovados != 5:
            raise RuntimeError(
                "Nem todas as ferramentas passaram."
            )

        print("\nTESTE DE INTEGRAÇÃO MCP: APROVADO")


if __name__ == "__main__":

    asyncio.run(main())
