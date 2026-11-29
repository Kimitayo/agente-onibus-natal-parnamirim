
"""
GERENCIADOR DE SKILLS

Localiza, apresenta e carrega as instruções
das skills disponíveis para o agente.

Cada skill possui um arquivo SKILL.md com:
- name
- description
- instruções de execução
"""

from pathlib import Path

import yaml


RAIZ_PROJETO = Path(__file__).resolve().parents[1]

PASTA_SKILLS = RAIZ_PROJETO / "skills"


def carregar_catalogo() -> dict:
    """
    Lê o cabeçalho YAML de cada SKILL.md.

    Retorna um dicionário contendo nome, descrição e caminho.
    """

    catalogo = {}

    if not PASTA_SKILLS.exists():
        return catalogo

    for arquivo in sorted(
        PASTA_SKILLS.glob("*/SKILL.md")
    ):

        conteudo = arquivo.read_text(
            encoding="utf-8"
        )

        partes = conteudo.split("---", 2)

        if len(partes) < 3:
            continue

        metadados = yaml.safe_load(partes[1]) or {}

        nome = metadados.get("name")
        descricao = metadados.get("description")

        if not nome or not descricao:
            continue

        catalogo[nome] = {
            "name": nome,
            "description": descricao,
            "path": arquivo,
        }

    return catalogo


def carregar_skill(nome: str) -> str:
    """
    Carrega o corpo completo de uma skill.

    Apenas skills registradas no catálogo podem ser carregadas.
    """

    catalogo = carregar_catalogo()

    if nome not in catalogo:

        raise ValueError(
            f"Skill não encontrada: {nome}"
        )

    caminho = catalogo[nome]["path"]

    conteudo = caminho.read_text(
        encoding="utf-8"
    )

    partes = conteudo.split("---", 2)

    return partes[2].strip()
