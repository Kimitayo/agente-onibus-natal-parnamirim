
"""
DESCRIPTOGRAFAR E NORMALIZAR PARADAS DO BUS2

Objetivo:
1. Ler a resposta criptografada de um tile do BUS2.
2. Descriptografar usando AES-CBC e PKCS7.
3. Identificar automaticamente a senha derivada da data.
4. Converter os registros para JSON e CSV.
5. Validar IDs, nomes e coordenadas.

O script trabalha com uma resposta já coletada.
Não realiza novas requisições HTTP.
"""

import argparse
import base64
import csv
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7


def senhas_da_data(d):
    """Gera as duas senhas utilizadas pelo BUS2."""

    ano = d.year
    mes_utc = d.month - 1
    dia_semana_utc = (d.weekday() + 1) % 7

    opcao_a = (
        f"4ALHGa@Nk<,{ano}X9WM0a^Y^zTg%Wc{dia_semana_utc}"
        f"}}QZ_*cm@9fq&t)6jis[31{mes_utc}%HKvpfZJfglbwD}}F{{4"
    )

    opcao_b = (
        f"BZ=>I1[gK9jk{ano}IaiF.@0#kaQyYa+{dia_semana_utc}"
        f"WS^LV=f6Z]sb=[IIiEU{mes_utc}E>*BM>:[%[So-q@@("
    )

    return opcao_a, opcao_b


def descriptografar(conteudo, data_referencia):
    """Descriptografa a resposta OpenSSL/CryptoJS."""

    dados = base64.b64decode(
        conteudo.strip(),
        validate=True
    )

    if not dados.startswith(b"Salted__"):
        raise ValueError("Cabeçalho OpenSSL não encontrado.")

    sal = dados[8:16]
    criptografado = dados[16:]

    if len(criptografado) % 16 != 0:
        raise ValueError("Tamanho inválido do conteúdo criptografado.")

    # Testa a data informada, o dia anterior e o seguinte.
    for delta in (0, -1, 1):

        data_tentativa = data_referencia + timedelta(days=delta)

        # Testa os dois padrões de senha.
        for variante, senha in enumerate(
            senhas_da_data(data_tentativa),
            start=1
        ):

            # Derivação da chave e do vetor de inicialização.
            material = b""
            anterior = b""

            while len(material) < 48:

                anterior = hashlib.md5(
                    anterior + senha.encode("utf-8") + sal
                ).digest()

                material += anterior

            chave = material[:32]
            iv = material[32:48]

            # Descriptografia AES-CBC.
            descriptografador = Cipher(
                algorithms.AES(chave),
                modes.CBC(iv)
            ).decryptor()

            bruto = (
                descriptografador.update(criptografado)
                + descriptografador.finalize()
            )

            try:
                # Remoção do preenchimento PKCS7.
                unpadder = PKCS7(128).unpadder()

                texto = (
                    unpadder.update(bruto)
                    + unpadder.finalize()
                ).decode("utf-8")

                # Converte o JSON em objeto Python.
                objeto = json.loads(texto)

                return objeto, data_tentativa, variante

            except (ValueError, UnicodeDecodeError):
                continue

    raise ValueError(
        "Não foi possível descriptografar a resposta."
    )


