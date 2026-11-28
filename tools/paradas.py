
"""
OBJETIVO:
Disponibilizar ferramentas de consulta às paradas de ônibus de
Natal e Parnamirim utilizando a base consolidada BUS2 + GeoNatal.

FUNCIONALIDADES:
1. Buscar paradas próximas de uma localização.
2. Buscar paradas pelo nome ou parte do nome.
3. Buscar paradas pelo identificador BUS2 ou GeoNatal.

INTEGRAÇÃO:
A ferramenta utiliza a base consolidada, que preserva os registros
originais das duas fontes.

As correspondências fortes são representadas como uma única parada,
mantendo os identificadores e as coordenadas de ambas as fontes.

Registros sem correspondência forte permanecem independentes.

CRITÉRIOS:
- Coordenadas BUS2 têm prioridade para calcular distâncias.
- Coordenadas GeoNatal são utilizadas quando BUS2 não está disponível.
- O nome GeoNatal é priorizado na apresentação.
- A distância é geográfica, em linha reta, calculada por Haversine.
"""

import argparse
import csv
import json
import math
import unicodedata
from pathlib import Path


# ============================================================
# CONFIGURAÇÕES
# ============================================================

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

CAMINHO_CSV = (
    RAIZ_PROJETO
    / "dados"
    / "paradas"
    / "consolidadas"
    / "paradas_consolidadas_2026-11-28.csv"
)

RAIO_TERRA = 6_371_000


# ============================================================
# FUNÇÕES AUXILIARES
# ============================================================

def normalizar_texto(texto):
    """
    Normaliza textos para permitir buscas sem diferenciar
    maiúsculas, minúsculas ou acentuação.
    """

    texto = unicodedata.normalize("NFKD", str(texto))

    texto = "".join(
        caractere
        for caractere in texto
        if not unicodedata.combining(caractere)
    )

    return texto.casefold().strip()


def converter_float(valor):
    """Converte um campo numérico do CSV em float ou None."""

    if valor is None or str(valor).strip() == "":
        return None

    numero = float(valor)

    if not math.isfinite(numero):
        raise ValueError("Coordenada numérica inválida.")

    return numero


