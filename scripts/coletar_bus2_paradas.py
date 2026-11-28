
"""
COLETOR AUTOMÁTICO DE PARADAS DO BUS2

Percorre uma região geográfica de Natal e Parnamirim,
consulta os tiles do BUS2, salva as respostas originais,
descriptografa os dados e consolida todas as paradas.

Reutiliza a função descriptografar() de:
scripts/descriptografar_bus2_tile.py

Execução de teste:
python scripts/coletar_bus2_paradas.py --somente-testados

Coleta completa:
python scripts/coletar_bus2_paradas.py
"""

import argparse
import csv
import json
import sys
import time

from datetime import date
from pathlib import Path

import requests


# ============================================================
# CONFIGURAÇÃO DOS CAMINHOS
# ============================================================

RAIZ = Path(__file__).resolve().parents[1]

PASTA_RESPOSTAS = RAIZ / "dados" / "bus2" / "respostas" / "tiles"
PASTA_TRATADOS = RAIZ / "dados" / "bus2" / "tratados"

sys.path.insert(0, str(RAIZ))

from scripts.descriptografar_bus2_tile import descriptografar


# ============================================================
# CONFIGURAÇÃO DO BUS2
# ============================================================

URL_BASE = "https://bus2.info/api/rn/natal/stops/tiled"

ZOOM = 13

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://bus2.info/rn/natal",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Safari/537.36"
    )
}


# ============================================================
# TILES JÁ TESTADOS
# ============================================================

TILES_TESTADOS = [
    (13, 3293, 4227),
    (13, 3294, 4227),
    (13, 3293, 4226),
]


# ============================================================
# NORMALIZAÇÃO DAS PARADAS
# ============================================================

def normalizar_paradas(obj, zoom, x, y, data_referencia):

    if isinstance(obj, dict):
        for chave in ("stops", "items", "data"):
            if isinstance(obj.get(chave), list):
                obj = obj[chave]
                break

    if not isinstance(obj, list):
        raise ValueError("Formato inesperado na resposta descriptografada.")

    resultado = []

    for parada in obj:

        if not isinstance(parada, dict):
            continue

        identificador = parada.get("id")
        nome = parada.get("name")
        latitude = parada.get("lat")
        longitude = parada.get("lon")

        if not all(v is not None for v in (
            identificador, nome, latitude, longitude
        )):
            continue

        try:
            resultado.append({
                "id": str(identificador),
                "nome": str(nome),
                "latitude": float(latitude),
                "longitude": float(longitude),
                "fonte": "BUS2",
                "data_referencia": data_referencia.isoformat(),
                "zoom": zoom,
                "tile_x": x,
                "tile_y": y
            })

        except (ValueError, TypeError):
            continue

    return resultado


# ============================================================
# CONSULTA E DESCRIPTOGRAFIA DE UM TILE
# ============================================================

def coletar_tile(session, zoom, x, y, data_referencia):

    url = f"{URL_BASE}/{zoom}/{x}/{y}"

    print(f"\nConsultando tile: z={zoom}, x={x}, y={y}")

    resposta = None

    for tentativa in range(1, 4):

        try:
            resposta = session.get(url, timeout=30)
            resposta.raise_for_status()
            break

        except requests.RequestException as erro:

            print(f"  Tentativa {tentativa}/3: {erro}")

            if tentativa == 3:
                raise

            time.sleep(2)

    conteudo = resposta.text.strip()

    if not conteudo:
        raise ValueError("Resposta vazia do BUS2.")

    # Salva a resposta original para auditoria.
    caminho_resposta = (
        PASTA_RESPOSTAS /
        f"tile_z{zoom}_x{x}_y{y}.txt"
    )

    caminho_resposta.write_text(
        conteudo,
        encoding="utf-8"
    )

    # Descriptografa usando a função já validada.
    resultado = descriptografar(conteudo, data_referencia)

    if isinstance(resultado, tuple):
        obj = resultado[0]
    else:
        obj = resultado

    paradas = normalizar_paradas(
        obj,
        zoom,
        x,
        y,
        data_referencia
    )

    print(f"  Paradas recuperadas: {len(paradas)}")

    return paradas


# ============================================================
# CONSOLIDAÇÃO E REMOÇÃO DE DUPLICIDADES
# ============================================================

def consolidar_paradas(registros):

    paradas_unicas = {}

    duplicados = 0

    for parada in registros:

        identificador = parada["id"]

        if identificador in paradas_unicas:
            duplicados += 1
            continue

        paradas_unicas[identificador] = parada

    return list(paradas_unicas.values()), duplicados