def normalizar_paradas(
    objeto,
    data_referencia,
    data_chave,
    variante,
    zoom,
    x,
    y
):
    """Valida e organiza as paradas do tile."""

    if not isinstance(objeto, list):
        raise ValueError("A resposta não contém uma lista de paradas.")

    registros = []

    for indice, parada in enumerate(objeto, start=1):

        if not isinstance(parada, dict):
            raise ValueError(
                f"Registro {indice} não é um objeto JSON."
            )

        campos = ["id", "name", "lat", "lon"]

        ausentes = [
            campo for campo in campos
            if campo not in parada or parada[campo] is None
        ]

        if ausentes:
            raise ValueError(
                f"Registro {indice} possui campos ausentes: {ausentes}"
            )

        try:
            latitude = float(parada["lat"])
            longitude = float(parada["lon"])
        except (TypeError, ValueError):
            raise ValueError(
                f"Coordenadas inválidas no registro {indice}."
            )

        if not -90 <= latitude <= 90:
            raise ValueError(
                f"Latitude inválida no registro {indice}."
            )

        if not -180 <= longitude <= 180:
            raise ValueError(
                f"Longitude inválida no registro {indice}."
            )

        registros.append({
            "fonte": "BUS2",
            "data_coleta": data_referencia.isoformat(),
            "data_chave": data_chave.isoformat(),
            "variante_chave": variante,
            "zoom": zoom,
            "tile_x": x,
            "tile_y": y,
            "id_parada": str(parada["id"]),
            "nome_parada": str(parada["name"]),
            "latitude": latitude,
            "longitude": longitude
        })

    return registros


def main():

    parser = argparse.ArgumentParser(
        description="Descriptografa e normaliza um tile de paradas BUS2."
    )

    parser.add_argument(
        "--entrada",
        type=Path,
        required=True
    )

    parser.add_argument(
        "--data",
        type=date.fromisoformat,
        required=True
    )

    parser.add_argument(
        "--saida",
        type=Path,
        default=Path("dados/bus2/tratados")
    )

    parser.add_argument("--zoom", type=int, default=13)
    parser.add_argument("--x", type=int, default=3293)
    parser.add_argument("--y", type=int, default=4227)

    args = parser.parse_args()

    print("=" * 55)
    print("DESCRIPTOGRAFIA DE PARADAS BUS2")
    print("=" * 55)

    # 1. Lê a resposta original.
    conteudo = args.entrada.read_text(encoding="utf-8")

    # 2. Descriptografa.
    objeto, data_chave, variante = descriptografar(
        conteudo,
        args.data
    )

    # 3. Normaliza e valida.
    registros = normalizar_paradas(
        objeto,
        args.data,
        data_chave,
        variante,
        args.zoom,
        args.x,
        args.y
    )

    if not registros:
        raise ValueError("Nenhuma parada foi encontrada.")

    # 4. Calcula indicadores de qualidade.
    ids = [r["id_parada"] for r in registros]

    coordenadas = [
        (r["latitude"], r["longitude"])
        for r in registros
    ]

    ids_distintos = len(set(ids))
    coordenadas_distintas = len(set(coordenadas))

    # 5. Cria o diretório de saída.
    args.saida.mkdir(parents=True, exist_ok=True)

    nome_base = (
        f"bus2_paradas_z{args.zoom}"
        f"_x{args.x}_y{args.y}"
    )

    caminho_json = args.saida / f"{nome_base}.json"
    caminho_csv = args.saida / f"{nome_base}.csv"

    # 6. Salva o JSON original descriptografado.
    caminho_json.write_text(
        json.dumps(objeto, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    # 7. Salva o CSV normalizado.
    with caminho_csv.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        campos = list(registros[0].keys())

        escritor = csv.DictWriter(
            arquivo,
            fieldnames=campos
        )

        escritor.writeheader()
        escritor.writerows(registros)

    # 8. Apresenta o relatório.
    print("\n=== RESULTADO ===")

    print(f"Data de referência: {args.data}")
    print(f"Data utilizada na chave: {data_chave}")
    print(f"Variante da senha: {variante}")

    print(f"\nParadas recuperadas: {len(registros)}")
    print(f"IDs distintos: {ids_distintos}")
    print(f"IDs duplicados: {len(ids) - ids_distintos}")

    print(f"Coordenadas distintas: {coordenadas_distintas}")
    print(
        "Coordenadas duplicadas:",
        len(coordenadas) - coordenadas_distintas
    )

    print("\n=== ARQUIVOS GERADOS ===")
    print(f"JSON: {caminho_json}")
    print(f"CSV: {caminho_csv}")

    print("\nProcessamento concluído!")


if __name__ == "__main__":
    main()
