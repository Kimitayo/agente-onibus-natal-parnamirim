
"""
DIAGNÓSTICO DO CATÁLOGO DE LINHAS BUS2

Utiliza o endpoint geocode identificado no JavaScript do Bus2.
1. Consulta /info para recuperar o centro do mapa.
2. Descriptografa a resposta usando o método já validado.
3. Consulta /geocode com o texto pesquisado.
4. Descriptografa e salva os resultados da pesquisa.

Não realiza ainda a coleta de todas as linhas.
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import requests

# Permite importar a função do extrator já existente.
PASTA_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA_SCRIPTS))

from extrair_bus2 import descriptografar


RAIZ_PROJETO = PASTA_SCRIPTS.parent


def interpretar_resposta(texto, data_referencia):
    """Interpreta uma resposta criptografada ou JSON puro."""

    try:
        objeto, data_chave = descriptografar(
            texto,
            data_referencia
        )
        return objeto, data_chave

    except Exception as erro:

        try:
            return json.loads(texto), None

        except json.JSONDecodeError:
            raise RuntimeError(
                f"Não foi possível interpretar a resposta: {erro}"
            )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--municipio",
        default="natal"
    )

    parser.add_argument(
        "--consulta",
        required=True
    )

    parser.add_argument(
        "--data",
        required=True,
        type=date.fromisoformat
    )

    args = parser.parse_args()

    base_api = (
        f"https://bus2.info/api/rn/{args.municipio}"
    )

    headers = {
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://bus2.info",
        "Referer": (
            f"https://bus2.info/rn/{args.municipio}"
        ),
        "User-Agent": "Mozilla/5.0"
    }

    pasta_saida = (
        RAIZ_PROJETO
        / "dados"
        / "bus2"
        / "respostas"
    )

    pasta_saida.mkdir(
        parents=True,
        exist_ok=True
    )

    with requests.Session() as sessao:

        sessao.headers.update(headers)

        # ==========================================
        # 1. CONSULTAR INFORMAÇÕES DO MUNICÍPIO
        # ==========================================

        print("\n=== CONSULTANDO INFO ===")

        resposta_info = sessao.get(
            f"{base_api}/info",
            timeout=30
        )

        resposta_info.raise_for_status()

        objeto_info, data_chave = interpretar_resposta(
            resposta_info.text,
            args.data
        )

        latitude, longitude = objeto_info["center"]

        print("Status:", resposta_info.status_code)
        print("Município:", objeto_info["title"])
        print("Centro:", latitude, longitude)
        print("Data da chave:", data_chave)

        # ==========================================
        # 2. PESQUISAR LINHAS
        # ==========================================

        print("\n=== CONSULTANDO GEOCODE ===")

        parametros = {
            "address": args.consulta,
            "lat": str(latitude),
            "lng": str(longitude)
        }

        resposta = sessao.get(
            f"{base_api}/geocode",
            params=parametros,
            timeout=30
        )

        resposta.raise_for_status()

        # Preservar resposta original.
        nome = re.sub(
            r"[^a-zA-Z0-9_-]+",
            "_",
            args.consulta
        )

        arquivo_bruto = (
            pasta_saida
            / f"geocode_{args.municipio}_{nome}_{args.data}.txt"
        )

        arquivo_bruto.write_text(
            resposta.text,
            encoding="utf-8"
        )

        objeto, data_chave = interpretar_resposta(
            resposta.text,
            args.data
        )

        # ==========================================
        # 3. ANALISAR RESULTADOS
        # ==========================================

        if isinstance(objeto, dict):
            itens = objeto.get("items", [])
        elif isinstance(objeto, list):
            itens = objeto
        else:
            itens = []

        arquivo_json = (
            pasta_saida
            / f"geocode_{args.municipio}_{nome}_{args.data}.json"
        )

        arquivo_json.write_text(
            json.dumps(
                objeto,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        print("\n=== RESULTADO DA PESQUISA ===")
        print("URL:", resposta.url)
        print("Status HTTP:", resposta.status_code)
        print("Content-Type:", resposta.headers.get("Content-Type"))
        print("Tamanho:", len(resposta.content), "bytes")
        print("Data da chave:", data_chave)
        print("Resultados encontrados:", len(itens))

        for item in itens:

            rota = item.get("route") or {}

            print("\n------------------------------")
            print("Tipo:", item.get("type"))
            print("ID:", item.get("id"))
            print("Descrição:", item.get("description"))
            print("Código:", rota.get("shortName"))

        print("\n=== ARQUIVOS GERADOS ===")
        print("Resposta original:", arquivo_bruto)
        print("JSON tratado:", arquivo_json)

        print("\nDiagnóstico concluído!")


if __name__ == "__main__":
    main()