def calcular_distancia(lat1, lon1, lat2, lon2):
    """
    Calcula a distância geográfica entre duas coordenadas
    utilizando a fórmula de Haversine.

    Retorna a distância em metros.
    """

    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)

    diferenca_lat = lat2 - lat1
    diferenca_lon = lon2 - lon1

    a = (
        math.sin(diferenca_lat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(diferenca_lon / 2) ** 2
    )

    a = max(0.0, min(1.0, a))

    return (
        2 * RAIO_TERRA * math.asin(math.sqrt(a))
    )


def validar_limite(limite):
    """Verifica se a quantidade solicitada é válida."""

    if (
        isinstance(limite, bool)
        or not isinstance(limite, int)
        or limite < 1
    ):
        raise ValueError(
            "O limite deve ser um número inteiro positivo."
        )


def validar_coordenadas(latitude, longitude):
    """Valida latitude e longitude."""

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        raise ValueError("Latitude e longitude devem ser numéricas.")

    if not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise ValueError("Latitude inválida.")

    if not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise ValueError("Longitude inválida.")

    return latitude, longitude


# ============================================================
# CARREGAMENTO DA BASE CONSOLIDADA
# ============================================================

def carregar_paradas():
    """
    Carrega os registros da base consolidada.

    Cada registro representa:
    - Uma parada integrada por correspondência forte; ou
    - Uma parada individual de uma das fontes.

    Preserva os IDs, nomes, coordenadas e informações de integração.
    """

    if not CAMINHO_CSV.exists():
        raise FileNotFoundError(
            f"Base consolidada não encontrada: {CAMINHO_CSV}"
        )

    resultados = []

    with CAMINHO_CSV.open(
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        leitor = csv.DictReader(arquivo)

        campos_obrigatorios = {
            "id_parada_consolidada",
            "status_integracao",
            "id_bus2",
            "id_geonatal",
            "nome_bus2",
            "nome_geonatal",
            "latitude_bus2",
            "longitude_bus2",
            "latitude_geonatal",
            "longitude_geonatal",
        }

        campos_disponiveis = set(leitor.fieldnames or [])

        faltantes = campos_obrigatorios - campos_disponiveis

        if faltantes:
            raise ValueError(
                f"Colunas ausentes na base: {sorted(faltantes)}"
            )

        for numero_linha, registro in enumerate(leitor, start=2):

            try:
                # Identificadores originais
                id_bus2 = registro.get("id_bus2", "").strip()
                id_geonatal = registro.get("id_geonatal", "").strip()

                # Nomes originais
                nome_bus2 = registro.get("nome_bus2", "").strip()
                nome_geonatal = registro.get("nome_geonatal", "").strip()

                # Coordenadas originais do BUS2
                lat_bus2 = converter_float(
                    registro.get("latitude_bus2")
                )

                lon_bus2 = converter_float(
                    registro.get("longitude_bus2")
                )

                # Coordenadas originais do GeoNatal
                lat_geo = converter_float(
                    registro.get("latitude_geonatal")
                )

                lon_geo = converter_float(
                    registro.get("longitude_geonatal")
                )

                # Verificar pares de coordenadas incompletos
                if (lat_bus2 is None) != (lon_bus2 is None):
                    raise ValueError(
                        "Coordenadas BUS2 incompletas."
                    )

                if (lat_geo is None) != (lon_geo is None):
                    raise ValueError(
                        "Coordenadas GeoNatal incompletas."
                    )

                # Prioridade: BUS2. Alternativa: GeoNatal.
                if lat_bus2 is not None:
                    latitude = lat_bus2
                    longitude = lon_bus2
                    fonte_coordenadas = "BUS2"

                elif lat_geo is not None:
                    latitude = lat_geo
                    longitude = lon_geo
                    fonte_coordenadas = "GeoNatal"

                else:
                    raise ValueError(
                        "Registro sem coordenadas válidas."
                    )

                # Nome de apresentação
                nome_principal = (
                    nome_geonatal
                    or nome_bus2
                    or "Parada sem nome"
                )

                parada = {
                    "id_parada_consolidada":
                        registro["id_parada_consolidada"],

                    "nome": nome_principal,

                    "id_bus2": id_bus2 or None,
                    "nome_bus2": nome_bus2 or None,

                    "id_geonatal": id_geonatal or None,
                    "nome_geonatal": nome_geonatal or None,

                    "latitude": latitude,
                    "longitude": longitude,
                    "fonte_coordenadas": fonte_coordenadas,

                    "latitude_bus2": lat_bus2,
                    "longitude_bus2": lon_bus2,

                    "latitude_geonatal": lat_geo,
                    "longitude_geonatal": lon_geo,

                    "fontes_presentes":
                        registro.get("fontes_presentes", ""),

                    "status_integracao":
                        registro.get("status_integracao", ""),

                    "classificacao_correspondencia":
                        registro.get(
                            "classificacao_correspondencia", ""
                        ),

                    "distancia_correspondencia_m":
                        converter_float(
                            registro.get("distancia_correspondencia_m")
                        ),

                    "observacao":
                        registro.get("observacao", ""),
                }

                resultados.append(parada)

            except (ValueError, TypeError) as erro:
                raise ValueError(
                    f"Erro ao processar linha {numero_linha} "
                    f"da base consolidada: {erro}"
                )

    return resultados


# ============================================================
# 1. BUSCA POR PROXIMIDADE
# ============================================================

def buscar_paradas_proximas(latitude, longitude, limite=5):
    """
    Busca as paradas mais próximas de uma localização.

    Args:
        latitude: Latitude do usuário.
        longitude: Longitude do usuário.
        limite: Quantidade máxima de resultados.

    Returns:
        Lista de paradas ordenadas pela distância.
    """

    latitude, longitude = validar_coordenadas(
        latitude,
        longitude
    )

    validar_limite(limite)

    paradas = carregar_paradas()

    resultados = []

    for parada in paradas:

        distancia = calcular_distancia(
            latitude,
            longitude,
            parada["latitude"],
            parada["longitude"]
        )

        resultado = parada.copy()

        resultado["distancia_metros"] = round(
            distancia,
            2
        )

        resultados.append(resultado)

    resultados.sort(
        key=lambda parada: parada["distancia_metros"]
    )

    return resultados[:limite]


# ============================================================
# 2. BUSCA POR NOME
# ============================================================

def buscar_paradas_por_nome(termo, limite=10):
    """
    Busca paradas pelo nome ou por parte do nome.

    Pesquisa tanto nos nomes do BUS2 quanto nos nomes
    do GeoNatal.

    A busca não diferencia maiúsculas, minúsculas ou acentos.
    """

    if not isinstance(termo, str) or not termo.strip():
        raise ValueError("Informe um nome para realizar a busca.")

    validar_limite(limite)

    termo_normalizado = normalizar_texto(termo)

    paradas = carregar_paradas()

    resultados = []

    for parada in paradas:

        nome_bus2 = normalizar_texto(
            parada["nome_bus2"] or ""
        )

        nome_geo = normalizar_texto(
            parada["nome_geonatal"] or ""
        )

        # Verificar correspondência em qualquer uma das fontes
        if (
            termo_normalizado in nome_bus2
            or termo_normalizado in nome_geo
        ):
            resultados.append(parada)

    return resultados[:limite]


# ============================================================
# 3. BUSCA POR IDENTIFICADOR
# ============================================================

def buscar_parada_por_id(identificador):
    """
    Busca uma parada pelo identificador.

    Aceita:
    - ID consolidado;
    - ID original BUS2;
    - ID original GeoNatal.

    Retorna o registro completo ou None se não encontrar.
    """

    if identificador is None or not str(identificador).strip():
        raise ValueError("Informe um identificador válido.")

    identificador = str(identificador).strip().casefold()

    paradas = carregar_paradas()

    for parada in paradas:

        identificadores = [
            parada["id_parada_consolidada"],
            parada["id_bus2"],
            parada["id_geonatal"],
        ]

        for id_parada in identificadores:

            if (
                id_parada is not None
                and str(id_parada).casefold() == identificador
            ):
                return parada

    return None


# ============================================================
# EXECUÇÃO PELO TERMINAL
# ============================================================

def main():
    """Permite testar as três funcionalidades pelo terminal."""

    parser = argparse.ArgumentParser(
        description="Consultar paradas BUS2 + GeoNatal."
    )

    parser.add_argument(
        "--lat",
        type=float,
        help="Latitude da localização."
    )

    parser.add_argument(
        "--lon",
        type=float,
        help="Longitude da localização."
    )

    parser.add_argument(
        "--nome",
        type=str,
        help="Nome ou parte do nome da parada."
    )

    parser.add_argument(
        "--id",
        dest="identificador",
        type=str,
        help="Identificador BUS2, GeoNatal ou consolidado."
    )

    parser.add_argument(
        "--limite",
        type=int,
        default=5,
        help="Quantidade máxima de resultados."
    )

    args = parser.parse_args()

    modo_proximidade = (
        args.lat is not None or args.lon is not None
    )

    modos = sum([
        modo_proximidade,
        args.nome is not None,
        args.identificador is not None,
    ])

    if modos != 1:
        parser.error(
            "Informe apenas uma modalidade: "
            "--lat e --lon, --nome ou --id."
        )

    if modo_proximidade:

        if args.lat is None or args.lon is None:
            parser.error(
                "Para busca por proximidade, informe --lat e --lon."
            )

        resultado = buscar_paradas_proximas(
            latitude=args.lat,
            longitude=args.lon,
            limite=args.limite
        )

    elif args.nome is not None:

        resultado = buscar_paradas_por_nome(
            termo=args.nome,
            limite=args.limite
        )

    else:

        resultado = buscar_parada_por_id(
            identificador=args.identificador
        )

    print(json.dumps(
        resultado,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":
    main()