# ============================================================
# SALVAMENTO DOS ARQUIVOS
# ============================================================

def salvar_resultados(paradas, data_referencia, relatorio):

    data_nome = data_referencia.isoformat()

    caminho_json = (
        PASTA_TRATADOS /
        f"bus2_paradas_natal_parnamirim_{data_nome}.json"
    )

    caminho_csv = (
        PASTA_TRATADOS /
        f"bus2_paradas_natal_parnamirim_{data_nome}.csv"
    )

    caminho_relatorio = (
        PASTA_TRATADOS /
        f"relatorio_coleta_bus2_{data_nome}.json"
    )

    caminho_json.write_text(
        json.dumps(paradas, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    if paradas:

        with caminho_csv.open(
            "w",
            encoding="utf-8-sig",
            newline=""
        ) as arquivo:

            campos = list(paradas[0].keys())

            escritor = csv.DictWriter(
                arquivo,
                fieldnames=campos
            )

            escritor.writeheader()
            escritor.writerows(paradas)

    caminho_relatorio.write_text(
        json.dumps(relatorio, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\n=== ARQUIVOS GERADOS ===")
    print(f"JSON: {caminho_json}")
    print(f"CSV: {caminho_csv}")
    print(f"Relatório: {caminho_relatorio}")


# ============================================================
# EXECUÇÃO PRINCIPAL
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Coletor automático de paradas do BUS2."
    )

    parser.add_argument(
        "--data",
        type=date.fromisoformat,
        default=date.today(),
        help="Data de referência da chave (YYYY-MM-DD)."
    )

    parser.add_argument(
        "--somente-testados",
        action="store_true",
        help="Consulta somente os três tiles já validados."
    )

    parser.add_argument("--x-min", type=int, default=3292)
    parser.add_argument("--x-max", type=int, default=3297)
    parser.add_argument("--y-min", type=int, default=4224)
    parser.add_argument("--y-max", type=int, default=4231)

    parser.add_argument(
        "--pausa",
        type=float,
        default=0.4
    )

    args = parser.parse_args()

    PASTA_RESPOSTAS.mkdir(parents=True, exist_ok=True)
    PASTA_TRATADOS.mkdir(parents=True, exist_ok=True)

    if args.somente_testados:

        tiles = TILES_TESTADOS

    else:

        tiles = [
            (ZOOM, x, y)
            for x in range(args.x_min, args.x_max + 1)
            for y in range(args.y_min, args.y_max + 1)
        ]

    print("=" * 55)
    print("COLETA AUTOMÁTICA DE PARADAS - BUS2")
    print("=" * 55)

    print(f"Data de referência: {args.data}")
    print(f"Total de tiles: {len(tiles)}")

    session = requests.Session()
    session.headers.update(HEADERS)

    registros = []
    erros = []

    for indice, (zoom, x, y) in enumerate(tiles, start=1):

        print(f"\n[{indice}/{len(tiles)}]")

        try:

            paradas = coletar_tile(
                session,
                zoom,
                x,
                y,
                args.data
            )

            registros.extend(paradas)

        except Exception as erro:

            mensagem = {
                "zoom": zoom,
                "x": x,
                "y": y,
                "erro": str(erro)
            }

            erros.append(mensagem)

            print(f"  ERRO: {erro}")

        if indice < len(tiles):
            time.sleep(args.pausa)

    paradas_unicas, duplicados = consolidar_paradas(registros)

    relatorio = {
        "fonte": "BUS2",
        "data_referencia": args.data.isoformat(),
        "zoom": ZOOM,
        "tiles_solicitados": len(tiles),
        "tiles_com_erro": len(erros),
        "tiles_processados": len(tiles) - len(erros),
        "registros_brutos": len(registros),
        "paradas_unicas": len(paradas_unicas),
        "duplicados_removidos": duplicados,
        "erros": erros
    }

    salvar_resultados(
        paradas_unicas,
        args.data,
        relatorio
    )

    print("\n" + "=" * 55)
    print("RESULTADO DA COLETA")
    print("=" * 55)

    print(f"Tiles solicitados: {len(tiles)}")
    print(f"Tiles processados: {relatorio['tiles_processados']}")
    print(f"Erros: {len(erros)}")
    print(f"Registros brutos: {len(registros)}")
    print(f"Paradas únicas: {len(paradas_unicas)}")
    print(f"Duplicados removidos: {duplicados}")

    session.close()


if __name__ == "__main__":
    main()
