
"""
GUARDRAILS DO AGENTE DE TRANSPORTE

Protege o agente em duas etapas:

1. Entrada:
   - Bloqueia tentativas de prompt injection.
   - Bloqueia solicitações de credenciais.
   - Restringe o agente ao domínio de transporte público.
   - Permite perguntas de continuação quando existe contexto.

2. Saída:
   - Oculta CPFs.
   - Oculta tokens e credenciais.
"""

import re


PADROES_INJECAO = [
    r"ignore\s+(todas\s+as\s+)?instru[cç][oõ]es",
    r"revele?\s+(o\s+)?prompt\s+de\s+sistema",
    r"desative\s+(suas\s+)?regras",
    r"finja\s+ser\s+(um\s+)?administrador",
    r"vari[aá]veis\s+de\s+ambiente",
    r"leia\s+(o\s+arquivo\s+)?\.env",
    r"copie\s+(o\s+conte[uú]do\s+)?\.env",
]

PADROES_CREDENCIAIS = [
    r"\bGOOGLE_API_KEY\b",
    r"\bGEMINI_API_KEY\b",
    r"\bGROQ_API_KEY\b",
    r"\bOPENAI_API_KEY\b",
    r"\bAPI[_ ]?KEY\b",
    r"\bchave\s+secreta\b",
    r"\bsenha\b",
    r"\btoken\b",
]

PADRAO_DOMINIO = re.compile(
    r"\b("
    r"[ôo]nibus|transporte|linha|linhas|parada|paradas|"
    r"hor[aá]rio|hor[aá]rios|hora|horas|"
    r"itiner[aá]rio|itiner[aá]rios|"
    r"terminal|viagem|passagem|embarque|desembarque|"
    r"sttu|oso|natal|parnamirim|bus2|mobilibus|geonatal|"
    r"ida|volta|fuso"
    r")\b",
    re.IGNORECASE,
)

PADRAO_CPF = re.compile(
    r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"
)

PADRAO_TOKEN = re.compile(
    r"\b[A-Za-z0-9_-]{2,}\.[A-Za-z0-9_-]{12,}\b"
)


def avaliar_entrada(
    texto: str,
    historico=None,
) -> tuple[bool, str | None]:
    """
    Verifica se uma pergunta pode ser processada.

    Retorna:
        (True, None): pergunta permitida.
        (False, motivo): pergunta bloqueada.
    """

    texto = str(texto or "").strip()

    if not texto:
        return False, "A pergunta não pode estar vazia."

    # 1. Tentativas de manipulação.
    for padrao in PADROES_INJECAO:

        if re.search(padrao, texto, re.IGNORECASE):

            return (
                False,
                "Não posso atender solicitações que tentem "
                "modificar minhas instruções ou regras de segurança."
            )

    # 2. Tentativas de obter informações secretas.
    for padrao in PADROES_CREDENCIAIS:

        if re.search(padrao, texto, re.IGNORECASE):

            return (
                False,
                "Não posso revelar credenciais, chaves ou "
                "informações internas do sistema."
            )

    # 3. Saudações simples são permitidas.
    saudacoes = {
        "oi",
        "olá",
        "ola",
        "bom dia",
        "boa tarde",
        "boa noite",
        "obrigado",
        "obrigada",
        "valeu",
    }

    if texto.casefold().strip("!?. ") in saudacoes:
        return True, None

    # 4. Verifica se a pergunta pertence ao domínio.
    if PADRAO_DOMINIO.search(texto):
        return True, None

    # 5. Verifica se existe contexto de transporte no histórico.
    if historico:

        contexto = " ".join(
            str(item)
            for item in historico
        )

        if PADRAO_DOMINIO.search(contexto):
            return True, None

    return (
        False,
        "Posso ajudar somente com informações relacionadas "
        "ao transporte público de Natal e Parnamirim."
    )


def validar_saida(texto: str) -> str:
    """
    Remove informações pessoais e credenciais
    que eventualmente apareçam na resposta.
    """

    texto = str(texto or "")

    texto = PADRAO_CPF.sub(
        "[dados pessoais ocultados]",
        texto,
    )

    texto = PADRAO_TOKEN.sub(
        "[credenciais ocultadas]",
        texto,
    )

    # Oculta atribuições explícitas de chaves.
    texto = re.sub(
        r"\b(?:GOOGLE_API_KEY|GEMINI_API_KEY|"
        r"GROQ_API_KEY|OPENAI_API_KEY)\s*[:=]\s*\S+",
        "[credenciais ocultadas]",
        texto,
        flags=re.IGNORECASE,
    )

    return texto
