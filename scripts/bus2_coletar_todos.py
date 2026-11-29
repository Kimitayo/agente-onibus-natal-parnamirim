"""
Coleta automatizada de horários e passagens do BUS2/Mobilibus.

O script usa o próprio navegador do BUS2 para que a plataforma crie a sessão
e aplique seus headers internos. Ele NÃO tenta reproduzir manualmente nem
contornar mecanismos de autenticação/verificação do site.

Quando o BUS2 retornar HTTP 401 ("verificação pendente"), a coleta pausa para
que a pessoa possa verificar a sessão no Edge. É feita no máximo uma nova
tentativa manualmente autorizada; se a verificação continuar pendente, a rota
é interrompida.

Quando o BUS2 retornar HTTP 429, o script respeita Retry-After (quando
fornecido) ou aguarda um intervalo de segurança antes de uma única nova
tentativa. Se o limite persistir, a rota é interrompida.

Fontes de descoberta das linhas:
- dados/oso/tratados/osos_metadados.csv
- CSVs em dados/historicos/ (somente para descobrir códigos de linha)

Para cada linha localizada no BUS2:
1. abre a página da linha e captura o timetable do dia;
2. percorre as direções disponíveis (Ida/Volta);
3. abre cada viagem pela própria interface do BUS2;
4. captura e descriptografa stoptimes;
5. salva respostas originais, JSONs tratados e CSVs consolidados.

Os horários são classificados conforme os campos retornados pelo BUS2.
realtime=False / SCHEDULED significa programação, não previsão ao vivo.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote, unquote, urlsplit, urlunsplit

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7
except ImportError as exc:
    raise SystemExit(
        "Dependência ausente: cryptography. Instale com "
        "'python -m pip install cryptography'."
    ) from exc

try:
    from playwright.async_api import (
        TimeoutError as PlaywrightTimeoutError,
        async_playwright,
    )
except ImportError as exc:
    raise SystemExit(
        "Dependência ausente: playwright. Instale com "
        "'python -m pip install playwright==1.51.0' e depois "
        "'python -m playwright install chromium'."
    ) from exc


RAIZ_PROJETO = Path(__file__).resolve().parents[1]
URL_BUS2 = "https://bus2.info/rn/natal"
ARQUIVO_METADADOS_OSO = (
    RAIZ_PROJETO / "dados" / "oso" / "tratados" / "osos_metadados.csv"
)
PASTA_HISTORICOS = RAIZ_PROJETO / "dados" / "historicos"


# ---------------------------------------------------------------------------
# 1. Descriptografia CryptoJS/OpenSSL já validada nas respostas enviadas
# ---------------------------------------------------------------------------

def senhas_da_data(data_ref: date) -> tuple[str, str]:
    """Reproduz as duas variantes de senha identificadas no JavaScript do BUS2."""
    ano = data_ref.year
    mes_utc = data_ref.month - 1
    dia_semana_utc = (data_ref.weekday() + 1) % 7

    senha_a = (
        f"4ALHGa@Nk<,{ano}X9WM0a^Y^zTg%Wc{dia_semana_utc}"
        f"}}QZ_*cm@9fq&t)6jis[31{mes_utc}%HKvpfZJfglbwD}}F{{4"
    )
    senha_b = (
        f"BZ=>I1[gK9jk{ano}IaiF.@0#kaQyYa+{dia_semana_utc}"
        f"WS^LV=f6Z]sb=[IIiEU{mes_utc}E>*BM>:[%[So-q@@("
    )
    return senha_a, senha_b


def descriptografar(texto: str, data_ref: date) -> tuple[Any, date, int]:
    """Descriptografa AES-256-CBC/PKCS7 no formato OpenSSL usado pelo CryptoJS."""
    dados = base64.b64decode(texto.strip(), validate=True)

    if not dados.startswith(b"Salted__") or len(dados) < 32:
        raise ValueError("Resposta sem o cabeçalho OpenSSL Salted__ esperado.")

    sal = dados[8:16]
    corpo = dados[16:]

    if len(corpo) % 16:
        raise ValueError("Tamanho do conteúdo criptografado inválido.")

    for deslocamento in (0, -1, 1):
        data_tentativa = data_ref + timedelta(days=deslocamento)

        for variante, senha in enumerate(senhas_da_data(data_tentativa), start=1):
            material = b""
            anterior = b""

            while len(material) < 48:
                anterior = hashlib.md5(
                    anterior + senha.encode("utf-8") + sal
                ).digest()
                material += anterior

            chave = material[:32]
            iv = material[32:48]

            decryptor = Cipher(
                algorithms.AES(chave),
                modes.CBC(iv),
            ).decryptor()

            bruto = decryptor.update(corpo) + decryptor.finalize()

            try:
                unpadder = PKCS7(128).unpadder()
                texto_json = (
                    unpadder.update(bruto) + unpadder.finalize()
                ).decode("utf-8")
                return json.loads(texto_json), data_tentativa, variante
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                continue

    raise ValueError(
        "Não foi possível descriptografar a resposta. "
        "Confira a data da requisição e se o Response foi capturado completo."
    )


def interpretar_resposta(raw: str, data_ref: date) -> tuple[Any, date | None, int | None]:
    """Aceita resposta criptografada ou JSON em texto puro."""
    texto = (raw or "").strip()

    if not texto:
        raise ValueError("A resposta do BUS2 veio vazia.")

    # Algumas respostas JSON podem envolver a string criptografada entre aspas.
    if texto.startswith('"') and texto.endswith('"'):
        try:
            texto = json.loads(texto)
        except json.JSONDecodeError:
            pass

    if isinstance(texto, str) and texto.startswith("U2FsdGVkX1"):
        return descriptografar(texto, data_ref)

    if isinstance(texto, str):
        return json.loads(texto), None, None

    return texto, None, None


# ---------------------------------------------------------------------------
# 2. Leitura dos códigos de linha já existentes no projeto
# ---------------------------------------------------------------------------

def normalizar_cabecalho(valor: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (valor or "").strip().lower()).strip("_")


def normalizar_codigo_linha(valor: Any) -> str | None:
    if valor is None:
        return None

    texto = str(valor).strip().upper()
    if not texto or texto in {"NAN", "NONE", "NULL"}:
        return None

    # Quando a célula traz "L-54 - nome da linha", mantém somente o código.
    if " - " in texto:
        texto = texto.split(" - ", 1)[0].strip()

    texto = re.sub(r"\s+", " ", texto)
    if not re.search(r"\d", texto):
        return None

    return texto


def ler_csv(caminho: Path) -> list[dict[str, str]]:
    """Lê CSV com delimitador automático e tolera BOM/acentos."""
    texto = caminho.read_text(encoding="utf-8-sig", errors="replace")
    amostra = texto[:8192]

    try:
        dialeto = csv.Sniffer().sniff(amostra, delimiters=",;\t|")
    except csv.Error:
        dialeto = csv.excel

    return list(csv.DictReader(texto.splitlines(), dialect=dialeto))


def codigos_em_csv(caminho: Path) -> set[str]:
    codigos: set[str] = set()
    try:
        linhas = ler_csv(caminho)
    except Exception:
        return codigos

    if not linhas:
        return codigos

    campos = {normalizar_cabecalho(c): c for c in linhas[0].keys() if c}
    candidatos = (
        "linha",
        "codigo_linha",
        "cod_linha",
        "numero_linha",
        "route_short_name",
        "short_name",
    )

    colunas = [campos[nome] for nome in candidatos if nome in campos]

    for registro in linhas:
        for coluna in colunas:
            codigo = normalizar_codigo_linha(registro.get(coluna))
            if codigo:
                codigos.add(codigo)

    return codigos


def carregar_codigos_linhas() -> tuple[list[str], list[str]]:
    """
    Usa OSO como fonte principal de descoberta.
    CSVs históricos entram apenas como complemento de códigos, nunca como
    fonte dos horários coletados.
    """
    codigos_oso: set[str] = set()
    codigos_historicos: set[str] = set()
    arquivos_lidos: list[str] = []

    if ARQUIVO_METADADOS_OSO.exists():
        codigos_oso = codigos_em_csv(ARQUIVO_METADADOS_OSO)
        arquivos_lidos.append(str(ARQUIVO_METADADOS_OSO))
    else:
        print(
            f"[AVISO] Não encontrei {ARQUIVO_METADADOS_OSO}. "
            "A descoberta dependerá de --linhas."
        )

    if PASTA_HISTORICOS.exists():
        for caminho in sorted(PASTA_HISTORICOS.rglob("*.csv")):
            encontrados = codigos_em_csv(caminho)
            if encontrados:
                codigos_historicos.update(encontrados)
                arquivos_lidos.append(str(caminho))

    # Se houver arquivo extra já criado pelo projeto, também o aproveita.
    arquivo_extra = RAIZ_PROJETO / "dados" / "bus2" / "linhas.txt"
    if arquivo_extra.exists():
        for linha in arquivo_extra.read_text(encoding="utf-8-sig").splitlines():
            codigo = normalizar_codigo_linha(linha)
            if codigo:
                codigos_historicos.add(codigo)
        arquivos_lidos.append(str(arquivo_extra))

    todos = sorted(codigos_oso | codigos_historicos)
    return todos, arquivos_lidos


# ---------------------------------------------------------------------------
# 3. Normalização e persistência dos dados
# ---------------------------------------------------------------------------

def horario(segundos: Any) -> str:
    """Converte segundos desde meia-noite em HH:MM:SS."""
    if segundos is None or segundos == "":
        return ""

    total = int(float(segundos))
    horas, resto = divmod(total, 3600)
    minutos, segundos_restantes = divmod(resto, 60)
    return f"{horas:02d}:{minutos:02d}:{segundos_restantes:02d}"


def como_bool(valor: Any) -> bool:
    if isinstance(valor, bool):
        return valor
    return str(valor).strip().lower() in {"true", "1", "sim", "yes"}


def slug(valor: str) -> str:
    texto = re.sub(r"[^A-Za-z0-9._-]+", "_", str(valor or "").strip())
    return texto.strip("_") or "sem_identificador"


def normalizar_stop_times(
    objeto: Any,
    data_ref: date,
    linha: str,
    route_id: str,
    direcao_id: str,
    direcao: str,
    trip_id: str,
) -> list[dict[str, Any]]:
    """Converte a resposta stoptimes em registros tabulares."""
    if not isinstance(objeto, list):
        raise ValueError(
            f"stoptimes deveria ser uma lista; veio {type(objeto).__name__}."
        )

    registros: list[dict[str, Any]] = []

    for item in objeto:
        if not isinstance(item, dict):
            continue

        stop = item.get("stop") or {}
        realtime = como_bool(item.get("realtime"))

        chegada_programada = item.get("scheduledArrival")
        saida_programada = item.get("scheduledDeparture")
        chegada_realtime = item.get("realtimeArrival")
        saida_realtime = item.get("realtimeDeparture")

        registros.append({
            "fonte": "BUS2",
            "data_referencia": data_ref.isoformat(),
            "linha": linha,
            "route_id": route_id,
            "trip_id": trip_id,
            "direcao_id": direcao_id,
            "direcao": direcao,
            "headsign": item.get("headsign", ""),
            "ordem": stop.get("index", ""),
            "id_parada": stop.get("id", ""),
            "nome_parada": stop.get("name", ""),
            "latitude": stop.get("lat", ""),
            "longitude": stop.get("lon", ""),
            "chegada_programada_segundos": chegada_programada,
            "chegada_programada": horario(chegada_programada),
            "saida_programada_segundos": saida_programada,
            "saida_programada": horario(saida_programada),
            "chegada_realtime_informada": horario(chegada_realtime),
            "saida_realtime_informada": horario(saida_realtime),
            "previsao_chegada": horario(chegada_realtime) if realtime else "",
            "previsao_saida": horario(saida_realtime) if realtime else "",
            "atraso_chegada_segundos": item.get("arrivalDelay", ""),
            "atraso_saida_segundos": item.get("departureDelay", ""),
            "estado_tempo_real": item.get("realtimeState", ""),
            "tem_tempo_real": realtime,
            "parada_cancelada": como_bool(item.get("cancelledStop")),
            "cancelada_efetivamente": como_bool(
                item.get("canceledEffectively")
            ),
            "quantidade_paradas_viagem": item.get("stopCount", ""),
        })

    return registros


def escrever_json(caminho: Path, conteudo: Any) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        json.dumps(conteudo, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def escrever_csv(caminho: Path, registros: list[dict[str, Any]]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)

    if not registros:
        caminho.write_text("", encoding="utf-8-sig")
        return

    campos: list[str] = []
    vistos: set[str] = set()
    for registro in registros:
        for campo in registro:
            if campo not in vistos:
                vistos.add(campo)
                campos.append(campo)

    with caminho.open("w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos)
        escritor.writeheader()
        escritor.writerows(registros)


def caminho_dados(data_ref: date) -> dict[str, Path]:
    data_slug = data_ref.isoformat()
    base = RAIZ_PROJETO / "dados" / "bus2"

    return {
        "originais_timetable": base / "originais" / "timetable" / data_slug,
        "originais_stoptimes": base / "originais" / "stoptimes" / data_slug,
        "tratados_timetable": base / "tratados" / "timetables" / data_slug,
        "tratados_viagens": base / "tratados" / "viagens" / data_slug,
        "tratados_consolidados": base / "tratados",
        "relatorios": base / "relatorios",
    }


def carregar_viagens_salvas(pasta: Path) -> list[dict[str, Any]]:
    """Reúne os JSONs individuais já coletados para montar os CSVs finais."""
    registros: list[dict[str, Any]] = []
    if not pasta.exists():
        return registros

    for caminho in sorted(pasta.rglob("*.json")):
        try:
            conteudo = json.loads(caminho.read_text(encoding="utf-8"))
            registros.extend(conteudo.get("registros_normalizados", []))
        except Exception as erro:
            print(f"[AVISO] Não consegui ler {caminho.name}: {erro}")

    return registros


# ---------------------------------------------------------------------------
# 4. Navegação no BUS2 usando a sessão criada pelo próprio site
# ---------------------------------------------------------------------------

def chave_codigo_linha(valor: Any) -> str:
    """Normaliza o código da linha, removendo espaços e pontuação.

    Exemplos:
    L-54 -> L54
    L 54 -> L54
    L54  -> L54
    """
    return re.sub(r"[^A-Z0-9]", "", str(valor or "").upper())


def corresponde_codigo(codigo: str, texto: str) -> bool:
    """Compara o código pesquisado com o resultado retornado pelo BUS2.

    Aceita variações de formatação como L-54, L 54 e L54, inclusive quando
    o código aparece depois de um prefixo textual, como 'Linha L-54'.
    Evita confundir L-54 com L-540.
    """
    chave = chave_codigo_linha(codigo)
    if not chave:
        return False

    separador = r"[\s._/–—-]*"
    codigo_flexivel = separador.join(re.escape(caractere) for caractere in chave)
    padrao = rf"(?<![A-Z0-9]){codigo_flexivel}(?![A-Z0-9])"

    return bool(re.search(padrao, str(texto or ""), re.IGNORECASE))


async def obter_input_bus2(page):
    seletores = [
        'input[placeholder*="Pesquise por linhas"]',
        'app-full-input-geocode input',
        'input[placeholder*="pontos de parada"]',
    ]

    for seletor in seletores:
        locator = page.locator(seletor)
        if await locator.count():
            return locator.first

    # A aplicação pode demorar para montar o componente depois de abrir a cidade.
    try:
        await page.wait_for_selector(
            'input[placeholder*="Pesquise por linhas"], app-full-input-geocode input',
            timeout=90_000,
        )
    except PlaywrightTimeoutError:
        raise RuntimeError(
            "O campo de busca do BUS2 não apareceu. Verifique se o site abriu "
            "e se a cidade Natal está selecionada no navegador."
        )

    for seletor in seletores:
        locator = page.locator(seletor)
        if await locator.count():
            return locator.first

    raise RuntimeError("Não encontrei o campo de pesquisa de linhas do BUS2.")


async def pesquisar_resultados_linha(page, codigo: str) -> list[dict[str, Any]]:
    """Pesquisa uma linha sem depender de uma única classe HTML do BUS2."""
    await page.goto(URL_BUS2, wait_until="domcontentloaded")
    campo = await obter_input_bus2(page)

    await campo.click()
    await campo.fill("")
    await campo.press_sequentially(codigo, delay=100)

    # Aguarda até 15 segundos por um texto visível que corresponda ao código,
    # sem depender de .geocode-item. Se não aparecer, continua para registrar
    # o diagnóstico da tela em vez de encerrar silenciosamente.
    try:
        await page.wait_for_function(
            r"""(codigo) => {
                const chave = String(codigo || "")
                    .toUpperCase().replace(/[^A-Z0-9]/g, "");
                if (!chave) return false;
                const partes = Array.from(chave).map((c) =>
                    c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
                );
                const flexivel = partes.join("[\\s._/–—-]*");
                const padrao = new RegExp(
                    "(^|[^A-Z0-9])" + flexivel + "($|[^A-Z0-9])", "i"
                );
                return Array.from(document.querySelectorAll("body *")).some((el) => {
                    const estilo = window.getComputedStyle(el);
                    const caixa = el.getBoundingClientRect();
                    const visivel = estilo.display !== "none" &&
                        estilo.visibility !== "hidden" && caixa.width > 0 && caixa.height > 0;
                    const temFilhosVisiveis = Array.from(el.children).some((filho) => {
                        const r = filho.getBoundingClientRect();
                        const e = window.getComputedStyle(filho);
                        return e.display !== "none" && e.visibility !== "hidden" &&
                            r.width > 0 && r.height > 0;
                    });
                    const texto = (el.innerText || el.textContent || "").trim();
                    return visivel && !temFilhosVisiveis && padrao.test(texto);
                });
            }""",
            arg=codigo,
            timeout=15_000,
        )
        await page.wait_for_timeout(700)
    except PlaywrightTimeoutError:
        print(
            f"[DIAGNÓSTICO] A página não exibiu um resultado textual "
            f"compatível com {codigo} em 15 segundos."
        )

    pasta_diagnostico = RAIZ_PROJETO / "dados" / "bus2" / "diagnostico"
    pasta_diagnostico.mkdir(parents=True, exist_ok=True)
    nome_diagnostico = slug(codigo)

    # Guarda a tela e o HTML real da busca para facilitar o diagnóstico.
    try:
        await page.screenshot(
            path=str(pasta_diagnostico / f"bus2_busca_{nome_diagnostico}.png"),
            full_page=True,
        )
        (pasta_diagnostico / f"bus2_busca_{nome_diagnostico}.html").write_text(
            await page.content(), encoding="utf-8"
        )
    except Exception as erro:
        print(f"[AVISO] Não consegui salvar o diagnóstico visual: {erro}")

    print(f"[DIAGNÓSTICO] Pesquisa realizada: {codigo}")

    # Tenta primeiro os seletores conhecidos e os elementos interativos comuns.
    seletores = [
        ".geocode-item",
        '[role="option"]',
        '[role="listitem"]',
        "a",
        "button",
        "li",
        '[class*="geocode"]',
        '[class*="result"]',
        '[class*="item"]',
    ]

    for seletor in seletores:
        locator = page.locator(seletor)
        quantidade = await locator.count()
        candidatos: list[dict[str, Any]] = []

        for indice in range(quantidade):
            item = locator.nth(indice)
            try:
                if not await item.is_visible():
                    continue
                texto = (await item.inner_text()).strip()
            except Exception:
                continue

            if texto and corresponde_codigo(codigo, texto):
                candidatos.append({
                    "tipo": "locator",
                    "seletor": seletor,
                    "indice": indice,
                    "texto": texto,
                })

        if candidatos:
            unicos: list[dict[str, Any]] = []
            vistos: set[str] = set()
            for candidato in candidatos:
                chave = re.sub(r"\s+", " ", candidato["texto"]).strip().casefold()
                if chave not in vistos:
                    vistos.add(chave)
                    unicos.append(candidato)

            print(f"[DIAGNÓSTICO] Seletor utilizado: {seletor}")
            for posicao, candidato in enumerate(unicos, start=1):
                print(f"[RESULTADO {posicao}] {candidato['texto']}")
            return unicos

    # Fallback: inspeciona os elementos visíveis, encontra o código e sobe
    # até o cartão/opção que provavelmente recebe o clique.
    candidatos_genericos = await page.evaluate(
        r"""(codigo) => {
            const chave = String(codigo || "")
                .toUpperCase().replace(/[^A-Z0-9]/g, "");
            if (!chave) return [];
            const caracteres = Array.from(chave).map((caractere) =>
                caractere.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
            );
            const codigoFlexivel = caracteres.join("[\\s._/–—-]*");
            const padrao = new RegExp(
                "(^|[^A-Z0-9])" + codigoFlexivel + "($|[^A-Z0-9])", "i"
            );

            const visivel = (el) => {
                const estilo = window.getComputedStyle(el);
                const caixa = el.getBoundingClientRect();
                return estilo.display !== "none" && estilo.visibility !== "hidden" &&
                    Number(estilo.opacity) !== 0 && caixa.width > 0 && caixa.height > 0;
            };
            const textoDe = (el) => (el.innerText || el.textContent || "")
                .replace(/\s+/g, " ").trim();

            const caminhoCss = (elemento) => {
                const partes = [];
                let atual = elemento;
                while (atual && atual.nodeType === 1 && atual !== document.body) {
                    let parte = atual.tagName.toLowerCase();
                    if (atual.id) {
                        parte += "#" + CSS.escape(atual.id);
                        partes.unshift(parte);
                        break;
                    }
                    const classes = Array.from(atual.classList || []).filter(Boolean).slice(0, 2);
                    if (classes.length) {
                        parte += "." + classes.map((c) => CSS.escape(c)).join(".");
                    }
                    const pai = atual.parentElement;
                    if (pai) {
                        const irmaos = Array.from(pai.children)
                            .filter((el) => el.tagName === atual.tagName);
                        if (irmaos.length > 1) {
                            parte += ":nth-of-type(" + (irmaos.indexOf(atual) + 1) + ")";
                        }
                    }
                    partes.unshift(parte);
                    atual = atual.parentElement;
                }
                return partes.join(" > ");
            };

            const elementos = Array.from(document.querySelectorAll("body *")).filter(visivel);
            const resultados = [];
            const caminhosVistos = new Set();

            for (const elemento of elementos) {
                const filhosVisiveis = Array.from(elemento.children).filter(visivel);
                if (filhosVisiveis.length > 0) continue;

                const textoFolha = textoDe(elemento);
                if (!padrao.test(textoFolha)) continue;

                let alvo = elemento;
                let escolhido = elemento;
                for (let nivel = 0; nivel < 6 && alvo && alvo !== document.body; nivel++) {
                    const classes = String(alvo.className || "").toLowerCase();
                    const interativo = alvo.matches(
                        'a, button, [role="button"], [role="option"], [onclick]'
                    );
                    const pareceResultado = /geocode|result|item|option|route|line|search/.test(classes);
                    const textoAlvo = textoDe(alvo);

                    if ((interativo || pareceResultado) && textoAlvo.length > 0 &&
                        textoAlvo.length <= 300 && padrao.test(textoAlvo)) {
                        escolhido = alvo;
                        break;
                    }
                    if (textoAlvo.length > 0 && textoAlvo.length <= 180 &&
                        padrao.test(textoAlvo)) {
                        escolhido = alvo;
                    }
                    alvo = alvo.parentElement;
                }

                const css = caminhoCss(escolhido);
                if (!css || caminhosVistos.has(css)) continue;
                caminhosVistos.add(css);
                resultados.push({
                    css,
                    texto: textoDe(escolhido),
                    tag: escolhido.tagName.toLowerCase(),
                    classe: String(escolhido.className || ""),
                    role: escolhido.getAttribute("role") || "",
                });
            }
            resultados.sort((a, b) => a.texto.length - b.texto.length);
            return resultados.slice(0, 20);
        }""",
        codigo,
    )

    encontrados: list[dict[str, Any]] = []
    for candidato in candidatos_genericos:
        texto = str(candidato.get("texto", "")).strip()
        if texto and corresponde_codigo(codigo, texto):
            encontrados.append({
                "tipo": "css",
                "seletor_css": candidato["css"],
                "texto": texto,
                "tag": candidato.get("tag", ""),
                "classe": candidato.get("classe", ""),
                "role": candidato.get("role", ""),
            })

    if encontrados:
        print("[DIAGNÓSTICO] Resultado encontrado pela inspeção genérica do HTML.")
        for posicao, candidato in enumerate(encontrados, start=1):
            print(
                f"[RESULTADO {posicao}] {candidato['texto']} "
                f"(tag={candidato['tag']}, classe={candidato['classe']}, "
                f"role={candidato['role']})"
            )
        return encontrados

    texto_pagina = await page.locator("body").inner_text()
    print("[DIAGNÓSTICO] Nenhum cartão reconhecido pelos seletores testados.")
    print("[DIAGNÓSTICO] Texto visível da página (até 5000 caracteres):")
    print(texto_pagina[:5000])
    print(f"[DIAGNÓSTICO] Captura e HTML salvos em: {pasta_diagnostico}")
    return []


async def clicar_resultado_linha(page, resultado: dict[str, Any]) -> None:
    """Clica no resultado usando o seletor que o identificou."""
    if resultado.get("tipo") == "css":
        locator = page.locator(resultado["seletor_css"])
    else:
        locator = page.locator(resultado["seletor"]).nth(resultado["indice"])

    await locator.scroll_into_view_if_needed()
    try:
        await locator.click(timeout=15_000)
    except Exception:
        # Fallback para componentes com clique delegado no DOM.
        await locator.evaluate("elemento => elemento.click()")


async def esperar_timetable(page, url: str, data_ref: date):
    """Abre a página da linha e captura a resposta timetable do BUS2."""
    data_api = data_ref.strftime("%d%m%Y")

    async with page.expect_response(
        lambda resposta: "/timetable/" in resposta.url.lower()
        and data_api in resposta.url,
        timeout=60_000,
    ) as resposta_info:
        await page.goto(url, wait_until="domcontentloaded")

    resposta = await resposta_info.value
    corpo = await resposta.text()
    return resposta, corpo


async def esperar_stoptimes(page, linha: str, trip_id: str):
    """Clica na viagem e captura a resposta stoptimes disparada pelo próprio site."""
    async with page.expect_response(
        lambda resposta: "/stoptimes/" in resposta.url.lower(),
        timeout=60_000,
    ) as resposta_info:
        seletor = f'.timetable tbody tr[id="{trip_id}"]'
        linha_tabela = page.locator(seletor)

        if await linha_tabela.count() == 0:
            raise RuntimeError(
                f"A viagem {trip_id} não está visível na tabela da linha {linha}."
            )

        await linha_tabela.click()

    resposta = await resposta_info.value
    corpo = await resposta.text()
    return resposta, corpo


def segundos_espera_429(resposta, padrao: float = 60.0) -> float:
    """
    Respeita Retry-After quando o servidor o envia.

    Sem esse cabeçalho, aguarda pelo menos 60 segundos. O limite de 5 minutos
    evita esperas absurdas causadas por um valor inesperado no cabeçalho.
    """
    try:
        valor = (resposta.headers or {}).get("retry-after", "")
        segundos = float(valor)
        return max(1.0, min(segundos, 300.0))
    except (TypeError, ValueError, AttributeError):
        return padrao


async def restaurar_tabela_linha(page, url_linha: str, direcao_id: str) -> None:
    """Retorna à página da linha e restaura a direção selecionada."""
    await page.goto(url_linha, wait_until="domcontentloaded")
    await page.wait_for_selector(
        ".timetable tbody tr[id]",
        timeout=60_000,
    )
    seletor_direcao = page.locator("select").first
    await seletor_direcao.select_option(direcao_id)
    await page.wait_for_timeout(300)


def url_com_data(url: str, data_ref: date) -> str:
    partes = urlsplit(url)
    return urlunsplit((
        partes.scheme,
        partes.netloc,
        partes.path.rstrip("/"),
        f"data={data_ref.strftime('%d%m%Y')}",
        "",
    ))


def extrair_route_id(url: str) -> str:
    partes = urlsplit(url)
    marcador = "/linha/"
    if marcador not in partes.path:
        return partes.path.strip("/")
    return unquote(partes.path.split(marcador, 1)[1].split("/", 1)[0])


def registrar_falha(
    falhas: list[dict[str, Any]],
    *,
    linha: str,
    etapa: str,
    url: str = "",
    status: int | None = None,
    detalhe: str = "",
    headers: dict[str, str] | None = None,
) -> None:
    nomes_headers = sorted((headers or {}).keys())
    falhas.append({
        "linha": linha,
        "etapa": etapa,
        "url": url,
        "status_http": status,
        "detalhe": detalhe,
        "nomes_headers_requisicao": nomes_headers,
        "x_rid_enviado": any(k.lower() == "x-rid" for k in nomes_headers),
        # Não gravamos cookies nem valores de tokens/sessão.
    })


async def processar_rota(
    page,
    *,
    codigo: str,
    rotulo_resultado: str,
    route_url: str,
    data_ref: date,
    pausa: float,
    caminhos: dict[str, Path],
    catalogo: list[dict[str, Any]],
    viagens_processadas: set[str],
    falhas: list[dict[str, Any]],
) -> dict[str, Any]:
    """Coleta timetable e stoptimes de todas as viagens de uma rota."""
    route_id = extrair_route_id(route_url)
    route_slug = slug(codigo + "_" + route_id)
    url_linha = url_com_data(route_url, data_ref)

    print(f"\n[Linha {codigo}] {rotulo_resultado}")
    print(f"  route_id: {route_id}")

    try:
        resposta_timetable, raw_timetable = await esperar_timetable(
            page, url_linha, data_ref
        )
    except PlaywrightTimeoutError:
        registrar_falha(
            falhas,
            linha=codigo,
            etapa="timetable",
            url=url_linha,
            detalhe="Timeout aguardando a resposta timetable.",
        )
        print("  [FALHA] Não chegou resposta timetable.")
        return {"linha": codigo, "route_id": route_id, "viagens": 0, "status": "TIMEOUT"}

    if resposta_timetable.status != 200:
        headers = await resposta_timetable.request.all_headers()
        detalhe = (await resposta_timetable.text())[:1000]
        registrar_falha(
            falhas,
            linha=codigo,
            etapa="timetable",
            url=resposta_timetable.url,
            status=resposta_timetable.status,
            detalhe=detalhe,
            headers=headers,
        )
        print(
            f"  [FALHA] timetable HTTP {resposta_timetable.status}. "
            "Veja o relatório de falhas."
        )
        return {
            "linha": codigo,
            "route_id": route_id,
            "viagens": 0,
            "status": f"HTTP_{resposta_timetable.status}",
        }

    pasta_raw = caminhos["originais_timetable"] / route_slug
    pasta_json = caminhos["tratados_timetable"] / route_slug
    pasta_raw.mkdir(parents=True, exist_ok=True)
    pasta_json.mkdir(parents=True, exist_ok=True)

    (pasta_raw / "response.txt").write_text(raw_timetable, encoding="utf-8")

    timetable_obj = None
    data_chave = None
    variante = None

    try:
        timetable_obj, data_chave, variante = interpretar_resposta(
            raw_timetable, data_ref
        )
        escrever_json(pasta_json / "timetable.json", timetable_obj)
    except Exception as erro:
        print(f"  [AVISO] Não consegui decodificar timetable: {erro}")
        # A tabela visual ainda pode ser lida; não interrompe a coleta.

    route_info = {}
    if isinstance(timetable_obj, dict):
        route_info = timetable_obj.get("route") or {}

    # O HTML do BUS2 é alimentado pelo objeto timetable e contém uma linha <tr>
    # cujo atributo id é o tripId. Assim não precisamos adivinhar o formato
    # interno dos identificadores.
    try:
        seletor_direcao = page.locator("select").first
        opcoes = await seletor_direcao.locator("option").evaluate_all(
            "(els) => els.map(e => ({value: e.value, label: (e.textContent || '').trim()}))"
        )
    except Exception:
        opcoes = []

    if not opcoes:
        registrar_falha(
            falhas,
            linha=codigo,
            etapa="leitura_direcoes",
            url=page.url,
            detalhe="Não encontrei o seletor de direção Ida/Volta.",
        )
        return {
            "linha": codigo,
            "route_id": route_id,
            "viagens": 0,
            "status": "SEM_SELETOR_DIRECAO",
        }

    total_viagens_rota = 0
    total_viagens_encontradas = 0
    rota_com_falha = False
    interromper_rota = False
    direcoes_processadas = []

    for opcao in opcoes:
        direcao_id = str(opcao["value"])
        direcao_label = opcao["label"] or (
            "Ida" if direcao_id == "0" else "Volta"
        )

        try:
            await seletor_direcao.select_option(direcao_id)
            await page.wait_for_timeout(250)
        except Exception as erro:
            registrar_falha(
                falhas,
                linha=codigo,
                etapa="selecionar_direcao",
                url=page.url,
                detalhe=f"{direcao_label}: {erro}",
            )
            continue

        seletor_linhas = page.locator(".timetable tbody tr[id]")
        try:
            await page.wait_for_selector(
                ".timetable tbody tr[id]",
                timeout=10_000,
            )
        except PlaywrightTimeoutError:
            # Pode ser um sentido sem partidas na data escolhida.
            direcoes_processadas.append({
                "id": direcao_id,
                "nome": direcao_label,
                "viagens": 0,
            })
            continue

        trip_ids = await seletor_linhas.evaluate_all(
            "(els) => els.map(el => el.id).filter(Boolean)"
        )
        trip_ids = list(dict.fromkeys(trip_ids))
        total_viagens_encontradas += len(trip_ids)

        print(f"  {direcao_label}: {len(trip_ids)} viagens")
        viagens_direcao = 0

        for posicao, trip_id in enumerate(trip_ids, start=1):
            chave_processada = f"{data_ref.isoformat()}|{route_slug}|{trip_id}"
            pasta_viagem = (
                caminhos["tratados_viagens"]
                / route_slug
            )
            pasta_viagem.mkdir(parents=True, exist_ok=True)
            arquivo_viagem = pasta_viagem / f"{slug(trip_id)}.json"

            if chave_processada in viagens_processadas or arquivo_viagem.exists():
                viagens_processadas.add(chave_processada)
                continue

            # Antes do clique, guarda o destino exibido na tabela para auditoria.
            headsign_tabela = ""
            horario_tabela = ""
            try:
                linha_tabela = page.locator(
                    f'.timetable tbody tr[id="{trip_id}"]'
                )
                destino = linha_tabela.locator(".trip-destination")
                if await destino.count():
                    headsign_tabela = (
                        await destino.inner_text()
                    ).splitlines()[0].strip()
                celulas = linha_tabela.locator("td")
                if await celulas.count():
                    horario_tabela = (await celulas.nth(0).inner_text()).strip()
            except Exception:
                pass

            try:
                resposta_stop, raw_stop = await esperar_stoptimes(
                    page, codigo, trip_id
                )
            except PlaywrightTimeoutError:
                rota_com_falha = True
                registrar_falha(
                    falhas,
                    linha=codigo,
                    etapa="stoptimes",
                    url=page.url,
                    detalhe=f"Timeout na viagem {trip_id}.",
                )
                print(f"    [{posicao}/{len(trip_ids)}] {trip_id}: TIMEOUT")
                try:
                    await restaurar_tabela_linha(page, url_linha, direcao_id)
                except Exception as erro:
                    registrar_falha(
                        falhas,
                        linha=codigo,
                        etapa="recuperar_tabela",
                        url=page.url,
                        detalhe=f"Não foi possível retomar a tabela após timeout: {erro}",
                    )
                    interromper_rota = True
                    break
                continue

            if resposta_stop.status != 200:
                status_inicial = resposta_stop.status
                headers = await resposta_stop.request.all_headers()
                detalhe = (await resposta_stop.text())[:1000]
                registrar_falha(
                    falhas,
                    linha=codigo,
                    etapa="stoptimes",
                    url=resposta_stop.url,
                    status=status_inicial,
                    detalhe=f"trip_id={trip_id}; {detalhe}",
                    headers=headers,
                )
                print(
                    f"    [{posicao}/{len(trip_ids)}] {trip_id}: "
                    f"HTTP {status_inicial}"
                )

                # HTTP 401: não tenta contornar a verificação. Mantém o Edge
                # aberto para a pessoa verificar/resolver a sessão no próprio site.
                if status_inicial == 401:
                    print(
                        "\n[VERIFICAÇÃO NECESSÁRIA] O BUS2 respondeu "
                        "'verificação pendente'."
                    )
                    print(
                        "Confira a janela do Microsoft Edge. Se o site apresentar "
                        "uma verificação, conclua-a manualmente."
                    )
                    await asyncio.to_thread(
                        input,
                        "Depois de conferir a sessão no Edge, pressione ENTER "
                        "para tentar esta viagem mais uma vez (ou Ctrl+C para parar): "
                    )

                # HTTP 429: respeita o Retry-After ou aplica espera de segurança.
                elif status_inicial == 429:
                    espera = segundos_espera_429(resposta_stop)
                    print(
                        f"[LIMITE DE REQUISIÇÕES] Aguardando {espera:.0f} "
                        "segundos antes de uma única nova tentativa."
                    )
                    await asyncio.sleep(espera)

                # Para os erros de autenticação/limite, só uma nova tentativa
                # depois da ação humana ou do intervalo de espera.
                if status_inicial in (401, 429):
                    try:
                        await restaurar_tabela_linha(
                            page, url_linha, direcao_id
                        )
                        resposta_stop, raw_stop = await esperar_stoptimes(
                            page, codigo, trip_id
                        )
                    except Exception as erro:
                        rota_com_falha = True
                        registrar_falha(
                            falhas,
                            linha=codigo,
                            etapa="nova_tentativa_stoptimes",
                            url=page.url,
                            detalhe=(
                                f"Não foi possível repetir a viagem {trip_id}: "
                                f"{type(erro).__name__}: {erro}"
                            ),
                        )
                        print(
                            f"    [INTERRUPÇÃO] Não foi possível repetir "
                            f"{trip_id}: {erro}"
                        )
                        interromper_rota = True
                        break

                    if resposta_stop.status != 200:
                        rota_com_falha = True
                        headers = await resposta_stop.request.all_headers()
                        detalhe = (await resposta_stop.text())[:1000]
                        registrar_falha(
                            falhas,
                            linha=codigo,
                            etapa="stoptimes_nova_tentativa",
                            url=resposta_stop.url,
                            status=resposta_stop.status,
                            detalhe=f"trip_id={trip_id}; {detalhe}",
                            headers=headers,
                        )
                        print(
                            f"    [INTERRUPÇÃO] Nova tentativa de {trip_id} "
                            f"retornou HTTP {resposta_stop.status}. "
                            "A rota será pausada para não insistir no servidor."
                        )
                        interromper_rota = True
                        break

                    print(
                        f"    [RECUPERADO] {trip_id}: nova tentativa retornou HTTP 200."
                    )

                else:
                    # Outros erros HTTP não são repetidos automaticamente.
                    rota_com_falha = True
                    try:
                        await restaurar_tabela_linha(
                            page, url_linha, direcao_id
                        )
                    except Exception as erro:
                        registrar_falha(
                            falhas,
                            linha=codigo,
                            etapa="recuperar_tabela",
                            url=page.url,
                            detalhe=f"Falha ao voltar à tabela: {erro}",
                        )
                        interromper_rota = True
                        break
                    continue

            try:
                stop_obj, stop_data_chave, stop_variante = interpretar_resposta(
                    raw_stop, data_ref
                )
                registros = normalizar_stop_times(
                    stop_obj,
                    data_ref,
                    codigo,
                    route_id,
                    direcao_id,
                    direcao_label,
                    trip_id,
                )

                (caminhos["originais_stoptimes"] / route_slug).mkdir(
                    parents=True, exist_ok=True
                )
                arquivo_raw = (
                    caminhos["originais_stoptimes"]
                    / route_slug
                    / f"{slug(trip_id)}.txt"
                )
                arquivo_raw.write_text(raw_stop, encoding="utf-8")

                meta_viagem = {
                    "fonte": "BUS2",
                    "data_referencia": data_ref.isoformat(),
                    "linha": codigo,
                    "route_id": route_id,
                    "route_url": route_url,
                    "direcao_id": direcao_id,
                    "direcao": direcao_label,
                    "trip_id": trip_id,
                    "headsign_tabela": headsign_tabela,
                    "horario_exibido_tabela": horario_tabela,
                    "data_usada_na_chave": (
                        stop_data_chave.isoformat() if stop_data_chave else None
                    ),
                    "variante_senha": stop_variante,
                    "total_registros": len(registros),
                    "total_paradas_distintas": len({
                        r["id_parada"] for r in registros if r["id_parada"]
                    }),
                    "total_com_tempo_real": sum(
                        1 for r in registros if r["tem_tempo_real"]
                    ),
                    "url_requisicao": resposta_stop.url,
                    "extraido_em_utc": datetime.now(timezone.utc).isoformat(),
                    "stop_times": stop_obj,
                    "registros_normalizados": registros,
                }
                escrever_json(arquivo_viagem, meta_viagem)

                total_viagens_rota += 1
                viagens_direcao += 1
                viagens_processadas.add(chave_processada)

                com_tempo_real = meta_viagem["total_com_tempo_real"]
                print(
                    f"    [{posicao}/{len(trip_ids)}] {trip_id}: "
                    f"{len(registros)} passagens; realtime={com_tempo_real}"
                )

            except Exception as erro:
                rota_com_falha = True
                registrar_falha(
                    falhas,
                    linha=codigo,
                    etapa="descriptografar_normalizar",
                    url=resposta_stop.url,
                    status=resposta_stop.status,
                    detalhe=f"trip_id={trip_id}; {type(erro).__name__}: {erro}",
                )
                print(f"    [{posicao}/{len(trip_ids)}] {trip_id}: ERRO {erro}")

            # A navegação de volta preserva a sessão e retorna à tabela da linha.
            try:
                await page.go_back(wait_until="domcontentloaded", timeout=60_000)
                await page.wait_for_selector(
                    ".timetable tbody tr[id]",
                    timeout=60_000,
                )
            except Exception as erro_volta:
                try:
                    await restaurar_tabela_linha(page, url_linha, direcao_id)
                except Exception as erro_recuperacao:
                    rota_com_falha = True
                    registrar_falha(
                        falhas,
                        linha=codigo,
                        etapa="retornar_tabela",
                        url=page.url,
                        detalhe=(
                            f"Falha ao voltar ({erro_volta}); "
                            f"falha ao recuperar a tabela ({erro_recuperacao})."
                        ),
                    )
                    interromper_rota = True
                    break

            seletor_direcao = page.locator("select").first
            try:
                await seletor_direcao.select_option(direcao_id)
                await page.wait_for_timeout(150)
            except Exception:
                pass

            if pausa > 0:
                await asyncio.sleep(pausa)

        direcoes_processadas.append({
            "id": direcao_id,
            "nome": direcao_label,
            "viagens": viagens_direcao,
            "viagens_encontradas": len(trip_ids),
        })

        if interromper_rota:
            print(
                "  [PAUSADA] A rota foi interrompida após falha de "
                "autorização, limite de requisições ou recuperação da página."
            )
            break

    item_catalogo = {
        "linha": codigo,
        "route_id": route_id,
        "route_url": route_url,
        "descricao_bus2": rotulo_resultado,
        "empresa": route_info.get("agency"),
        "tarifa": route_info.get("fare"),
        "direcoes": direcoes_processadas,
        "total_viagens_encontradas": total_viagens_encontradas,
        "total_viagens_coletadas_nesta_execucao": total_viagens_rota,
        "status_coleta": "PARCIAL" if rota_com_falha or interromper_rota else "OK",
        "data_referencia": data_ref.isoformat(),
        "timetable_data_usada_na_chave": (
            data_chave.isoformat() if data_chave else None
        ),
        "timetable_variante_senha": variante,
    }
    catalogo.append(item_catalogo)

    if interromper_rota:
        status_rota = "PAUSADA"
    elif rota_com_falha:
        status_rota = "PARCIAL"
    else:
        status_rota = "OK"

    print(
        f"  [{status_rota}] Viagens novas coletadas: {total_viagens_rota} "
        f"de {total_viagens_encontradas} encontradas"
    )
    return {
        "linha": codigo,
        "route_id": route_id,
        "viagens": total_viagens_rota,
        "status": status_rota,
    }


# ---------------------------------------------------------------------------
# 5. Execução geral e consolidação
# ---------------------------------------------------------------------------

async def executar(args) -> None:
    data_ref = date.fromisoformat(args.data) if args.data else date.today()
    data_api = data_ref.strftime("%d%m%Y")
    caminhos = caminho_dados(data_ref)

    for pasta in caminhos.values():
        pasta.mkdir(parents=True, exist_ok=True)

    codigos, arquivos_origem = carregar_codigos_linhas()

    if args.linhas:
        extras = [
            normalizar_codigo_linha(x)
            for x in re.split(r"[,;]", args.linhas)
        ]
        codigos = sorted(set(codigos) | {x for x in extras if x})

    if args.linha:
        alvo = chave_codigo_linha(args.linha)
        codigos = [
            x for x in codigos
            if chave_codigo_linha(x) == alvo
        ]

    if not codigos:
        raise SystemExit(
            "Nenhum código de linha encontrado. Verifique "
            "dados/oso/tratados/osos_metadados.csv ou use --linhas L-54,L-56."
        )

    print("=" * 68)
    print("COLETA AUTOMÁTICA BUS2 / MOBILIBUS")
    print("=" * 68)
    print(f"Data de referência: {data_ref.isoformat()} ({data_api})")
    print(f"Códigos de linha encontrados: {len(codigos)}")
    print(", ".join(codigos))
    print("Fontes usadas para descobrir códigos:")
    for arquivo in arquivos_origem:
        print(f" - {arquivo}")
    print(
        "\nOs horários serão coletados do BUS2. "
        "Os CSVs históricos servem somente para descobrir códigos de linha."
    )

    catalogo: list[dict[str, Any]] = []
    falhas: list[dict[str, Any]] = []
    resultados_linhas: list[dict[str, Any]] = []
    viagens_processadas: set[str] = set()
    route_urls_vistas: set[str] = set()
    parar_coleta = False

    async with async_playwright() as p:
        navegador = None

        # Tenta usar o Microsoft Edge instalado, que é o navegador utilizado
        # na investigação. Se não estiver disponível, usa Chromium do Playwright.
        try:
            navegador = await p.chromium.launch(
                channel="msedge",
                headless=args.headless,
            )
            print("\nNavegador: Microsoft Edge")
        except Exception:
            navegador = await p.chromium.launch(headless=args.headless)
            print("\nNavegador: Chromium")

        contexto = await navegador.new_context(
            locale="pt-BR",
            timezone_id="America/Fortaleza",
            viewport={"width": 1440, "height": 950},
        )
        page = await contexto.new_page()
        page.set_default_timeout(25_000)
        page.set_default_navigation_timeout(60_000)

        try:
            await page.goto(URL_BUS2, wait_until="domcontentloaded")
            print("\nAbrindo BUS2 e aguardando a busca de linhas...")
            await obter_input_bus2(page)
            print("Busca do BUS2 pronta. A sessão será administrada pelo próprio site.")

            for numero, codigo in enumerate(codigos, start=1):
                print(f"\n{'-' * 68}")
                print(f"[{numero}/{len(codigos)}] Procurando linha {codigo}")

                try:
                    encontrados = await pesquisar_resultados_linha(page, codigo)
                except Exception as erro:
                    registrar_falha(
                        falhas,
                        linha=codigo,
                        etapa="geocode",
                        detalhe=f"{type(erro).__name__}: {erro}",
                    )
                    print(f"  [FALHA] Busca da linha: {erro}")
                    resultados_linhas.append({
                        "linha": codigo,
                        "route_id": "",
                        "viagens": 0,
                        "status": "ERRO_GEOCODE",
                    })
                    continue

                if not encontrados:
                    print("  [NÃO IDENTIFICADA] Não consegui associar o resultado visível a um elemento clicável. Consulte dados/bus2/diagnostico.")
                    resultados_linhas.append({
                        "linha": codigo,
                        "route_id": "",
                        "viagens": 0,
                        "status": "NAO_LOCALIZADA",
                    })
                    continue

                print(f"  Resultados compatíveis: {len(encontrados)}")

                for resultado_encontrado in encontrados:
                    try:
                        rotulo = resultado_encontrado["texto"]

                        # Refaz a pesquisa porque cada seleção navega para a linha.
                        resultados_atuais = await pesquisar_resultados_linha(
                            page, codigo
                        )
                        if not resultados_atuais:
                            raise RuntimeError(
                                f"O resultado de {codigo} desapareceu ao refazer a pesquisa."
                            )

                        chave_rotulo = re.sub(r"\s+", " ", rotulo).strip().casefold()
                        resultado_atual = next(
                            (
                                item for item in resultados_atuais
                                if re.sub(r"\s+", " ", item["texto"])
                                .strip().casefold() == chave_rotulo
                            ),
                            resultados_atuais[0],
                        )

                        print(
                            f"  [CLIQUE] Selecionando resultado: "
                            f"{resultado_atual['texto']}"
                        )
                        await clicar_resultado_linha(page, resultado_atual)

                        # Aguarda a navegação da interface para a página da linha.
                        # A resposta timetable com a data escolhida será capturada
                        # logo depois, em processar_rota().
                        await page.wait_for_url(
                            re.compile(r".*/linha/.*"),
                            timeout=30_000,
                        )

                        partes_url = urlsplit(page.url)
                        route_url = urlunsplit((
                            partes_url.scheme,
                            partes_url.netloc,
                            partes_url.path,
                            "",
                            "",
                        ))

                        if route_url in route_urls_vistas:
                            print("  [IGNORADA] Esta rota já foi coletada por outro código.")
                            continue
                        route_urls_vistas.add(route_url)

                        # processar_rota recarrega a página com a data explícita,
                        # captura a resposta timetable e coleta Ida/Volta.
                        # Registra a linha assim que ela foi encontrada e aberta.
                        # Assim, uma coleta parcial não aparece como "linha não localizada".
                        registro_linha = {
                            "linha": codigo,
                            "route_id": extrair_route_id(route_url),
                            "viagens": 0,
                            "status": "LOCALIZADA",
                        }
                        resultados_linhas.append(registro_linha)

                        try:
                            resultado = await processar_rota(
                                page,
                                codigo=codigo,
                                rotulo_resultado=rotulo,
                                route_url=route_url,
                                data_ref=data_ref,
                                pausa=args.pausa,
                                caminhos=caminhos,
                                catalogo=catalogo,
                                viagens_processadas=viagens_processadas,
                                falhas=falhas,
                            )
                            registro_linha.update(resultado)
                            if resultado.get("status") == "PAUSADA":
                                parar_coleta = True
                        except PlaywrightTimeoutError:
                            registrar_falha(
                                falhas,
                                linha=codigo,
                                etapa="processar_rota",
                                url=page.url,
                                detalhe=(
                                    "Timeout durante a coleta da linha; "
                                    "a linha foi localizada, mas a coleta ficou parcial."
                                ),
                            )
                            registro_linha["status"] = "TIMEOUT_PARCIAL"
                            print(
                                "  [FALHA PARCIAL] Timeout durante a coleta. "
                                "A linha foi localizada."
                            )
                        except Exception as erro:
                            registrar_falha(
                                falhas,
                                linha=codigo,
                                etapa="processar_rota",
                                url=page.url,
                                detalhe=f"{type(erro).__name__}: {erro}",
                            )
                            registro_linha["status"] = "ERRO_PARCIAL"
                            print(
                                f"  [FALHA PARCIAL] {type(erro).__name__}: {erro}"
                            )

                    except PlaywrightTimeoutError:
                        registrar_falha(
                            falhas,
                            linha=codigo,
                            etapa="abrir_rota",
                            url=page.url,
                            detalhe="Timeout antes de confirmar a abertura da página da linha.",
                        )
                        print("  [FALHA] Timeout ao abrir a rota.")
                    except Exception as erro:
                        registrar_falha(
                            falhas,
                            linha=codigo,
                            etapa="abrir_rota",
                            url=page.url,
                            detalhe=f"{type(erro).__name__}: {erro}",
                        )
                        print(f"  [FALHA] {type(erro).__name__}: {erro}")

                if parar_coleta:
                    print(
                        "\n[COLETA PAUSADA] O BUS2 manteve uma resposta de "
                        "verificação/limite. As próximas linhas não serão "
                        "consultadas nesta execução."
                    )
                    break

                # Próxima linha sempre começa novamente na página inicial.
                await page.goto(URL_BUS2, wait_until="domcontentloaded")
                await obter_input_bus2(page)

        finally:
            await contexto.close()
            await navegador.close()

    # Consolidação dos arquivos JSON individuais de cada viagem.
    registros = carregar_viagens_salvas(caminhos["tratados_viagens"])

    arquivo_horarios = (
        caminhos["tratados_consolidados"]
        / f"bus2_horarios_{data_ref.isoformat()}.csv"
    )
    arquivo_viagens = (
        caminhos["tratados_consolidados"]
        / f"bus2_viagens_{data_ref.isoformat()}.csv"
    )
    arquivo_paradas = (
        caminhos["tratados_consolidados"]
        / f"bus2_paradas_{data_ref.isoformat()}.csv"
    )

    escrever_csv(arquivo_horarios, registros)

    viagens_csv: list[dict[str, Any]] = []
    paradas_dict: dict[str, dict[str, Any]] = {}

    for caminho in sorted(caminhos["tratados_viagens"].rglob("*.json")):
        try:
            conteudo = json.loads(caminho.read_text(encoding="utf-8"))
            stop_times = conteudo.get("stop_times", [])
            primeiro = stop_times[0] if stop_times else {}
            stop_primeiro = (primeiro.get("stop") or {}) if isinstance(primeiro, dict) else {}

            viagens_csv.append({
                "fonte": "BUS2",
                "data_referencia": conteudo.get("data_referencia"),
                "linha": conteudo.get("linha"),
                "route_id": conteudo.get("route_id"),
                "trip_id": conteudo.get("trip_id"),
                "direcao_id": conteudo.get("direcao_id"),
                "direcao": conteudo.get("direcao"),
                "headsign": (
                    primeiro.get("headsign", "")
                    if isinstance(primeiro, dict)
                    else ""
                ),
                "primeira_parada": stop_primeiro.get("name", ""),
                "primeira_saida_programada": horario(
                    primeiro.get("scheduledDeparture")
                ) if isinstance(primeiro, dict) else "",
                "total_registros": conteudo.get("total_registros", 0),
                "total_paradas_distintas": conteudo.get(
                    "total_paradas_distintas", 0
                ),
                "total_com_tempo_real": conteudo.get("total_com_tempo_real", 0),
            })

            for registro in conteudo.get("registros_normalizados", []):
                stop_id = registro.get("id_parada")
                if not stop_id:
                    continue
                paradas_dict[stop_id] = {
                    "fonte": "BUS2",
                    "id_parada": stop_id,
                    "nome": registro.get("nome_parada"),
                    "latitude": registro.get("latitude"),
                    "longitude": registro.get("longitude"),
                    "data_referencia": registro.get("data_referencia"),
                }
        except Exception as erro:
            print(f"[AVISO] Falha ao consolidar {caminho.name}: {erro}")

    escrever_csv(arquivo_viagens, viagens_csv)
    escrever_csv(arquivo_paradas, list(paradas_dict.values()))

    arquivo_catalogo = (
        caminhos["tratados_consolidados"]
        / f"bus2_catalogo_linhas_{data_ref.isoformat()}.json"
    )
    arquivo_relatorio = (
        caminhos["relatorios"]
        / f"relatorio_coleta_bus2_{data_ref.isoformat()}.json"
    )
    arquivo_falhas = (
        caminhos["relatorios"]
        / f"falhas_coleta_bus2_{data_ref.isoformat()}.json"
    )

    escrever_json(arquivo_catalogo, catalogo)
    escrever_json(arquivo_falhas, falhas)

    estados = sorted({
        str(r.get("estado_tempo_real"))
        for r in registros
        if r.get("estado_tempo_real")
    })
    total_realtime = sum(1 for r in registros if r.get("tem_tempo_real"))

    relatorio = {
        "fonte": "BUS2/Mobilibus",
        "data_referencia": data_ref.isoformat(),
        "cidade_api_confirmada": "rn/natal",
        "linhas_candidatas": len(codigos),
        "linhas_com_resultado": len({
            (x.get("linha"), x.get("route_id"))
            for x in resultados_linhas
            if x.get("route_id")
        }),
        "linhas_com_coleta_parcial": len([
            x for x in resultados_linhas
            if str(x.get("status", "")).startswith(
                ("PARCIAL", "TIMEOUT", "ERRO")
            )
        ]),
        "linhas_nao_localizadas": [
            x["linha"] for x in resultados_linhas
            if x.get("status") == "NAO_LOCALIZADA"
        ],
        "total_viagens_com_dados_salvos": len(viagens_csv),
        "total_registros_de_passagem": len(registros),
        "total_paradas_distintas": len(paradas_dict),
        "registros_com_tempo_real": total_realtime,
        "estados_tempo_real": estados,
        "falhas": len(falhas),
        "arquivos": {
            "catalogo": str(arquivo_catalogo),
            "horarios": str(arquivo_horarios),
            "viagens": str(arquivo_viagens),
            "paradas": str(arquivo_paradas),
            "falhas": str(arquivo_falhas),
        },
        "observacao": (
            "SCHEDULED/realtime=False representa programação. "
            "Somente registros com realtime=True são classificados como "
            "previsão/tempo real."
        ),
    }
    escrever_json(arquivo_relatorio, relatorio)

    print("\n" + "=" * 68)
    print("RESUMO DA COLETA BUS2")
    print("=" * 68)
    print(f"Data: {data_ref.isoformat()}")
    print(f"Linhas candidatas: {len(codigos)}")
    print(f"Linhas localizadas: {relatorio['linhas_com_resultado']}")
    print(f"Viagens com dados salvos: {len(viagens_csv)}")
    print(f"Passagens coletadas: {len(registros)}")
    print(f"Paradas distintas: {len(paradas_dict)}")
    print(f"Registros marcados em tempo real: {total_realtime}")
    print(f"Falhas registradas: {len(falhas)}")
    print("\nArquivos:")
    print(f" - {arquivo_horarios}")
    print(f" - {arquivo_viagens}")
    print(f" - {arquivo_paradas}")
    print(f" - {arquivo_catalogo}")
    print(f" - {arquivo_relatorio}")
    print(f" - {arquivo_falhas}")


def montar_parser():
    parser = argparse.ArgumentParser(
        description="Coleta automaticamente todas as viagens do BUS2."
    )
    parser.add_argument(
        "--data",
        default=None,
        help="Data YYYY-MM-DD. Padrão: data local de hoje.",
    )
    parser.add_argument(
        "--linha",
        default=None,
        help="Coleta somente uma linha, por exemplo L-54. Padrão: todas.",
    )
    parser.add_argument(
        "--linhas",
        default=None,
        help="Códigos adicionais separados por vírgula: L-54,L-56,309.",
    )
    parser.add_argument(
        "--pausa",
        type=float,
        default=3.0,
        help="Pausa entre viagens para respeitar o BUS2 (padrão 3 segundos).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Executa sem mostrar o navegador. Recomendado deixar desligado.",
    )
    return parser


if __name__ == "__main__":
    parser = montar_parser()
    argumentos = parser.parse_args()

    try:
        asyncio.run(executar(argumentos))
    except KeyboardInterrupt:
        print("\nColeta interrompida pelo usuário. Os JSONs já salvos foram preservados.")
        sys.exit(130)
