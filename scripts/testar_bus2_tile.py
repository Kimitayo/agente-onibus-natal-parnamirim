
"""
TESTE DE ACESSO A UM TILE DE PARADAS DO BUS2

Objetivo:
Verificar se conseguimos consultar diretamente pelo Python
o endpoint de paradas do BUS2, sem utilizar o navegador.

Neste primeiro teste, não enviaremos o cabeçalho x-rid.
Queremos descobrir se ele é realmente necessário para a consulta.

A resposta será salva para utilizarmos posteriormente
na etapa de descriptografia e normalização.
"""

from pathlib import Path
import requests


# Endpoint de um tile que já testamos no navegador.
URL = (
    "https://bus2.info/api/rn/natal/stops/tiled/13/3293/4226"
)

# Cabeçalhos básicos da requisição.
HEADERS = {
    "Accept": "*/*",
    "Referer": "https://bus2.info/",
    "User-Agent": "Mozilla/5.0"
}


def main():

    print("=" * 55)
    print("TESTE DE CONEXÃO COM O BUS2")
    print("=" * 55)

    try:
        resposta = requests.get(
            URL,
            headers=HEADERS,
            timeout=30
        )

        print(f"\nStatus HTTP: {resposta.status_code}")
        print(
            "Content-Type:",
            resposta.headers.get("Content-Type")
        )

        print(
            "Tamanho da resposta:",
            len(resposta.content),
            "bytes"
        )

        if resposta.status_code != 200:
            print("\nA requisição não foi aceita.")
            print("Resposta do servidor:")
            print(resposta.text[:500])
            return

        conteudo = resposta.text.strip()

        # Diretório para armazenar as respostas originais.
        pasta_saida = Path("dados/bus2/respostas")
        pasta_saida.mkdir(parents=True, exist_ok=True)

        arquivo = pasta_saida / "tile_z13_x3293_y4226.txt"

        arquivo.write_text(
            conteudo,
            encoding="utf-8"
        )

        print("\nRequisição realizada com sucesso!")

        print("Arquivo salvo em:", arquivo)

        print("\nInício da resposta:")
        print(conteudo[:100])

        if conteudo.startswith("U2FsdGVkX1"):
            print("\nResposta criptografada no formato esperado.")
        else:
            print("\nA resposta não começa com o prefixo esperado.")

    except requests.RequestException as erro:
        print("\nErro durante a requisição:")
        print(erro)


if __name__ == "__main__":
    main()
