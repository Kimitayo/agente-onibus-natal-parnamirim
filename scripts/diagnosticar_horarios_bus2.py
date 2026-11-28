
"""
DIAGNÓSTICO DE HORÁRIOS DO BUS2

Consulta os dados de uma linha de ônibus diretamente pela API.

Etapas:
1. Consulta os metadados da linha.
2. Consulta a programação de horários para uma data.
3. Descriptografa as respostas, quando necessário.
4. Separa os horários de ida e volta.
5. Salva as respostas originais e os JSONs.

A função de descriptografia é reaproveitada de extrair_bus2.py.
"""

import argparse
import json
import re
import sys

from datetime import date
from pathlib import Path
from urllib.parse import quote

import requests


# ==========================================
# IMPORTAR A DESCRIPTOGRAFIA JÁ IMPLEMENTADA
# ==========================================

PASTA_SCRIPTS = Path(__file__).resolve().parent

sys.path.insert(0, str(PASTA_SCRIPTS))

from extrair_bus2 import descriptografar


# ==========================================
# INTERPRETAR A RESPOSTA DA API
# ==========================================

def interpretar_resposta(texto, data_referencia):
    """
    Tenta descriptografar a resposta.
    Se ela já estiver em JSON puro, apenas interpreta.
    """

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


# ==========================================
# REALIZAR REQUISIÇÃO
# ==========================================

def consultar_api(sessao, url, data_referencia):

    resposta = sessao.get(
        url,
        timeout=30
    )

    resposta.raise_for_status()

    objeto, data_chave = interpretar_resposta(
        resposta.text,
        data_referencia
    )

    return resposta, objeto, data_chave


# ==========================================
# SALVAR ARQUIVOS
# ==========================================

def salvar_json(caminho, objeto):

    caminho.write_text(
        json.dumps(
            objeto,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )


# ==========================================
# EXECUÇÃO PRINCIPAL
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--municipio",
        default="natal"
    )

    parser.add_argument(
        "--linha-id",
        required=True,
        help="Identificador completo da linha retornado pelo geocode."
    )

    parser.add_argument(
        "--data",
        required=True,
        type=date.fromisoformat,
        help="Data da consulta no formato YYYY-MM-DD."
    )

    args = parser.parse_args()

    # ======================================
    # CONFIGURAÇÕES
    # ======================================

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

    # O Bus2 substitui "/" por "|" no identificador.
    route_id = args.linha_id.replace("/", "|")

    # Codificar o identificador para utilização na URL.
    route_id_url = quote(route_id, safe="")

    url_rota = (
        f"{base_api}/routes/{route_id_url}"
    )

    data_url = args.data.strftime("%d%m%Y")

    url_horarios = (
        f"{url_rota}/timetable/{data_url}"
    )

    codigo = args.linha_id.split(" - ")[0]

    codigo_arquivo = re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        codigo
    )

    pasta_saida = (
        Path(__file__).resolve().parent.parent
        / "dados"
        / "bus2"
        / "respostas"
    )

    pasta_saida.mkdir(
        parents=True,
        exist_ok=True
    )

    # ======================================
    # ABRIR SESSÃO
    # ======================================

    with requests.Session() as sessao:

        sessao.headers.update(headers)

        # ==================================
        # 1. CONSULTAR METADADOS DA LINHA
        # ==================================

        print("\n=== CONSULTANDO LINHA ===")

        resposta_rota, dados_rota, chave_rota = (
            consultar_api(
                sessao,
                url_rota,
                args.data
            )
        )

        print("Status:", resposta_rota.status_code)
        print("URL:", resposta_rota.url)
        print("Data da chave:", chave_rota)

        arquivo_rota_txt = (
            pasta_saida
            / f"bus2_{codigo_arquivo}_rota_{args.data}.txt"
        )

        arquivo_rota_json = (
            pasta_saida
            / f"bus2_{codigo_arquivo}_rota_{args.data}.json"
        )

        arquivo_rota_txt.write_text(
            resposta_rota.text,
            encoding="utf-8"
        )

        salvar_json(
            arquivo_rota_json,
            dados_rota
        )

        print("\n=== DADOS DA LINHA ===")

        if isinstance(dados_rota, dict):

            print("Campos encontrados:")

            for campo, valor in dados_rota.items():

                if campo != "timetable":
                    print(f"{campo}: {valor}")

        # ==================================
        # 2. CONSULTAR HORÁRIOS
        # ==================================

        print("\n=== CONSULTANDO HORÁRIOS ===")

        resposta_horarios, dados_horarios, chave_horarios = (
            consultar_api(
                sessao,
                url_horarios,
                args.data
            )
        )

        print("Status:", resposta_horarios.status_code)
        print("URL:", resposta_horarios.url)
        print("Data da chave:", chave_horarios)

        arquivo_horarios_txt = (
            pasta_saida
            / f"bus2_{codigo_arquivo}_horarios_{args.data}.txt"
        )

        arquivo_horarios_json = (
            pasta_saida
            / f"bus2_{codigo_arquivo}_horarios_{args.data}.json"
        )

        arquivo_horarios_txt.write_text(
            resposta_horarios.text,
            encoding="utf-8"
        )

        salvar_json(
            arquivo_horarios_json,
            dados_horarios
        )

        # ==================================
        # 3. SEPARAR IDA E VOLTA
        # ==================================

        print("\n=== PROGRAMAÇÃO DE VIAGENS ===")

        timetable = dados_horarios.get(
            "timetable",
            {}
        )

        if not isinstance(timetable, dict):

            print("Formato inesperado para timetable.")
            print("Campos disponíveis:", list(dados_horarios.keys()))

            return

        for sentido, viagens in timetable.items():

            if sentido == "0":
                nome_sentido = "IDA"

            elif sentido == "1":
                nome_sentido = "VOLTA"

            else:
                nome_sentido = f"SENTIDO {sentido}"

            print(f"\n--- {nome_sentido} ---")

            print("Total de viagens:", len(viagens))

            for viagem in viagens[:8]:

                print(
                    "Partida:", viagem.get("scheduledDeparture"),
                    "| Destino:", viagem.get("headsign"),
                    "| Trip ID:", viagem.get("tripId")
                )

        # ==================================
        # 4. RESULTADO FINAL
        # ==================================

        print("\n=== ARQUIVOS GERADOS ===")

        print("Metadados TXT:", arquivo_rota_txt)
        print("Metadados JSON:", arquivo_rota_json)

        print("Horários TXT:", arquivo_horarios_txt)
        print("Horários JSON:", arquivo_horarios_json)

        print("\nConsulta concluída!")


if __name__ == "__main__":
    main()
