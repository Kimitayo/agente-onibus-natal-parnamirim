
"""
Módulo de carregamento dos documentos das OSOs para o RAG.

Responsabilidades:
1. Ler os arquivos TXT extraídos das OSOs.
2. Separar o conteúdo por página.
3. Associar cada página aos metadados da OSO.
4. Transformar cada página em um Document do LangChain.

Utilizamos os TXT existentes para preservar o trabalho de extração
e limpeza já realizado no projeto.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from langchain_core.documents import Document # pra transformar em document e poder capturar page_content e metadata


# ============================================================
# 1. CAMINHOS DO PROJETO
# ============================================================

# A raiz do projeto é a pasta que contém a pasta rag/.
RAIZ_PROJETO = Path(__file__).resolve().parents[1]

# Pasta que contém os 40 textos extraídos das OSOs.
PASTA_TEXTOS = (
    RAIZ_PROJETO
    / "dados"
    / "oso"
    / "tratados"
    / "textos_extraidos"
)

# CSV que contém os metadados de cada OSO.
ARQUIVO_METADADOS = (
    RAIZ_PROJETO
    / "dados"
    / "oso"
    / "tratados"
    / "osos_metadados.csv"
)


# ============================================================
# 2. IDENTIFICAÇÃO DAS PÁGINAS
# ============================================================

# Exemplo encontrado nos TXT:
# ==================== PÁGINA 1 ====================

PADRAO_PAGINA = re.compile(
    r"^[ \t]*=+[ \t]*PÁGINA[ \t]+(\d+)[ \t]*=+[ \t]*$",
    flags=re.IGNORECASE | re.MULTILINE,
)


def normalizar_nome_arquivo(nome: str) -> str:
    """
    Retira a extensão e normaliza o nome do arquivo.

    Exemplo:
    l-54-transnacional.pdf
    l-54-transnacional.txt

    Ambos passam a ter a mesma chave de identificação.
    """
    return Path(str(nome or "").strip()).stem.casefold()


# ============================================================
# 3. CARREGAMENTO DOS METADADOS
# ============================================================

def carregar_metadados_csv() -> dict[str, dict[str, str]]:
    """
    Lê o CSV de metadados e organiza os registros por arquivo de origem.

    O CSV utiliza ponto e vírgula como separador.
    O encoding utf-8-sig também trata o BOM do arquivo.
    """

    if not ARQUIVO_METADADOS.exists():
        raise FileNotFoundError(
            f"CSV de metadados não encontrado: {ARQUIVO_METADADOS}"
        )

    metadados_por_arquivo = {}

    with ARQUIVO_METADADOS.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        leitor = csv.DictReader(arquivo, delimiter=";")

        if not leitor.fieldnames or "arquivo_origem" not in leitor.fieldnames:
            raise ValueError(
                "O CSV não possui a coluna arquivo_origem."
            )

        for registro in leitor:

            arquivo_origem = (
                registro.get("arquivo_origem") or ""
            ).strip()

            if not arquivo_origem:
                continue

            chave = normalizar_nome_arquivo(arquivo_origem)

            metadados_por_arquivo[chave] = {
                str(campo): str(valor or "").strip()
                for campo, valor in registro.items()
            }

    return metadados_por_arquivo


# ============================================================
# 4. DIVISÃO DO TEXTO POR PÁGINA
# ============================================================

def separar_paginas(texto: str) -> list[tuple[int, str]]:
    """
    Divide o texto extraído utilizando os marcadores de página.

    Retorna uma lista de pares:
        (numero_da_pagina, conteudo_da_pagina)

    Se não houver marcadores, considera o arquivo como uma página.
    """

    marcadores = list(PADRAO_PAGINA.finditer(texto))

    if not marcadores:
        conteudo = texto.strip()

        if conteudo:
            return [(1, conteudo)]

        return []

    paginas = []

    for indice, marcador in enumerate(marcadores):

        inicio = marcador.end()

        if indice + 1 < len(marcadores):
            fim = marcadores[indice + 1].start()
        else:
            fim = len(texto)

        numero = int(marcador.group(1))
        conteudo = texto[inicio:fim].strip()

        if conteudo:
            paginas.append((numero, conteudo))

    return paginas


# ============================================================
# 5. METADADOS DE SEGURANÇA
# ============================================================

def extrair_metadados_do_texto(texto: str) -> dict[str, str]:
    """
    Recupera o número da OSO e a linha diretamente do texto.

    É uma alternativa caso algum registro não seja encontrado
    no CSV de metadados.
    """

    resultado = {}

    padrao_oso = re.search(
        r"OSO\s*-\s*ORDEM\s+DE\s+SERVIÇO\s+OPERACIONAL"
        r"\s*:\s*N[º°o]\s*([\w./-]+)",
        texto,
        flags=re.IGNORECASE,
    )

    if padrao_oso:
        resultado["numero_oso"] = padrao_oso.group(1)

    padrao_linha = re.search(
        r"^\s*LINHA\s+([A-Z0-9-]+)",
        texto,
        flags=re.IGNORECASE | re.MULTILINE,
    )

    if padrao_linha:
        resultado["linha"] = padrao_linha.group(1)

    return resultado


# ============================================================
# 6. CONSTRUÇÃO DOS METADADOS DO DOCUMENT
# ============================================================

def montar_metadata(
    registro_csv: dict[str, str],
    arquivo_txt: Path,
    numero_pagina: int,
    total_paginas: int,
    texto_pagina: str,
) -> dict[str, Any]:
    """
    Cria os metadados que acompanharão cada página.

    Preserva informações importantes para localizar a fonte
    posteriormente, como OSO, linha, empresa e vigência.
    """

    arquivo_pdf = registro_csv.get("arquivo_origem", "").strip()

    if not arquivo_pdf:
        arquivo_pdf = arquivo_txt.stem + ".pdf"

    metadata = {
        "source": arquivo_pdf,
        "arquivo_origem": arquivo_pdf,
        "arquivo_texto": arquivo_txt.name,
        "page": numero_pagina,
        "total_pages": total_paginas,
    }

    campos_importantes = [
        "numero_oso",
        "linha",
        "nome_linha",
        "empresa",
        "descricao_operacao",
        "periodo_operacao",
        "tipo_operacao",
        "data_emissao",
        "vigencia",
        "quantidade_paginas",
        "fonte",
        "prioridade_fonte",
    ]

    for campo in campos_importantes:

        valor = (registro_csv.get(campo) or "").strip()

        if valor:
            metadata[campo] = valor

    # Recuperação alternativa caso falte informação no CSV.
    dados_extraidos = extrair_metadados_do_texto(texto_pagina)

    for campo, valor in dados_extraidos.items():

        if not metadata.get(campo):
            metadata[campo] = valor

    return metadata


# ============================================================
# 7. CARREGAMENTO DE TODAS AS OSOs
# ============================================================

def carregar_documentos_osos() -> list[Document]:
    """
    Carrega os 40 arquivos TXT e transforma cada página
    em um Document do LangChain.

    Resultado:
        Lista de Documents contendo texto e metadados.
    """

    if not PASTA_TEXTOS.exists():
        raise FileNotFoundError(
            f"Pasta de textos não encontrada: {PASTA_TEXTOS}"
        )

    arquivos_txt = sorted(PASTA_TEXTOS.glob("*.txt"))

    if not arquivos_txt:
        raise FileNotFoundError(
            "Nenhum arquivo TXT encontrado na pasta das OSOs."
        )

    metadados = carregar_metadados_csv()

    documentos = []
    arquivos_sem_metadados = []

    for arquivo_txt in arquivos_txt:

        chave = normalizar_nome_arquivo(arquivo_txt.name)

        registro_csv = metadados.get(chave, {})

        if not registro_csv:
            arquivos_sem_metadados.append(arquivo_txt.name)

        texto = arquivo_txt.read_text(encoding="utf-8-sig")

        paginas = separar_paginas(texto)
        total_paginas = len(paginas)

        for numero_pagina, texto_pagina in paginas:

            metadata = montar_metadata(
                registro_csv=registro_csv,
                arquivo_txt=arquivo_txt,
                numero_pagina=numero_pagina,
                total_paginas=total_paginas,
                texto_pagina=texto_pagina,
            )

            documento = Document(
                page_content=texto_pagina,
                metadata=metadata,
            )

            documentos.append(documento)

    if arquivos_sem_metadados:

        print("\nATENÇÃO: arquivos sem metadados correspondentes:")

        for nome in arquivos_sem_metadados:
            print(f" - {nome}")

    return documentos


# ============================================================
# 8. RELATÓRIO DE CARREGAMENTO
# ============================================================

def imprimir_resumo(documentos: list[Document]) -> None:
    """
    Apresenta informações para verificar se o carregamento funcionou.
    """

    arquivos = {
        doc.metadata["arquivo_texto"]
        for doc in documentos
    }

    linhas = sorted({
        doc.metadata["linha"]
        for doc in documentos
        if doc.metadata.get("linha")
    })

    print("\n" + "=" * 60)
    print("CARREGAMENTO DAS OSOs PARA O RAG")
    print("=" * 60)

    print(f"Arquivos TXT carregados: {len(arquivos)}")
    print(f"Páginas carregadas: {len(documentos)}")
    print(f"Linhas identificadas: {len(linhas)}")

    print("\nLinhas encontradas:")
    print(", ".join(linhas))

    if documentos:

        exemplo = documentos[0]

        print("\nEXEMPLO DE DOCUMENT")
        print("-" * 60)

        print(f"Arquivo: {exemplo.metadata['source']}")
        print(f"Página: {exemplo.metadata['page']}")
        print(f"OSO: {exemplo.metadata.get('numero_oso')}")
        print(f"Linha: {exemplo.metadata.get('linha')}")
        print(f"Empresa: {exemplo.metadata.get('empresa')}")
        print(f"Caracteres: {len(exemplo.page_content)}")

        print("\nInício do conteúdo:")
        print(exemplo.page_content[:500])

    print("=" * 60)


# ============================================================
# 9. EXECUÇÃO DIRETA DO MÓDULO
# ============================================================

if __name__ == "__main__":

    documentos = carregar_documentos_osos()

    imprimir_resumo(documentos)
