"""TabulaStudio (protótipo): bases declarativas, interpretador por regras, validador e motor.

O fluxo segue o estudo de viabilidade:
  frase em português -> interpretador por regras -> especificação (JSON) -> validador
  -> cartão "Entendi assim" -> motor (cálculo exato) -> tabela e gráfico.

Cada base é descrita por um arquivo em `studio_bases/` (a "camada de significado"): campos,
rótulos, sinônimos, termos do dia a dia, medidas e modelos de painel. O interpretador e o
validador leem esse arquivo; o que é próprio de uma fonte de dados (como ler o PNI, montar o
cubo do SINASC ou calcular a cobertura do indicador 4) fica em `studio_sources.py`.

Nesta versão não há IA: o interpretador procura, na frase, termos do dicionário da base e
monta a mesma especificação que um modelo de linguagem montaria. O motor nunca executa texto
do usuário; só especificações validadas contra a base.
"""
from __future__ import annotations

import json
import re
import secrets
import sys
import time
import unicodedata
from html import escape as html_escape
from html.parser import HTMLParser
from functools import lru_cache
from pathlib import Path
from typing import Any

import tabulation as tb
from studio_sources import SOURCES, SinanDbcSource, age_bounds, population

SPEC_VERSION = 1
BASES_DIR = Path(__file__).resolve().with_name("studio_bases")
DEFAULT_BASE = "pni-residentes"
MONTHS = tb.PQAVS_MONTHS
MONTHS_SHORT = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
STUDIO_ROOT = tb.UPLOADS / ".cache" / "studio"
PANELS = STUDIO_ROOT / "paineis"
MAX_GROUPS = 1200
MAX_COMPARE = 10
MUNICIPALITY_DIM = {
    "rotulo": "Município de residência", "agrupa": True, "tipo": "municipio", "muitos_valores": True, "apelidos": ["municipio"],
    "frases_agrupar": ["por municipio", "por municipios", "entre municipios", "comparar municipios", "ranking de municipios", "cada municipio", "municipio a municipio"],
}
VISUALS = {
    "indicador": "Indicador (número grande)",
    "linha": "Linha",
    "barras": "Barras verticais",
    "barras_horizontais": "Barras horizontais",
    "rosca": "Rosca",
    "tabela": "Tabela",
    "barras_empilhadas": "Barras empilhadas",
    "barras_100": "Barras 100% empilhadas",
    "area": "Área",
    "combinado": "Barras + linha (duas medidas)",
    "mapa": "Mapa por município",
}
HIGHLIGHTS = {"": "Sem destaque", "calor": "Mapa de calor", "meta": "Semáforo da meta"}
TRANSFORMS = {
    "": "Nenhuma",
    "pct_total": "% do total",
    "variacao": "Variação % sobre o mês anterior",
    "acumulado": "Acumulado no período",
}
TRANSFORM_SUFFIX = {"pct_total": "% do total", "variacao": "variação % mensal", "acumulado": "acumulado"}


def _lower(label: str) -> str:
    """Rótulo em minúsculas no meio da frase, preservando siglas (CID-10, UTI, SRAG, PQA-VS, HIV)."""
    return " ".join(word if sum(ch.isupper() for ch in word) >= 2 or "$" in word else word.lower() for word in str(label).split(" "))


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("ª", "a").replace("º", "o")
    text = re.sub(r"[^a-z0-9%+\-/]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Bases declarativas
# ---------------------------------------------------------------------------

class Base:
    """Uma base do Studio: o JSON da camada de significado mais a fonte de dados."""

    def __init__(self, data: dict[str, Any]):
        self.data = data
        self.id = data["id"]
        self.dims: dict[str, dict] = data["dimensoes"]
        self.measures: dict[str, dict] = data["medidas"]
        self.fields: list[str] = data["campos"]
        self.index = {name: i for i, name in enumerate(self.fields)}
        self.dims.setdefault("municipio", dict(MUNICIPALITY_DIM))
        if data.get("rotulo_municipio"):  # ex.: SIA conta pelo estabelecimento, violência pela notificação
            self.dims["municipio"]["rotulo"] = data["rotulo_municipio"]
        self.index["municipio"] = len(self.fields)
        # Números somados por ficha (ex.: contatos examinados) vêm depois do município no fato.
        self.values: list[str] = list(data.get("valores") or [])
        for i, name in enumerate(self.values):
            self.index[name] = len(self.fields) + 1 + i
        self.source = SinanDbcSource(data) if data["carregador"] == "sinan_dbc" else SOURCES[data["carregador"]]
        for dim_id, dim in self.dims.items():
            if dim.get("tipo") == "municipio":
                continue
            field = dim.get("origem") or dim.get("campo") or dim_id
            if not dim.get("derivada", "").startswith(("plugin:", "prefixo:")) and field not in self.index:
                raise ValueError(f"A base {self.id} declara a dimensão {dim_id} sem campo correspondente.")

    @property
    def name(self) -> str:
        return self.data["nome"]

    def default_measure(self) -> str:
        return next((m for m, info in self.measures.items() if info.get("padrao")), next(iter(self.measures)))

    def field_of(self, dim_id: str) -> str:
        dim = self.dims[dim_id]
        return dim.get("origem") or dim.get("campo") or dim_id

    def is_interval(self, dim_id: str) -> bool:
        return self.dims[dim_id].get("tipo") == "intervalo"

    def static_codes(self, dim_id: str) -> list[str] | None:
        """Códigos conhecidos de antemão (ou None quando vêm do dicionário do arquivo)."""
        dim = self.dims[dim_id]
        if dim.get("tipo") == "mes":
            return [str(m) for m in range(1, 13)]
        if dim.get("derivada") == "faixas":
            return [band[0] for band in dim["faixas"]] + [dim.get("sem_valor", ["ign"])[0]]
        if isinstance(dim.get("valores"), dict):
            return list(dim["valores"])
        return None

    def labels(self, dim_id: str, dictionaries: dict[str, Any]) -> dict[str, str]:
        dim = self.dims[dim_id]
        if dim.get("tipo") == "mes":
            return {str(i + 1): name for i, name in enumerate(MONTHS)}
        if dim.get("tipo") == "municipio":
            return dict(dictionaries.get("municipios") or {})
        if dim.get("derivada") == "faixas":
            out = {band[0]: band[1] for band in dim["faixas"]}
            out[dim.get("sem_valor", ["ign", "Ignorado"])[0]] = dim.get("sem_valor", ["ign", "Ignorado"])[1]
            return out
        values = dim.get("valores")
        if isinstance(values, dict):
            return dict(values)
        if isinstance(values, str) and values.startswith("dicionario:"):
            source = dictionaries.get(values.split(":", 1)[1]) or {}
            return {code: (str(info.get("sigla") or f"Código {code}").strip() if isinstance(info, dict) else str(info or f"Código {code}")) for code, info in source.items()}
        return {}

    def details(self, dim_id: str, dictionaries: dict[str, Any]) -> dict[str, str]:
        values = self.dims[dim_id].get("valores")
        if isinstance(values, str) and values.startswith("dicionario:"):
            source = dictionaries.get(values.split(":", 1)[1]) or {}
            return {code: str(info.get("nome") or "").strip() for code, info in source.items() if isinstance(info, dict)}
        return {}

    def keys(self, fact: tuple, dim_id: str | None) -> list[str]:
        """Categorias do fato numa dimensão: quase sempre uma; uma dimensão derivada pode dar mais de uma."""
        if dim_id is None:
            return [""]
        dim = self.dims[dim_id]
        if dim.get("tipo") == "mes":
            return [str(fact[self.index["mes"]])]
        if dim.get("tipo") == "municipio":
            return [fact[self.index["municipio"]]]
        derived = dim.get("derivada")
        if derived == "faixas":
            bounds = age_bounds(fact[self.index[dim["origem"]]])
            empty = dim.get("sem_valor", ["ign"])[0]
            if bounds is None:
                return [empty]
            for key, _label, start, end in dim["faixas"]:
                if start <= bounds[0] <= end:
                    return [key]
            return [empty]
        if derived and derived.startswith("plugin:"):
            return self.source.derived(derived.split(":", 1)[1], fact, self)
        if derived and derived.startswith("prefixo:"):  # ex.: grupo do procedimento = 2 primeiros dígitos
            return [fact[self.index[dim["origem"]]][: int(derived.split(":", 1)[1])]]
        if derived == "lista":  # várias marcações na mesma ficha (ex.: tipos de violência), separadas por vírgula
            value = fact[self.index[self.field_of(dim_id)]]
            return value.split(",") if value else [self.dims[dim_id].get("sem_valor", "nenhum")]
        return [str(fact[self.index[self.field_of(dim_id)]])]

    def passes(self, fact: tuple, filters: list[dict[str, Any]]) -> bool:
        for item in filters:
            dim_id = item["campo"]
            if self.is_interval(dim_id):
                bounds = age_bounds(fact[self.index[self.field_of(dim_id)]])
                if bounds is None or bounds[1] < item["min"] or bounds[0] > item["max"]:
                    return False
                continue
            if not set(self.keys(fact, dim_id)) & set(item["valores"]):
                return False
        return True

    def matches(self, fact: tuple, condition: dict[str, Any] | None) -> bool:
        return bool(condition) and bool(set(self.keys(fact, condition["campo"])) & set(condition["valores"]))

    def matches_all(self, fact: tuple, conditions) -> bool:
        """Todas as condições (lista ou uma só); sem condição, vale para todos os fatos."""
        if not conditions:
            return True
        if isinstance(conditions, dict):
            conditions = [conditions]
        return all(self.matches(fact, c) for c in conditions)

    def is_multi(self, dim_id: str | None) -> bool:
        """Dimensão em que uma ficha pode cair em mais de uma categoria (a soma das partes passa do total)."""
        derived = str(self.dims[dim_id].get("derivada", "")) if dim_id else ""
        return derived == "lista" or derived.startswith("plugin:")

    def sort_key(self, dim_id: str, code: str):
        dim = self.dims[dim_id]
        if dim.get("tipo") == "mes":
            return (int(code),)
        order = self.static_codes(dim_id)
        if order:
            return (order.index(code) if code in order else 999, code)
        return (int(code) if code.isdigit() else 99999, code)


@lru_cache(maxsize=None)
def get_base(base_id: str | None) -> Base:
    base_id = base_id or DEFAULT_BASE
    if not re.fullmatch(r"[a-z0-9-]{3,40}", str(base_id)):
        raise ValueError("Base inválida.")
    path = BASES_DIR / f"{base_id}.json"
    if not path.is_file():
        raise ValueError("Esta base não existe no TabulaStudio.")
    return Base(json.loads(path.read_text(encoding="utf-8")))


def all_bases() -> list[Base]:
    return [get_base(path.stem) for path in sorted(BASES_DIR.glob("*.json"))]


def _alternative_base(sentence: str, selected: Base) -> dict[str, str] | None:
    """Sugere outra fonte somente quando o pedido contém termos técnicos dela."""
    request = f" {normalize(sentence)} "
    candidates: list[tuple[int, Base]] = []
    generic = {"casos", "obitos", "notificacoes", "estabelecimentos", "municipios", "por mes", "por ano"}
    bases = all_bases()
    term_owners: dict[str, set[str]] = {}
    for candidate in bases:
        for dim in candidate.dims.values():
            for term in dim.get("termos") or []:
                for phrase in term.get("frases") or []:
                    key = normalize(phrase)
                    if len(key) >= 6 and key not in generic:
                        term_owners.setdefault(key, set()).add(candidate.id)
    for other in bases:
        if other.id == selected.id:
            continue
        score = 0
        for shortcut in other.data.get("atalhos") or []:
            if any(f" {normalize(phrase)} " in request for phrase in shortcut.get("frases") or [] if len(normalize(phrase)) >= 8):
                score += 8
        for measure in other.measures.values():
            phrases = [normalize(phrase) for phrase in [*(measure.get("frases") or []), measure["rotulo"]]]
            if any(f" {phrase} " in request for phrase in phrases if phrase not in generic and len(phrase) >= 7):
                score += 5
        for dim in other.dims.values():
            phrases = [normalize(phrase) for phrase in dim.get("frases_agrupar") or []]
            if any(f" {phrase} " in request for phrase in phrases if phrase not in generic and len(phrase) >= 11):
                score += 2
        for phrase, owners in term_owners.items():
            if other.id in owners and len(owners) == 1 and f" {phrase} " in request:
                score += 6
        if score >= 5:
            candidates.append((score, other))
    if not candidates:
        return None
    _score, best = max(candidates, key=lambda item: (item[0], item[1].id))
    return {"id": best.id, "nome": best.name, "nome_curto": best.data["nome_curto"]}


def _municipalities(uf: str) -> list[dict[str, str]]:
    from datasus import list_municipalities
    result = list_municipalities(uf)
    return [{"code": item["code"], "name": item["name"]} for item in result.get("municipalities") or []]


def _municipality_name(uf: str, code: str) -> str:
    for item in _municipalities(uf):
        if item["code"] == code:
            return item["name"]
    return f"Município {code}"


def _term_codes(term: dict[str, Any], dictionaries: dict[str, Any], dim: dict[str, Any]) -> list[str]:
    if term.get("nome_contem"):
        needle = term["nome_contem"]
        source = dictionaries.get(str(dim.get("valores", "")).split(":", 1)[-1]) or {}
        return sorted((code for code, info in source.items() if isinstance(info, dict) and (needle in normalize(info.get("nome", "")) or needle in normalize(info.get("sigla", "")))),
                      key=lambda c: int(c) if c.isdigit() else 0)
    return list(term.get("valores") or [])


# ---------------------------------------------------------------------------
# Interpretador por regras: frase -> especificação
# ---------------------------------------------------------------------------

def _word_pattern(word: str) -> str:
    """Uma palavra com variação de plural e gênero: obito(s), privad(a|o)(s), mulher(es), notificaç(ão|ões)."""
    if len(word) <= 3 or not word.isalpha():
        return re.escape(word)
    for plural, singular in (("coes", "cao"), ("soes", "sao")):
        for ending in (plural, singular):
            if word.endswith(ending) and len(word) > len(ending) + 1:
                return re.escape(word[: -len(ending)]) + f"(?:{plural}|{singular})"
    root = word[:-2] if word.endswith("es") and word[-3] in "rzl" else word[:-1] if word.endswith("s") else word
    if root[-1] in "rzl":
        return re.escape(root) + "(?:es)?"
    if root[-1] in "ao" and len(root) > 3:
        return re.escape(root[:-1]) + "[ao]s?"
    return re.escape(root) + "s?"


@lru_cache(maxsize=4096)
def _tolerant_pattern(phrase: str) -> str | None:
    words = phrase.split()
    if not words or not any(len(w) > 3 and w.isalpha() for w in words):
        return None
    return " " + " ".join(_word_pattern(w) for w in words) + " "


class _Text:
    """Texto normalizado com controle dos trechos já reconhecidos."""

    def __init__(self, original: str):
        self.text = f" {normalize(original)} "
        self.used = [False] * len(self.text)

    def find(self, phrase: str) -> tuple[int, int] | None:
        needle = f" {normalize(phrase)} "
        start = 0
        while True:
            index = self.text.find(needle, start)
            if index < 0:
                break
            span = (index + 1, index + len(needle) - 1)
            if not any(self.used[span[0]:span[1]]):
                return span
            start = index + 1
        # Segunda tentativa: tolera plural e gênero ("privada" = "privados", "gestante" = "gestantes").
        pattern = _tolerant_pattern(needle.strip())
        if pattern:
            for match in re.finditer(pattern, self.text):
                span = (match.start() + 1, match.end() - 1)
                if not any(self.used[span[0]:span[1]]):
                    return span
        return None

    def take(self, span: tuple[int, int]) -> str:
        for i in range(*span):
            self.used[i] = True
        return self.text[span[0]:span[1]]

    def regex(self, pattern: str):
        for match in re.finditer(pattern, self.text):
            if not any(self.used[match.start():match.end()]):
                yield match

    def has_word(self, pattern: str) -> bool:
        return re.search(pattern, self.text) is not None

    def leftovers(self, neutral: set[str] | None = None) -> list[str]:
        chars = [ch if not used else " " for ch, used in zip(self.text, self.used)]
        return [word for word in "".join(chars).split() if word not in STOPWORDS and word not in (neutral or set()) and len(word) > 1]


STOPWORDS = set(
    "a o as os de da do das dos e em no na nos nas por para com sem que qual quais quanto quantos quantas "
    "um uma uns umas me mostre mostra mostrar ver veja quero gostaria queria favor faca crie criar gere gerar "
    "monte montar exiba exibir apresente traga trazer como esta estao foi foram ser sao tem teve ha "
    "vacinacao vacinas vacina vacinados vacinadas aplicadas aplicada aplicados municipio cidade dados "
    "relatorio grafico total totais numero numeros entre ate desde dentro agora so apenas somente tambem "
    "troca trocar mude mudar coloque colocar deixe deixar ficou fica isso esse essa este esta maes mae "
    "nasceram nasceu ano anos contra pelo pela pelos pelas".split()
)

MONTH_GROUP_PHRASES = ("por mes", "mes a mes", "mensal", "mensalmente", "ao longo do ano", "ao longo dos meses", "evolucao", "tendencia",
                       "serie historica", "por competencia", "a cada mes")
TRANSFORM_PHRASES = (
    (("% do total", "percentual do total", "participacao", "distribuicao percentual", "proporcao de cada", "em percentual", "em %"), "pct_total"),
    (("variacao mensal", "variacao", "crescimento", "comparado ao mes anterior", "em relacao ao mes anterior", "mes contra mes"), "variacao"),
    (("acumulado", "acumulada", "acumulados", "soma acumulada"), "acumulado"),
)
VISUAL_PHRASES = (
    (("barras 100", "empilhadas 100", "100% empilhadas"), "barras_100"),
    (("barras empilhadas", "empilhadas", "empilhado", "empilhada"), "barras_empilhadas"),
    (("barras e linha", "barra e linha", "combinado", "grafico combinado"), "combinado"),
    (("grafico de linha", "em linha", "linha do tempo", "grafico de linhas", "curva de evolucao"), "linha"),
    (("barras horizontais", "barra horizontal", "ranking em barras"), "barras_horizontais"),
    (("grafico de barras", "grafico de colunas", "barras verticais", "em barras", "barras", "colunas"), "barras"),
    (("grafico de setores", "grafico circular", "grafico de pizza", "pizza", "rosca", "donut", "torta"), "rosca"),
    (("grafico de area", "area preenchida", "em area"), "area"),
    (("mapa", "no mapa", "em mapa", "mapa por municipio"), "mapa"),
    (("tabela detalhada", "quadro de dados", "tabela", "em tabela", "lista"), "tabela"),
    (("cartao de indicador", "numero grande", "kpi", "numero", "indicador", "total geral", "so o total", "card"), "indicador"),
)


def _month_spans(text: _Text) -> tuple[list[int] | None, list[dict[str, Any]]]:
    found: list[dict[str, Any]] = []
    month_index = {normalize(name): i + 1 for i, name in enumerate(MONTHS)}
    month_index.update({short: i + 1 for i, short in enumerate(MONTHS_SHORT)})
    month_pattern = "|".join(sorted(month_index, key=len, reverse=True))
    for phrase, months in (("primeiro semestre", list(range(1, 7))), ("segundo semestre", list(range(7, 13))),
                           ("primeiro trimestre", [1, 2, 3]), ("segundo trimestre", [4, 5, 6]),
                           ("terceiro trimestre", [7, 8, 9]), ("quarto trimestre", [10, 11, 12]),
                           ("ano todo", list(range(1, 13))), ("ano inteiro", list(range(1, 13)))):
        span = text.find(phrase)
        if span:
            found.append({"trecho": text.take(span), "tipo": "periodo", "texto": f"Período: {MONTHS[months[0]-1].lower()} a {MONTHS[months[-1]-1].lower()}"})
            return months, found
    for match in text.regex(rf" (?:de |entre )?({month_pattern}) (?:a|ate|e) ({month_pattern}) "):
        start, end = month_index[match.group(1)], month_index[match.group(2)]
        if start <= end:
            text.take((match.start() + 1, match.end() - 1))
            found.append({"trecho": match.group(0).strip(), "tipo": "periodo", "texto": f"Período: {MONTHS[start-1].lower()} a {MONTHS[end-1].lower()}"})
            return list(range(start, end + 1)), found
    singles = []
    for match in text.regex(rf" (?:em |no mes de |de )?({month_pattern}) "):
        singles.append(month_index[match.group(1)])
        text.take((match.start() + 1, match.end() - 1))
    if singles:
        months = sorted(set(singles))
        found.append({"trecho": ", ".join(MONTHS[m-1].lower() for m in months), "tipo": "periodo", "texto": "Período: " + ", ".join(MONTHS[m-1].lower() for m in months)})
        return months, found
    return None, found


def _group_phrases(base: Base) -> list[tuple[str, str]]:
    """Frases de agrupamento: as declaradas e "por <rótulo>" gerado do próprio rótulo."""
    phrases = []
    for dim_id, dim in base.dims.items():
        if not dim.get("agrupa"):
            continue
        own = list(dim.get("frases_agrupar") or [])
        own.append("por " + normalize(dim["rotulo"]))
        if dim.get("tipo") == "mes":
            own.extend(MONTH_GROUP_PHRASES)
        phrases.extend((phrase, dim_id) for phrase in own)
    return sorted(phrases, key=lambda item: -len(item[0]))


def interpret(payload: dict[str, Any]) -> dict[str, Any]:
    sentence = str(payload.get("texto") or "").strip()
    if not sentence:
        raise ValueError("Escreva o que você quer ver.")
    if len(sentence) > 400:
        raise ValueError("Use uma frase com até 400 caracteres.")
    base = get_base(payload.get("base"))
    recorte = _clean_recorte(payload.get("recorte") or {}, base)
    current = payload.get("especificacao") if isinstance(payload.get("especificacao"), dict) else None
    refine = bool(current) and bool(payload.get("ajustar")) and current.get("base") == base.id
    dictionaries = base.source.dictionaries(recorte)
    text = _Text(sentence)
    recognized: list[dict[str, Any]] = []
    assumptions: list[str] = []

    if refine:
        spec = json.loads(json.dumps(current))
        spec.setdefault("filtros", [])
        spec.setdefault("transformacao", "")
    else:
        spec = {"versao_spec": SPEC_VERSION, "base": base.id, "recorte": dict(recorte), "linhas": [], "colunas": [],
                "medidas": [], "filtros": [], "transformacao": "", "visual": {"tipo": "", "ordenar": "", "limite": 0}}

    def add_filter(new: dict[str, Any]):
        spec["filtros"] = [item for item in spec["filtros"] if item.get("campo") != new["campo"]]
        spec["filtros"].append(new)

    # 0. Código CNES do estabelecimento (7 dígitos): "hospital 2332981", "cnes nº 2332981 e 2333023".
    # Vem antes de tudo para "estabelecimento"/"hospital"/"unidade" colados ao código não virarem medida ou agrupamento.
    cnes_dim = next((d for d, info in base.dims.items() if info.get("valores") == "dicionario:cnes"), None)
    if cnes_dim:
        prefix = r"(?:(?:no |na |do |da |pelo |pela |o |a )?(?:estabelecimento|hospital|unidade|cnes)(?: cnes)?(?: no| n| numero| codigo| cod)? )?"
        cnes_codes: list[str] = []
        for match in list(text.regex(rf" ({prefix})(\d{{7}})(?= )")):
            text.take((match.start() + 1, match.end()))
            if match.group(2) not in cnes_codes:
                cnes_codes.append(match.group(2))
        if cnes_codes:
            names = base.labels(cnes_dim, dictionaries)
            unknown = [c for c in cnes_codes if c not in names]
            add_filter({"campo": cnes_dim, "valores": cnes_codes[:20]})
            shown = ", ".join(f"{names[c]} (CNES {c})" if c in names else f"CNES {c}" for c in cnes_codes[:20])
            recognized.append({"trecho": " ".join(cnes_codes[:20]), "tipo": "filtro", "texto": f"{base.dims[cnes_dim]['rotulo']}: {shown}"})
            if unknown:
                assumptions.append(f"Não achei o CNES {', '.join(unknown)} no cadastro de {recorte['uf']} desta base: filtrei pelo código mesmo assim. Confira o número.")
            if len(cnes_codes) > 20:
                assumptions.append("Use até 20 códigos CNES por bloco: fiquei com os 20 primeiros.")

    # 1. Atalhos declarados na base (ex.: "indicador 4" -> cobertura por vacina do indicador)
    def apply_shortcut(shortcut):
        hits = []
        for phrase in sorted(shortcut["frases"], key=len, reverse=True):
            span = text.find(phrase)
            if span:
                text.take(span); hits.append(phrase)
        if hits:
            spec["medidas"] = list(shortcut.get("medidas") or spec["medidas"])
            for dim_id in shortcut.get("linhas") or []:
                if dim_id not in spec["linhas"] + spec["colunas"]:
                    spec["linhas"] = [dim_id] + [d for d in spec["linhas"] if d != dim_id]
            if shortcut.get("transformacao"):
                spec["transformacao"] = shortcut["transformacao"]
            recognized.append({"trecho": " ".join(hits), "tipo": "medida", "texto": shortcut.get("texto") or "Atalho da base"})
            if shortcut.get("nota"):
                assumptions.append(shortcut["nota"])

    for shortcut in [s for s in base.data.get("atalhos") or [] if not s.get("fraco")]:
        apply_shortcut(shortcut)

    # Uma frase curta não pode roubar o pedaço de uma mais longa de outro tipo: em "por modo de
    # detecção", "detecção" não é a medida; em "por transmissão oral", "transmissão oral" é o termo.
    competing = sorted({normalize(p) for p in [*(p for info in base.measures.values() for p in info.get("frases") or []),
                                                 *(p for p, _d in _group_phrases(base)),
                                                 *(p for dim in base.dims.values() for t in dim.get("termos") or [] for p in t["frases"])]}, key=len, reverse=True)

    def beaten(span: tuple[int, int], phrase: str) -> bool:
        own = len(normalize(phrase))
        for other in competing:
            if len(other) <= own:
                return False
            hit = text.find(other)
            if hit and hit[0] < span[1] and span[0] < hit[1] and (hit[1] - hit[0]) > (span[1] - span[0]):
                return True
        return False

    # 2. Medidas (frases mais longas primeiro, entre todas as medidas)
    measure_phrases = sorted(((phrase, m) for m, info in base.measures.items()
                              for phrase in [*(info.get("frases") or []), *([info["rotulo"]] if len(normalize(info["rotulo"]).split()) >= 2 else [])]),
                             key=lambda item: -len(item[0]))
    seen_measures: dict[str, int] = {}
    for phrase, measure in measure_phrases:
        if measure in seen_measures:
            continue
        span = text.find(phrase)
        if span and not beaten(span, phrase):
            text.take(span); seen_measures[measure] = span[0]
            recognized.append({"trecho": phrase, "tipo": "medida", "texto": f"Medida: {base.measures[measure]['rotulo']}"})
    # "percentual de doses aplicadas fora", "% com raça/cor válida nas notificações": a contagem é o
    # assunto ou o denominador do percentual, não uma segunda medida.
    # "percentual de leitos SUS": a contagem citada depois de "percentual de" é o numerador de uma
    # medida de proporção da base, que passa a ser a medida pedida.
    for measure in [m for m in seen_measures if base.measures[m]["tipo"] == "soma"]:
        before = text.text[:seen_measures[measure]].rstrip()
        if not re.search(r"(?:percentual de|percentual|proporcao de|% de|%)$", before):
            continue
        info = base.measures[measure]
        for other, candidate in base.measures.items():
            numerator = candidate.get("numerador")
            conditions = numerator if isinstance(numerator, list) else [numerator] if numerator else []
            same_value = info.get("valor") and candidate.get("valor_numerador") == info.get("valor")
            same_condition = info.get("onde") and conditions == list(info.get("onde") or [])
            if candidate["tipo"] == "proporcao" and other not in seen_measures and (same_value or same_condition):
                seen_measures[other] = seen_measures.pop(measure)
                recognized.append({"trecho": "percentual", "tipo": "medida", "texto": f"Medida: {candidate['rotulo']}"})
                break
    # "valor gasto com internações": a contagem é o assunto do valor, não outra medida.
    if any(base.measures[m]["tipo"] != "soma" or base.measures[m].get("valor") for m in seen_measures):
        for measure in [m for m in seen_measures if base.measures[m]["tipo"] == "soma" and not base.measures[m].get("valor")]:
            before = text.text[:seen_measures[measure]].rstrip()
            if re.search(r"(?:percentual de|proporcao de|% de|nas|nos|das|dos|entre as|entre os|sobre|em relacao as|em relacao aos|com|em|de)$", before):
                seen_measures.pop(measure)
                recognized[:] = [r for r in recognized if r.get("texto") != f"Medida: {base.measures[measure]['rotulo']}"]
    # As medidas ficam na ordem em que aparecem na frase (no gráfico combinado: barras, depois linha).
    for measure in sorted(seen_measures, key=seen_measures.get):
        if measure not in spec["medidas"]:
            spec["medidas"].append(measure)

    # 3. Transformações (% do total, variação, acumulado)
    for phrases, transform in TRANSFORM_PHRASES:
        hit = next((p for p in phrases if text.find(p)), None)
        if hit:
            text.take(text.find(hit)); spec["transformacao"] = transform
            recognized.append({"trecho": hit, "tipo": "visual", "texto": f"Cálculo: {TRANSFORMS[transform]}"})
            break

    # 4. Agrupamentos ("por mês", "por tipo de parto e sexo" ...)
    found_groups: list[str] = []
    group_pos: dict[str, int] = {}
    for phrase, dim_id in _group_phrases(base):
        if dim_id in found_groups:
            continue
        span = text.find(phrase)
        if span and not beaten(span, phrase):
            text.take(span); found_groups.append(dim_id); group_pos[dim_id] = span[0]
            recognized.append({"trecho": phrase, "tipo": "linhas", "texto": f"Agrupar por: {base.dims[dim_id]['rotulo']}"})
    aliases = sorted(((normalize(alias), dim_id) for dim_id, dim in base.dims.items() if dim.get("agrupa") for alias in dim.get("apelidos") or []), key=lambda item: -len(item[0]))
    for alias, dim_id in aliases:
        if dim_id in found_groups:
            continue
        for match in text.regex(rf" e {re.escape(alias)} "):
            text.take((match.start() + 1, match.end() - 1)); found_groups.append(dim_id); group_pos[dim_id] = match.start()
            recognized.append({"trecho": match.group(0).strip(), "tipo": "linhas", "texto": f"Agrupar também por: {base.dims[dim_id]['rotulo']}"})
            break
    # "quais estabelecimentos mais produzem", "hospitais que mais internam": sem "por", mas é um ranking.
    ranking = None
    if not found_groups and not spec["linhas"] and text.has_word(r"(?<! ou)(?<! e) (?:mais|maiores|ranking|top) (?!de \d)"):
        for alias, dim_id in aliases:
            span = text.find(alias)
            if span and dim_id != "mes":
                text.take(span); found_groups.append(dim_id); group_pos[dim_id] = span[0]; ranking = dim_id
                recognized.append({"trecho": alias, "tipo": "linhas", "texto": f"Ranking por: {base.dims[dim_id]['rotulo']}"})
                break
    if not any(d == "mes" or base.dims[d].get("temporal") for d in found_groups) and spec["transformacao"] in {"variacao", "acumulado"} and not spec["linhas"]:
        found_groups.insert(0, "mes")
        assumptions.append("Variação e acumulado são calculados mês a mês: agrupei por mês.")
    # Linhas na ordem da frase, com o tempo (mês, semana) sempre nas linhas: "dengue e zika por mês"
    # vira uma série por agravo ao longo dos meses, não meses dentro de cada agravo.
    found_groups.sort(key=lambda d: (not (d == "mes" or base.dims[d].get("tipo") == "mes" or base.dims[d].get("temporal")), group_pos.get(d, 10**6)))
    if found_groups:
        if refine and len(found_groups) == 1 and text.has_word(r"\b(troca|trocar|mude|mudar|agora)\b"):
            spec["linhas"] = found_groups[:1]
        elif refine:
            for dim_id in found_groups:
                if dim_id not in spec["linhas"] + spec["colunas"]:
                    (spec["colunas"] if spec["linhas"] else spec["linhas"]).append(dim_id)
        else:
            spec["linhas"] = found_groups[:1]
            spec["colunas"] = found_groups[1:2]

    # 5. Termos do dia a dia de cada dimensão (vacinas, doses, sexo, tipo de parto...)
    term_list = sorted(((phrase, dim_id, term) for dim_id, dim in base.dims.items() for term in dim.get("termos") or [] for phrase in term["frases"]),
                       key=lambda item: -len(item[0]))
    matched: dict[str, list[dict]] = {}
    term_spans: list[tuple[tuple[int, int], str, dict]] = []
    for phrase, dim_id, term in term_list:
        if any(term is other for other in matched.get(dim_id, [])):
            continue
        if dim_id in found_groups and not base.dims[dim_id].get("muitos_valores"):
            continue  # "por sexo" e "mulheres" juntos: vale o agrupamento
        span = text.find(phrase)
        if span:
            text.take(span)
            matched.setdefault(dim_id, []).append(term)
            term_spans.append((span, dim_id, term))
            label = term.get("rotulo") or ", ".join(base.labels(dim_id, dictionaries).get(v, v) for v in _term_codes(term, dictionaries, base.dims[dim_id]))
            recognized.append({"trecho": phrase, "tipo": "filtro", "texto": f"{base.dims[dim_id]['rotulo']}: {label}"})
            if term.get("nota"):
                assumptions.append(term["nota"])

    # 5. "percentual de hospitalizados", "% de cura": a categoria citada é o numerador de uma
    # medida de proporção da base, que passa a ser a medida pedida.
    if not spec["medidas"]:
        for span, dim_id, term in term_spans:
            # aceita até duas palavras entre o "percentual de" e a categoria ("percentual de internados fora")
            if not re.search(r"(?:percentual de|percentual|proporcao de|% de|%|taxa de)(?: [a-z]+){0,2}$", text.text[:span[0]].rstrip()):
                continue
            codes = set(_term_codes(term, dictionaries, base.dims[dim_id]))
            for measure, info in base.measures.items():
                numerator = info.get("numerador")
                conditions = numerator if isinstance(numerator, list) else [numerator] if numerator else []
                if info["tipo"] == "proporcao" and any(c.get("campo") == dim_id and set(c.get("valores") or []) == codes for c in conditions):
                    spec["medidas"] = [measure]
                    matched[dim_id] = [t for t in matched.get(dim_id, []) if t is not term]
                    if not matched[dim_id]:
                        matched.pop(dim_id)
                    recognized.append({"trecho": text.text[span[0]:span[1]], "tipo": "medida", "texto": f"Medida: {info['rotulo']}"})
                    break
            if spec["medidas"]:
                break

    # 5a. Duas ou mais categorias da mesma dimensão ("partos cesáreos e normais", "pólio e penta"):
    # o usuário quer ver cada uma, então a dimensão vira agrupamento (o filtro continua valendo).
    if not refine:
        for dim_id, terms in matched.items():
            if len(terms) < 2 or base.dims[dim_id].get("tipo") in {"mes", "intervalo"} or dim_id in spec["linhas"] + spec["colunas"]:
                continue
            if not spec["linhas"]:
                spec["linhas"] = [dim_id]
            elif not spec["colunas"]:
                spec["colunas"] = [dim_id]
            else:
                continue
            found_groups.append(dim_id)
            assumptions.append(f"Citou mais de uma categoria de {_lower(base.dims[dim_id]['rotulo'])}: mostrei cada uma separada.")

    # 5b. Atalhos fracos ("como está o pré-natal"): só quando nenhuma medida foi citada
    if not spec["medidas"]:
        for shortcut in [s for s in base.data.get("atalhos") or [] if s.get("fraco")]:
            apply_shortcut(shortcut)
            if spec["medidas"]:
                break

    # 6. Idade (só em bases com uma dimensão de intervalo de idade)
    interval_dim = next((d for d, info in base.dims.items() if info.get("tipo") == "intervalo" and info.get("idade")), None)
    age_range: tuple[int, int] | None = None
    if interval_dim:
        patterns = (
            (r" (?:entre|de) (\d{1,3}) (?:a|e) (\d{1,3}) anos ", lambda m: (int(m.group(1)), int(m.group(2)))),
            (r" (?:acima de|mais de|maiores de|com mais de) (\d{1,3}) anos ", lambda m: (int(m.group(1)) + 1, 200)),
            (r" (\d{1,3}) anos ou mais ", lambda m: (int(m.group(1)), 200)),
            (r" (?:menores de|abaixo de|com menos de) (\d{1,3}) anos ", lambda m: (0, int(m.group(1)) - 1) if int(m.group(1)) > 1 else None),
            (r" (?:ate|com ate) (\d{1,3}) anos ", lambda m: (0, int(m.group(1)))),
        )
        for pattern, make in patterns:
            for match in text.regex(pattern):
                value = make(match)
                if value:
                    age_range = value
                    text.take((match.start() + 1, match.end() - 1))
                    recognized.append({"trecho": match.group(0).strip(), "tipo": "filtro", "texto": f"Idade: {_interval_text(value[0], value[1])}"})
                break
            if age_range:
                break
        if age_range is None:
            for word in sorted(base.dims[interval_dim].get("termos_idade") or [], key=lambda w: -max(len(p) for p in w["frases"])):
                hit = next((p for p in sorted(word["frases"], key=len, reverse=True) if text.find(p)), None)
                if hit:
                    text.take(text.find(hit)); age_range = (word["de"], word["ate"])
                    recognized.append({"trecho": hit, "tipo": "filtro", "texto": f"Idade: {_interval_text(*age_range)}"})
                    if word.get("nota"):
                        assumptions.append(word["nota"])
                    break

    # 7. Ano, período e município
    for match in text.regex(r" (?:em |de |no ano de |do ano de |ano )?(20\d\d) "):
        year = int(match.group(1))
        first = int(base.data.get("primeiro_ano") or 2000)
        text.take((match.start() + 1, match.end() - 1))
        if first <= year <= time.localtime().tm_year:
            spec["recorte"]["ano"] = year
            recognized.append({"trecho": match.group(0).strip(), "tipo": "recorte", "texto": f"Ano: {year}"})
        else:
            assumptions.append(f"A base {base.data['nome_curto']} vai de {first} a {time.localtime().tm_year}: mantive {spec['recorte']['ano']}.")
        break
    months, period_found = _month_spans(text)
    recognized.extend(period_found)
    if months:
        spec["recorte"]["meses"] = months
    found_towns = []
    for item in sorted(_municipalities(recorte["uf"]), key=lambda m: -len(m["name"])):
        name = normalize(item["name"])
        if len(name) < 3:
            continue
        span = text.find(name)
        if span:
            text.take(span); found_towns.append((span[0], item))
    found_towns = [item for _pos, item in sorted(found_towns, key=lambda t: t[0])]
    compare_word = next((p for p in ("comparar com", "comparado com", "comparada com", "comparando com", "em relacao a", "versus", "vs", "comparar", "comparacao")
                         if text.find(p)), None)
    whole_uf = next((p for p in ("todos os municipios", "municipios do estado", "uf inteira", "estado inteiro", "todo o estado") if text.find(p)), None)
    if compare_word:
        text.take(text.find(compare_word))
    if whole_uf:
        text.take(text.find(whole_uf))
    if found_towns and not compare_word and len(found_towns) == 1:
        spec["recorte"]["municipio"] = found_towns[0]["code"]
        spec["recorte"]["municipio_nome"] = found_towns[0]["name"]
        recognized.append({"trecho": found_towns[0]["name"], "tipo": "recorte", "texto": f"Município de residência: {found_towns[0]['name']}"})
    elif found_towns:
        main_code = spec["recorte"]["municipio"]
        # "comparar só A e B" / "entre A e B": só os municípios citados, sem o do painel (a menos que ele seja citado).
        exclusive = len(found_towns) >= 2 and (text.has_word(r" entre ") or (compare_word and text.has_word(r" (so|apenas|somente) ")))
        codes = [t["code"] for t in found_towns if t["code"] != main_code][:MAX_COMPARE]
        spec["recorte"]["comparar"] = codes
        spec["recorte"].pop("incluir_principal", None)
        if exclusive and main_code not in [t["code"] for t in found_towns]:
            spec["recorte"]["incluir_principal"] = False
            recognized.append({"trecho": ", ".join(t["name"] for t in found_towns), "tipo": "recorte",
                               "texto": "Comparar só: " + ", ".join(t["name"] for t in found_towns) + " (sem o município do painel)"})
        else:
            recognized.append({"trecho": ", ".join(t["name"] for t in found_towns), "tipo": "recorte",
                               "texto": f"Comparar {spec['recorte'].get('municipio_nome') or 'o município do painel'} com: " + ", ".join(t["name"] for t in found_towns if t["code"] in codes)})
        if "municipio" not in found_groups and "municipio" not in spec["linhas"] + spec["colunas"]:
            if spec["linhas"]:
                spec["colunas"] = ["municipio"]
            else:
                spec["linhas"] = ["municipio"]
    if whole_uf or ("municipio" in spec["linhas"] + spec["colunas"] and not spec["recorte"].get("comparar")):
        if base.data.get("uf_inteira"):
            spec["recorte"]["comparar"] = "uf"
            recognized.append({"trecho": whole_uf or "por município", "tipo": "recorte", "texto": "Todos os municípios da UF"})
            if "municipio" not in spec["linhas"] + spec["colunas"]:
                spec["linhas"] = ["municipio"]
        else:
            return {"ok": False, "entendido": False, "reconhecido": recognized, "nao_entendido": text.leftovers(), "especificacao": None,
                    "error": f"Na base {base.data['nome_curto']}, compare até {MAX_COMPARE} municípios: cite os nomes (“comparar com Ananindeua e Marituba”) ou escolha em “Comparar” no recorte.",
                    "sugestoes": [f"{(base.data.get('sugestoes') or ['doses por mês'])[0]} comparar com Ananindeua"]}

    # 8. Visual, ordenação e limite
    visual_hit = None
    for phrases, visual in VISUAL_PHRASES:
        hit = next((p for p in phrases if text.find(p)), None)
        if hit:
            visual_hit = (visual, hit)
            break
    if visual_hit:
        text.take(text.find(visual_hit[1])); spec["visual"]["tipo"] = visual_hit[0]
        recognized.append({"trecho": visual_hit[1], "tipo": "visual", "texto": f"Visual: {VISUALS[visual_hit[0]]}"})
    if spec["visual"]["tipo"] == "mapa" and spec["linhas"] != ["municipio"]:
        # O mapa é sempre por município: pedir o mapa já diz isso.
        spec["linhas"], spec["colunas"] = ["municipio"], []
        if not spec["recorte"].get("comparar") and base.data.get("uf_inteira"):
            spec["recorte"]["comparar"] = "uf"
            recognized.append({"trecho": visual_hit[1], "tipo": "recorte", "texto": "Todos os municípios da UF"})
    for match in text.regex(r" (?:top|as|os|maiores|principais|primeiras|primeiros) (\d{1,2}) "):
        spec["visual"]["limite"] = int(match.group(1)); spec["visual"]["ordenar"] = "desc"
        text.take((match.start() + 1, match.end() - 1))
        recognized.append({"trecho": match.group(0).strip(), "tipo": "visual", "texto": f"Mostrar os {match.group(1)} maiores"})
        break
    if ranking:
        spec["visual"]["ordenar"] = "desc"
    for phrase in ("mais aplicadas", "maiores", "ranking", "mais usadas", "decrescente", "mais frequentes"):
        span = text.find(phrase)
        if span:
            text.take(span); spec["visual"]["ordenar"] = "desc"
            recognized.append({"trecho": phrase, "tipo": "visual", "texto": "Ordenar do maior para o menor"})
            break

    # 9. Termos -> filtros, respeitando as regras declaradas nas medidas (ex.: cobertura do PNI)
    if not spec["medidas"]:
        spec["medidas"] = [base.default_measure()]
        assumptions.append(f"Nenhuma medida citada: usei {_lower(base.measures[spec['medidas'][0]]['rotulo'])}.")
    for measure in spec["medidas"]:
        info = base.measures[measure]
        conversion = info.get("converte_termos")
        if conversion and matched.get(conversion["de"]):
            terms = matched.pop(conversion["de"])
            if all(term.get(conversion["chave"]) for term in terms):
                add_filter({"campo": conversion["para"], "valores": [term[conversion["chave"]] for term in terms]})
                spec["filtros"] = [f for f in spec["filtros"] if f["campo"] != conversion["de"]]
                for dropped in conversion.get("descarta") or []:
                    if matched.pop(dropped, None):
                        assumptions.append(conversion.get("nota_descarte") or f"O filtro de {_lower(base.dims[dropped]['rotulo'])} não vale para esta medida.")
            else:
                others = [term.get("rotulo") or term["frases"][0] for term in terms if not term.get(conversion["chave"])]
                return {"ok": False, "entendido": False, "reconhecido": recognized, "nao_entendido": text.leftovers(), "especificacao": None,
                        "error": conversion["erro"].format(outros=", ".join(others)),
                        "sugestoes": [f"doses de {_lower(others[0])} por mês"] + list(base.data.get("sugestoes") or [])[:2]}
        if info.get("ignora_intervalo") and age_range:
            assumptions.append(info["ignora_intervalo"])
            age_range = None
    for dim_id, terms in matched.items():
        codes: list[str] = []
        for term in terms:
            codes.extend(c for c in _term_codes(term, dictionaries, base.dims[dim_id]) if c not in codes)
        item = {"campo": dim_id, "valores": codes}
        named = [term.get("rotulo") for term in terms if term.get("rotulo")]
        if named:
            item["rotulo"] = " + ".join(named)[:80]
        add_filter(item)
    if age_range and interval_dim:
        add_filter({"campo": interval_dim, "min": age_range[0], "max": min(age_range[1], 200)})
    for measure in spec["medidas"]:
        need = base.measures[measure].get("exige_dimensao")
        if need and not any(f["campo"] == need["dimensao"] for f in spec["filtros"]) and need["dimensao"] not in spec["linhas"] + spec["colunas"]:
            source_dim = (base.measures[measure].get("converte_termos") or {}).get("de")
            if spec["linhas"] == [source_dim]:
                spec["linhas"] = [need["dimensao"]]
            elif spec["linhas"]:
                spec["colunas"] = [need["dimensao"]]
            else:
                spec["linhas"] = [need["dimensao"]]
            assumptions.append(need["nota"])
        conversion = base.measures[measure].get("converte_termos")
        if conversion:
            spec["linhas"] = [conversion["para"] if d == conversion["de"] else d for d in spec["linhas"]]
            spec["colunas"] = [conversion["para"] if d == conversion["de"] else d for d in spec["colunas"]]

    if spec["transformacao"] == "acumulado" and base.data["carregador"].startswith("cnes_"):
        return {"ok": False, "entendido": False, "error": "O CNES é uma fotografia do cadastro em cada competência. Somar meses repetiria os mesmos registros. Peça a evolução por mês ou selecione uma competência.",
                "reconhecido": recognized, "nao_entendido": text.leftovers(), "especificacao": None,
                "sugestoes": base.data.get("sugestoes") or []}
    if not spec["visual"]["tipo"]:
        spec["visual"]["tipo"] = default_visual(spec, base)
    if spec["visual"]["tipo"] in {"barras", "barras_horizontais", "rosca"} and not spec["visual"]["ordenar"] and spec["linhas"] and spec["linhas"][0] != "mes" \
            and not base.static_codes(spec["linhas"][0]):
        spec["visual"]["ordenar"] = "desc"
    if spec["linhas"] and base.dims[spec["linhas"][0]].get("muitos_valores") and not spec["visual"]["limite"] and spec["visual"]["tipo"] not in {"tabela", "mapa"}:
        spec["visual"]["limite"] = 15; spec["visual"]["ordenar"] = spec["visual"]["ordenar"] or "desc"
        assumptions.append("Muitas categorias: mostrei as 15 maiores (a tabela do bloco pode mostrar todas).")

    leftovers = text.leftovers({normalize(w) for w in base.data.get("palavras_neutras") or []})
    alternative = None if refine else _alternative_base(sentence, base)
    has_base_signal = any(item["tipo"] in {"medida", "linhas", "filtro"} for item in recognized)
    if alternative and not has_base_signal:
        return {"ok": False, "entendido": False, "error": "O pedido parece usar medidas de outra fonte. Confira a base antes de criar o gráfico.",
                "reconhecido": recognized, "nao_entendido": leftovers, "especificacao": None,
                "sugestoes": base.data.get("sugestoes") or [], "base_alternativa": alternative}
    try:
        normalized, notes = validate(spec)
    except ValueError as exc:
        return {"ok": False, "entendido": False, "error": str(exc), "reconhecido": recognized, "nao_entendido": leftovers, "especificacao": spec}
    if not recognized:
        return {"ok": False, "entendido": False, "error": "Não reconheci nenhum termo desta base.", "reconhecido": [], "nao_entendido": leftovers,
                "especificacao": None, "sugestoes": base.data.get("sugestoes") or [], "base_alternativa": alternative}
    assumptions.extend(notes)
    if base.data["carregador"].startswith("cnes_") and "mes" in normalized["linhas"] + normalized["colunas"]:
        assumptions.append("No CNES, cada competência é uma fotografia do cadastro; os meses mostram evolução e não devem ser somados.")
    elif "arquivo anual" in normalize(base.data.get("fonte", "")) and "mes" in normalized["linhas"] + normalized["colunas"]:
        assumptions.append(f"O arquivo da fonte é anual; o mês do gráfico representa {_lower(base.dims['mes']['rotulo'])}.")
    knowledge = {
        "fonte": base.data["fonte"],
        "local": base.data.get("rotulo_municipio") or base.dims["municipio"]["rotulo"],
        "tempo": base.dims.get("mes", {}).get("rotulo", "Período do arquivo"),
        "notas": [str(note).replace("{ano}", str(normalized["recorte"]["ano"])) for note in (base.data.get("notas") or [])[:3]],
    }
    return {"ok": True, "entendido": True, "especificacao": normalized, "reconhecido": recognized, "suposicoes": assumptions,
            "nao_entendido": leftovers, "cartao": describe(normalized, dictionaries), "dsl": to_dsl(normalized, dictionaries), "titulo": title(normalized, dictionaries),
            "explicacao_visual": _visual_explanation(normalized), "conhecimento": knowledge}


def default_visual(spec: dict[str, Any], base: Base) -> str:
    rows, cols = spec.get("linhas") or [], spec.get("colunas") or []
    if not rows:
        return "indicador"
    if rows[0] == "mes" or base.dims[rows[0]].get("temporal"):
        measures = spec.get("medidas") or []
        if len(measures) == 2 and not cols and len({base.measures[item].get("unidade", "") for item in measures}) == 2:
            return "combinado"
        return "linha"
    if rows == ["municipio"] and not cols and (spec.get("recorte") or {}).get("comparar") == "uf":
        return "mapa"
    if cols:
        return "barras"
    measure = base.measures[spec["medidas"][0]]
    dim = base.dims[rows[0]]
    if dim.get("poucos_valores") and measure["tipo"] == "soma" and spec.get("transformacao") in {"", None}:
        return "rosca"
    codes = base.static_codes(rows[0])
    if codes and len(codes) <= 8:
        return "barras"
    return "barras_horizontais"


def _visual_explanation(spec: dict[str, Any]) -> str:
    descriptions = {
        "indicador": "Resume a medida em um número sem comparação por categoria.",
        "linha": "Liga os pontos na ordem da dimensão para mostrar evolução.",
        "area": "Mostra a evolução preenchida; funciona melhor com uma sequência temporal.",
        "barras": "Compara os valores entre categorias no eixo horizontal.",
        "barras_horizontais": "Compara categorias com nomes longos ou muitos itens.",
        "barras_empilhadas": "Mostra o total de cada categoria dividido pelas séries.",
        "barras_100": "Normaliza cada barra em 100% para comparar a composição, não o volume absoluto.",
        "rosca": "Mostra a participação das categorias em um total; categorias demais dificultam a leitura.",
        "combinado": "Usa barras para a primeira medida e linha para a segunda; permite comparar unidades diferentes.",
        "mapa": "Distribui a medida pelos municípios da UF.",
        "tabela": "Mantém o detalhe numérico por linha e série.",
    }
    return descriptions.get(spec["visual"]["tipo"], "")


# ---------------------------------------------------------------------------
# Validador
# ---------------------------------------------------------------------------

def _clean_recorte(raw: dict[str, Any], base: Base) -> dict[str, Any]:
    uf = str(raw.get("uf") or "").upper()
    municipality = str(raw.get("municipio") or "")
    year = raw.get("ano")
    if uf not in tb.PREDEFINED_UF_CODES:
        raise ValueError("Escolha a UF do painel.")
    if not re.fullmatch(r"\d{6}", municipality) or municipality[:2] != tb.PREDEFINED_UF_CODES[uf]:
        raise ValueError("Escolha um município de residência da UF do painel.")
    first = int(base.data.get("primeiro_ano") or 2000)
    if not isinstance(year, int) or not first <= year <= time.localtime().tm_year:
        raise ValueError(f"A base {base.data['nome_curto']} está disponível a partir de {first}.")
    months = raw.get("meses") or list(range(1, 13))
    if not isinstance(months, list) or not months or not all(isinstance(m, int) and 1 <= m <= 12 for m in months):
        raise ValueError("Os meses do recorte são inválidos.")
    name = str(raw.get("municipio_nome") or "")[:100]
    compare = raw.get("comparar") or []
    if compare != "uf":
        if not isinstance(compare, list) or len(compare) > MAX_COMPARE:
            raise ValueError(f"Escolha até {MAX_COMPARE} municípios para comparar.")
        compare = [str(c) for c in compare]
        if not all(re.fullmatch(r"\d{6}", c) and c[:2] == tb.PREDEFINED_UF_CODES[uf] for c in compare):
            raise ValueError("Os municípios para comparar precisam ser da mesma UF.")
        compare = [c for c in dict.fromkeys(compare) if c != municipality]
    out = {"uf": uf, "municipio": municipality, "municipio_nome": name, "ano": year, "meses": sorted(set(months))}
    if compare:
        out["comparar"] = compare
        # Sem o município do painel: compara só os escolhidos (não vale para a UF inteira, que já o contém).
        if compare != "uf" and raw.get("incluir_principal") is False:
            out["incluir_principal"] = False
    return out


def validate(spec: Any) -> tuple[dict[str, Any], list[str]]:
    if not isinstance(spec, dict):
        raise ValueError("Especificação inválida.")
    base = get_base(spec.get("base"))
    notes: list[str] = []
    recorte = _clean_recorte(spec.get("recorte") or {}, base)
    rows = [d for d in (spec.get("linhas") or []) if isinstance(d, str)]
    cols = [d for d in (spec.get("colunas") or []) if isinstance(d, str)]
    for dim_id in rows + cols:
        if dim_id not in base.dims or not base.dims[dim_id].get("agrupa"):
            raise ValueError(f"O campo “{dim_id}” não existe nesta base para agrupar.")
    if len(rows) > 1 or len(cols) > 1:
        raise ValueError("Use no máximo um campo nas linhas e um nas colunas.")
    if rows and cols and rows[0] == cols[0]:
        cols = []
    if cols and not rows:
        rows, cols = cols, []
    measures = [m for m in (spec.get("medidas") or []) if isinstance(m, str)]
    if not measures:
        raise ValueError("Escolha pelo menos uma medida.")
    for measure in measures:
        if measure not in base.measures:
            raise ValueError(f"A medida “{measure}” não existe nesta base.")
    measures = list(dict.fromkeys(measures))
    wanted_visual = (spec.get("visual") or {}).get("tipo") if isinstance(spec.get("visual"), dict) else ""
    limit_measures = 6 if wanted_visual == "tabela" else 4
    if len(measures) > limit_measures:
        dropped = [base.measures[m]["rotulo"] for m in measures[limit_measures:]]
        notes.append(f"Um bloco {'de tabela ' if limit_measures == 6 else ''}mostra até {limit_measures} medidas; ficaram de fora: " + ", ".join(dropped) + ". Use outro bloco para elas.")
        measures = measures[:limit_measures]
    filters = []
    for item in spec.get("filtros") or []:
        if not isinstance(item, dict) or item.get("campo") not in base.dims:
            raise ValueError("Um dos filtros usa um campo que não existe nesta base.")
        dim_id = item["campo"]; dim = base.dims[dim_id]
        if base.is_interval(dim_id):
            low, high = item.get("min", 0), item.get("max", 200)
            if not isinstance(low, int) or not isinstance(high, int) or not 0 <= low <= high <= 200:
                raise ValueError(f"O intervalo do filtro de {_lower(dim['rotulo'])} é inválido.")
            filters.append({"campo": dim_id, "min": low, "max": high})
            start = dim.get("agrupada_a_partir_de")
            if start and (low >= start and low % 10 != 0 or start <= high < 200 and high % 10 != 9):
                notes.append(f"A partir de {start} anos a base pública agrupa as idades de 10 em 10 anos; usei as faixas inteiras que tocam o intervalo.")
            continue
        values = item.get("valores")
        if not isinstance(values, list) or not values or len(values) > 60:
            raise ValueError(f"O filtro de {_lower(dim['rotulo'])} está vazio ou grande demais.")
        values = [str(v) for v in values]
        allowed = base.static_codes(dim_id)
        if allowed is not None and not set(values) <= set(allowed):
            raise ValueError(f"O filtro de {_lower(dim['rotulo'])} tem uma categoria inválida.")
        if allowed is None and not all(re.fullmatch(r"[A-Za-z0-9_]{1,12}", v) for v in values):
            raise ValueError(f"O filtro de {_lower(dim['rotulo'])} tem um código inválido.")
        clean = {"campo": dim_id, "valores": values}
        if isinstance(item.get("rotulo"), str) and item["rotulo"].strip():
            clean["rotulo"] = item["rotulo"].strip()[:80]
        filters.append(clean)
    used = set(rows + cols)
    if "municipio" in used and recorte.get("comparar") == "uf" and not base.data.get("uf_inteira"):
        raise ValueError(f"A base {base.data['nome_curto']} compara até {MAX_COMPARE} municípios escolhidos; a UF inteira ainda não está disponível nela.")
    if "municipio" in used and not recorte.get("comparar"):
        raise ValueError("Para agrupar por município, escolha outros municípios em “Comparar” no recorte" + (" ou peça a UF inteira." if base.data.get("uf_inteira") else "."))
    for item in filters:
        if item["campo"] == "municipio" and not all(v[:2] == tb.PREDEFINED_UF_CODES[recorte["uf"]] for v in item["valores"]):
            raise ValueError("O filtro de município precisa usar municípios da UF do painel.")
    for measure in measures:
        info = base.measures[measure]
        if info["tipo"] == "taxa_populacao" and not used <= {"mes", "municipio"}:
            raise ValueError(f"{info['rotulo']} usa a população total do município como denominador: agrupe só por mês ou por município.")
        if info["tipo"] == "taxa_populacao" and filters:
            notes.append("O denominador é a população total do município, mesmo com filtros no numerador.")
    transform = spec.get("transformacao") or ""
    if transform not in TRANSFORMS:
        raise ValueError("Cálculo sobre a medida inválido.")
    first = base.measures[measures[0]]
    if transform in {"pct_total", "acumulado"} and first["tipo"] != "soma":
        raise ValueError(f"{TRANSFORMS[transform]} só vale para contagens e somas, não para {_lower(first['rotulo'])}.")
    if transform in {"variacao", "acumulado"} and not (rows and (rows[0] == "mes" or base.dims[rows[0]].get("temporal"))):
        raise ValueError(f"{TRANSFORMS[transform]} é calculado ao longo do tempo: agrupe as linhas por mês ou semana.")
    if transform == "pct_total" and not rows:
        raise ValueError("% do total precisa de um agrupamento nas linhas.")
    normalized = {"versao_spec": SPEC_VERSION, "base": base.id, "recorte": recorte, "linhas": rows, "colunas": cols,
                  "medidas": measures, "filtros": filters, "transformacao": transform, "visual": {}}
    base.source.validate(normalized, base, notes)
    visual = spec.get("visual") if isinstance(spec.get("visual"), dict) else {}
    kind = visual.get("tipo") if visual.get("tipo") in VISUALS else ""
    if not kind or (kind == "indicador" and rows):
        kind = default_visual(normalized, base)
    if kind not in {"indicador", "tabela"} and not rows:
        kind = "indicador"
    if kind == "rosca" and (cols or transform in {"variacao"}):
        kind = "barras"
    multi = [d for d in rows + cols if base.dims[d].get("derivada") == "lista"]
    if multi and (kind in {"rosca", "barras_100"} or transform == "pct_total"):
        # Uma ficha pode marcar várias categorias: partes de um todo enganariam.
        notes.append(f"Em {_lower(base.dims[multi[0]]['rotulo'])} uma notificação pode ter mais de uma marcação, então as partes não somam o total; mostrei barras com a contagem de cada uma.")
        kind = "barras_horizontais" if kind in {"rosca", "barras_100"} else kind
        if transform == "pct_total":
            transform = ""
            normalized["transformacao"] = ""
    if kind in {"barras_empilhadas", "barras_100"} and not cols:
        notes.append("Barras empilhadas precisam de colunas (as partes de cada barra); mostrei barras simples.")
        kind = "barras"
    if kind == "barras_100" and base.measures[measures[0]]["tipo"] != "soma":
        notes.append("Barras 100% só fazem sentido para contagens; mostrei barras empilhadas.")
        kind = "barras_empilhadas"
    if kind == "mapa" and (rows != ["municipio"] or cols):
        notes.append("O mapa mostra uma medida por município: agrupe as linhas por município e não use colunas. Mostrei barras horizontais.")
        kind = "barras_horizontais"
    if kind == "combinado" and (len(measures) < 2 or cols):
        notes.append("O gráfico combinado usa duas medidas e nenhuma coluna; mostrei barras.")
        kind = "barras"
    order = visual.get("ordenar") if visual.get("ordenar") in {"desc", "asc", ""} else ""
    limit = visual.get("limite") if isinstance(visual.get("limite"), int) and 0 <= visual.get("limite") <= 50 else 0
    if kind == "mapa":
        limit = 0  # o mapa mostra todos os municípios
    highlight = visual.get("destaque") if visual.get("destaque") in HIGHLIGHTS else ""
    if highlight == "meta" and not any(base.measures[m].get("meta") for m in measures):
        highlight = "calor"
    normalized["visual"] = {"tipo": kind, "ordenar": order, "limite": limit, "destaque": highlight}
    return normalized, notes


# ---------------------------------------------------------------------------
# Descrição para o cartão "Entendi assim" e linguagem simplificada
# ---------------------------------------------------------------------------

def _interval_text(low: int, high: int) -> str:
    if high >= 200:
        return f"{low} anos ou mais"
    if low == high:
        return "menores de 1 ano" if low == 0 else f"{low} anos"
    if low == 0:
        return "até 1 ano" if high == 1 else f"até {high} anos"
    return f"{low} a {high} anos"


def _filter_text(base: Base, item: dict[str, Any], dictionaries: dict[str, Any]) -> str:
    if base.is_interval(item["campo"]):
        return _interval_text(item["min"], item["max"])
    if item.get("rotulo"):
        return item["rotulo"]
    labels = base.labels(item["campo"], dictionaries)
    names = [labels.get(v, v) for v in item["valores"]]
    return ", ".join(names[:8]) + (f" e mais {len(names) - 8}" if len(names) > 8 else "")


def _period_text(recorte: dict[str, Any]) -> str:
    months = recorte["meses"]
    if months == list(range(months[0], months[-1] + 1)) and len(months) > 1:
        return f"{MONTHS_SHORT[months[0]-1]}–{MONTHS_SHORT[months[-1]-1]}/{recorte['ano']}"
    return ", ".join(MONTHS_SHORT[m - 1] for m in months) + f"/{recorte['ano']}"


def _measure_label(base: Base, measure: str, transform: str) -> str:
    label = base.measures[measure]["rotulo"]
    return f"{label} · {TRANSFORM_SUFFIX[transform]}" if transform else label


def describe(spec: dict[str, Any], dictionaries: dict[str, Any]) -> list[dict[str, str]]:
    base = get_base(spec["base"])
    recorte = spec["recorte"]
    lines = [
        {"rotulo": "Base", "valor": f"{base.name} · {base.data['fonte']}"},
        {"rotulo": "Município", "valor": f"{recorte.get('municipio_nome') or recorte['municipio']} · {recorte['uf']}"
                                          + ((" · comparando com todos os municípios da UF" if recorte.get("comparar") == "uf" else (f" · comparando só {len(recorte['comparar'])} municípios escolhidos (sem este)" if recorte.get("incluir_principal") is False else f" · comparando com mais {len(recorte['comparar'])}")) if recorte.get("comparar") and "municipio" in spec["linhas"] + spec["colunas"] else "")},
        {"rotulo": "Período", "valor": _period_text(recorte)},
        {"rotulo": "Medidas", "valor": "; ".join(base.measures[m]["rotulo"] for m in spec["medidas"])},
    ]
    if spec.get("transformacao"):
        lines.append({"rotulo": "Cálculo", "valor": TRANSFORMS[spec["transformacao"]]})
    if spec["linhas"]:
        lines.append({"rotulo": "Linhas", "valor": base.dims[spec["linhas"][0]]["rotulo"]})
    if spec["colunas"]:
        lines.append({"rotulo": "Colunas / séries", "valor": base.dims[spec["colunas"][0]]["rotulo"]})
    for item in spec["filtros"]:
        lines.append({"rotulo": f"Filtro · {base.dims[item['campo']]['rotulo']}", "valor": _filter_text(base, item, dictionaries)})
    for measure in spec["medidas"]:
        info = base.measures[measure]
        if info.get("meta"):
            lines.append({"rotulo": "Regra", "valor": (info.get("nota") or "")[:160] or f"meta {info['meta']}"})
        elif info["tipo"] in {"proporcao", "razao"}:
            lines.append({"rotulo": "Regra", "valor": f"{info['rotulo']}: {info.get('rotulo_num', 'numerador')} ÷ {info.get('rotulo_den', 'total')} × {info.get('fator', 100):,}".replace(",", ".")})
        elif info["tipo"] == "taxa_populacao":
            lines.append({"rotulo": "Regra", "valor": f"{base.data['unidade_contagem']} ÷ população residente (IBGE) × {info['fator']:,}".replace(",", ".")})
    visual = spec["visual"]
    extra = []
    if visual.get("ordenar") == "desc": extra.append("maiores primeiro")
    if visual.get("limite"): extra.append(f"top {visual['limite']}")
    lines.append({"rotulo": "Visual", "valor": VISUALS[visual["tipo"]] + (f" ({', '.join(extra)})" if extra else "")})
    return lines


def _town_names(uf: str, codes: list[str]) -> list[str]:
    names = {m["code"]: m["name"] for m in _municipalities(uf)}
    return [names.get(c, c) for c in codes]


def to_dsl(spec: dict[str, Any], dictionaries: dict[str, Any]) -> str:
    base = get_base(spec["base"])
    recorte = spec["recorte"]
    out = [f"base      {base.data['nome_curto']} · {recorte['uf']}",
           f"local     {recorte.get('municipio_nome') or recorte['municipio']}",
           *([f"comparar  {'UF inteira' if recorte['comparar'] == 'uf' else ('só ' if recorte.get('incluir_principal') is False else '') + ', '.join(_town_names(recorte['uf'], recorte['comparar']))}"] if recorte.get("comparar") and "municipio" in spec["linhas"] + spec["colunas"] else []),
           f"período   {_period_text(recorte)}"]
    if spec["linhas"]: out.append(f"linhas    {base.dims[spec['linhas'][0]]['rotulo']}")
    if spec["colunas"]: out.append(f"colunas   {base.dims[spec['colunas'][0]]['rotulo']}")
    out.append("medidas   " + "; ".join(base.measures[m]["rotulo"] for m in spec["medidas"]))
    if spec.get("transformacao"): out.append(f"cálculo   {TRANSFORMS[spec['transformacao']].lower()}")
    for item in spec["filtros"]:
        out.append(f"filtro    {base.dims[item['campo']]['rotulo']}: {_filter_text(base, item, dictionaries)}")
    visual = spec["visual"]
    tail = []
    if visual.get("ordenar") == "desc": tail.append("maiores primeiro")
    if visual.get("limite"): tail.append(f"top {visual['limite']}")
    out.append("visual    " + VISUALS[visual["tipo"]].lower() + (", " + ", ".join(tail) if tail else ""))
    return "\n".join(out)


DSL_KEYS = {"base": "base", "local": "local", "municipio": "local", "comparar": "comparar", "periodo": "periodo", "linhas": "linhas", "linha": "linhas",
            "colunas": "colunas", "coluna": "colunas", "series": "colunas", "medidas": "medidas", "medida": "medidas",
            "calculo": "calculo", "filtro": "filtro", "visual": "visual"}


def _match_label(text: str, options: dict[str, list[str]]) -> str | None:
    """Encontra a opção cujo rótulo, id ou apelido bate com o texto (sem acento e sem caixa)."""
    wanted = normalize(text)
    for key, names in options.items():
        if wanted in {normalize(n) for n in names if n}:
            return key
    for key, names in options.items():  # aceita começo do rótulo ("doses" -> "Doses aplicadas")
        if any(normalize(n).startswith(wanted) for n in names if n) and len(wanted) >= 4:
            return key
    return None


def _parse_period(text: str, year_default: int) -> tuple[list[int], int]:
    value = normalize(text.replace("–", "-").replace("—", "-").replace(" a ", "-")).replace(" ", "")
    match = re.search(r"/(\d{4})$", value)
    year = int(match.group(1)) if match else year_default
    value = re.sub(r"/\d{4}$", "", value)
    if re.fullmatch(r"\d{4}", value):
        return list(range(1, 13)), int(value)
    months: list[int] = []
    for part in [p for p in re.split(r",", value) if p]:
        bounds = [b for b in part.split("-") if b]
        idx = [MONTHS_SHORT.index(b[:3]) + 1 for b in bounds if b[:3] in MONTHS_SHORT]
        if len(idx) == 2 and idx[0] <= idx[1]:
            months.extend(range(idx[0], idx[1] + 1))
        elif len(idx) == 1:
            months.append(idx[0])
        else:
            raise ValueError(f"não reconheci o período “{text}” (use, por exemplo, jan–jun/2026)")
    return sorted(set(months)), year


def parse_dsl(payload: dict[str, Any]) -> dict[str, Any]:
    """Linguagem simplificada (o texto do cartão) de volta para uma especificação validada."""
    raw = str(payload.get("texto") or "")
    if not raw.strip() or len(raw) > 3000:
        raise ValueError("Escreva a especificação na linguagem simplificada (até 3.000 caracteres).")
    current = payload.get("especificacao") if isinstance(payload.get("especificacao"), dict) else {}
    base = get_base(current.get("base") or payload.get("base"))
    recorte = dict(_clean_recorte(current.get("recorte") or payload.get("recorte") or {}, base))
    lines = []
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip() or line.strip().startswith("#"):
            continue
        match = re.match(r"\s*([A-Za-zÀ-ú]+)\s*:?\s+(.*)$", line)
        key = DSL_KEYS.get(normalize(match.group(1))) if match else None
        if not key:
            raise ValueError(f"Linha {number}: comece com uma palavra-chave (base, local, comparar, período, linhas, colunas, medidas, cálculo, filtro, visual).")
        lines.append((number, key, match.group(2).strip()))
    for number, key, value in lines:
        if key == "base":
            chosen = next((b for b in all_bases() if normalize(value).startswith(normalize(b.data["nome_curto"])) or normalize(value) in {normalize(b.id), normalize(b.name)}), None)
            if not chosen:
                raise ValueError(f"Linha {number}: não reconheci a base “{value}”.")
            base = chosen
    dictionaries = base.source.dictionaries(recorte)
    spec = {"versao_spec": SPEC_VERSION, "base": base.id, "recorte": recorte, "linhas": [], "colunas": [], "medidas": [], "filtros": [],
            "transformacao": "", "visual": {"tipo": "", "ordenar": "", "limite": 0, "destaque": (current.get("visual") or {}).get("destaque", "")}}
    dims = {d: [info["rotulo"], d, *(info.get("apelidos") or [])] for d, info in base.dims.items()}
    measures = {m: [info["rotulo"], info["rotulo"].replace(" (%)", ""), m, *(info.get("frases") or [])] for m, info in base.measures.items()}
    try:
        for number, key, value in lines:
            if key == "base":
                continue
            if key == "local":
                name = value.split("·")[0].strip()
                found = next((m for m in _municipalities(recorte["uf"]) if normalize(m["name"]) == normalize(name)), None)
                if not found:
                    raise ValueError(f"não encontrei o município “{name}” em {recorte['uf']}")
                spec["recorte"].update(municipio=found["code"], municipio_nome=found["name"])
            elif key == "comparar":
                if normalize(value) in {"uf inteira", "uf", "todos", "todos os municipios"}:
                    spec["recorte"]["comparar"] = "uf"
                    continue
                towns = {normalize(m["name"]): m["code"] for m in _municipalities(recorte["uf"])}
                codes = []
                exclusive = re.match(r"\s*(só|so|apenas|somente)\s+", value, re.I)
                if exclusive:
                    value = value[exclusive.end():]
                    spec["recorte"]["incluir_principal"] = False
                for name in [v.strip() for v in re.split(r",| e ", value) if v.strip()]:
                    if normalize(name) not in towns:
                        raise ValueError(f"não encontrei o município “{name}” em {recorte['uf']}")
                    codes.append(towns[normalize(name)])
                spec["recorte"]["comparar"] = codes
            elif key == "periodo":
                months, year = _parse_period(value, recorte["ano"])
                spec["recorte"].update(meses=months, ano=year)
            elif key in {"linhas", "colunas"}:
                dim = _match_label(value, {d: n for d, n in dims.items() if base.dims[d].get("agrupa")})
                if not dim:
                    raise ValueError(f"não reconheci o campo “{value}”")
                spec[key] = [dim]
            elif key == "medidas":
                for part in [p.strip() for p in re.split(r";", value) if p.strip()]:
                    measure = _match_label(part, measures)
                    if not measure:
                        raise ValueError(f"não reconheci a medida “{part}”")
                    spec["medidas"].append(measure)
            elif key == "calculo":
                transform = _match_label(value, {k: [v, k] for k, v in TRANSFORMS.items() if k})
                if not transform and normalize(value) not in {"nenhum", "nenhuma"}:
                    raise ValueError(f"não reconheci o cálculo “{value}”")
                spec["transformacao"] = transform or ""
            elif key == "filtro":
                if ":" not in value:
                    raise ValueError("use “filtro Campo: valor, valor”")
                field_text, values_text = value.split(":", 1)
                dim = _match_label(field_text, dims)
                if not dim:
                    raise ValueError(f"não reconheci o campo “{field_text.strip()}”")
                if base.is_interval(dim):
                    nums = [int(n) for n in re.findall(r"\d+", values_text)]
                    text = normalize(values_text)
                    if "ou mais" in text and nums:
                        low, high = nums[0], 200
                    elif text.startswith("ate") and nums:
                        low, high = 0, nums[0]
                    elif "menores de 1" in text:
                        low, high = 0, 0
                    elif len(nums) >= 2:
                        low, high = nums[0], nums[1]
                    elif len(nums) == 1:
                        low = high = nums[0]
                    else:
                        raise ValueError(f"não entendi o intervalo “{values_text.strip()}”")
                    spec["filtros"].append({"campo": dim, "min": low, "max": high})
                    continue
                labels = base.labels(dim, dictionaries)
                terms = base.dims[dim].get("termos") or []
                codes: list[str] = []
                names: list[str] = []
                whole = values_text.strip()
                term = next((t for t in terms if t.get("rotulo") and normalize(t["rotulo"]) == normalize(whole)), None)
                parts = [whole] if term else [p.strip() for p in values_text.split(",") if p.strip()]
                for part in parts:
                    term = next((t for t in terms if normalize(part) in {normalize(t.get("rotulo") or ""), *[normalize(f) for f in t["frases"]]}), None)
                    if term:
                        codes.extend(c for c in _term_codes(term, dictionaries, base.dims[dim]) if c not in codes)
                        if term.get("rotulo"): names.append(term["rotulo"])
                        continue
                    code = next((c for c, label in labels.items() if normalize(label) == normalize(part) or c == part), None)
                    if code is None:
                        raise ValueError(f"não reconheci “{part}” em {_lower(base.dims[dim]['rotulo'])}")
                    if code not in codes:
                        codes.append(code)
                item = {"campo": dim, "valores": codes}
                if names and len(names) == len(parts):
                    item["rotulo"] = " + ".join(names)[:80]
                spec["filtros"] = [f for f in spec["filtros"] if f["campo"] != dim] + [item]
            elif key == "visual":
                pieces = [normalize(p) for p in value.split(",")]
                kind = _match_label(pieces[0], {k: [v, k] for k, v in VISUALS.items()})
                if not kind:
                    raise ValueError(f"não reconheci o visual “{value.split(',')[0].strip()}”")
                spec["visual"]["tipo"] = kind
                for piece in pieces[1:]:
                    if "maiores" in piece: spec["visual"]["ordenar"] = "desc"
                    elif "menores" in piece: spec["visual"]["ordenar"] = "asc"
                    top = re.search(r"top (\d+)", piece)
                    if top: spec["visual"]["limite"] = int(top.group(1))
    except ValueError as exc:
        raise ValueError(f"Linha {number}: {exc}.") from None
    if not spec["medidas"]:
        spec["medidas"] = [base.default_measure()]
    normalized, notes = validate(spec)
    return {"ok": True, "especificacao": normalized, "titulo": title(normalized, dictionaries), "dsl": to_dsl(normalized, dictionaries), "notas": notes}


def title(spec: dict[str, Any], dictionaries: dict[str, Any]) -> str:
    base = get_base(spec["base"])
    names = [_measure_label(base, m, spec.get("transformacao") or "" if i == 0 else "").replace(" (%)", "") for i, m in enumerate(spec["medidas"][:3])]
    rest = [n if n.startswith("%") else _lower(n) for n in names[1:]]
    measure = names[0] if not rest else ", ".join([names[0], *rest[:-1]]) + " e " + rest[-1]
    parts = [measure]
    for item in spec["filtros"]:
        if item["campo"] == "mes":
            continue
        text = _filter_text(base, item, dictionaries)
        parts.append(text if len(text) < 48 or item.get("rotulo") else f"{len(item['valores'])} {base.dims[item['campo']]['rotulo'].lower()}")
    dims = [_lower(base.dims[d]["rotulo"]) for d in spec["linhas"] + spec["colunas"]]
    return " · ".join(parts) + (" por " + " e ".join(dims) if dims else "")


# ---------------------------------------------------------------------------
# Motor: especificação validada -> resultado
# ---------------------------------------------------------------------------

class Calc:
    """Estado de um cálculo, compartilhado com as medidas especiais da fonte."""

    def __init__(self, base: Base, spec: dict[str, Any], ctx: dict[str, Any]):
        self.base, self.spec, self.ctx = base, spec, ctx
        self.facts = ctx["facts"]
        self.rows_dim = spec["linhas"][0] if spec["linhas"] else None
        self.cols_dim = spec["colunas"][0] if spec["colunas"] else None
        self.filters = spec["filtros"]
        self.month_filter = next((set(int(v) for v in f["valores"]) for f in self.filters if f["campo"] == "mes"), None)
        self.months_in_scope = [m for m in ctx["published"] if self.month_filter is None or m in self.month_filter]
        self.groups: dict[tuple, dict[str, int]] = {}
        self.town_filter = next((set(f["valores"]) for f in self.filters if f["campo"] == "municipio"), None)

    def passes(self, fact: tuple) -> bool:
        return self.base.passes(fact, self.filters)

    def municipalities_for(self, row_code: str, col_code: str, ignore_dims: bool = False) -> list[str]:
        """Municípios que entram numa célula (para nascidos vivos e população, que vêm por município)."""
        if not ignore_dims and self.rows_dim == "municipio":
            return [row_code]
        if not ignore_dims and self.cols_dim == "municipio":
            return [col_code]
        return [m for m in self.ctx["municipios"] if self.town_filter is None or m in self.town_filter]


PANEL_FILTER_FIELD = re.compile(r"[a-z_]{2,30}")
MAX_PANEL_FILTERS = 12


def _clean_panel_filters(raw: Any) -> list[dict[str, Any]]:
    """Filtros cruzados do painel: categorias clicadas em outro bloco."""
    if not raw:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_PANEL_FILTERS:
        raise ValueError("Os filtros do painel são inválidos.")
    clean = []
    for item in raw:
        if not isinstance(item, dict) or not PANEL_FILTER_FIELD.fullmatch(str(item.get("campo") or "")):
            raise ValueError("Um filtro do painel usa um campo inválido.")
        values = item.get("valores")
        if not isinstance(values, list) or not 1 <= len(values) <= 20 or not all(re.fullmatch(r"[A-Za-z0-9_]{1,12}", str(v)) for v in values):
            raise ValueError("Um filtro do painel tem valores inválidos.")
        base_id = str(item.get("base") or "")
        if base_id:
            get_base(base_id)
        clean.append({"campo": item["campo"], "valores": [str(v) for v in values], "rotulo": str(item.get("rotulo") or "")[:80], **({"base": base_id} if base_id else {})})
    return clean


def _apply_panel_filters(spec: dict[str, Any], panel_filters: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict], list[dict]]:
    """Aplica cada filtro do painel que a especificação aceitar; os outros ficam de fora com aviso."""
    base = get_base(spec["base"])
    applied, ignored = [], []
    current = spec
    for item in panel_filters:
        if item.get("base") and item["base"] != base.id and item["campo"] != "municipio":
            ignored.append({**item, "motivo": "o filtro pertence a outra base de dados"})
            continue
        if item["campo"] not in base.dims or base.is_interval(item["campo"]):
            ignored.append({**item, "motivo": "este campo não existe nesta base"})
            continue
        if all(base.measures[m].get("ignora_filtros") for m in current["medidas"]) and item["campo"] != "mes":
            ignored.append({**item, "motivo": "a medida deste bloco não tem esse detalhamento"})
            continue
        candidate = json.loads(json.dumps(current))
        own = next((f for f in candidate["filtros"] if f["campo"] == item["campo"]), None)
        if own and "valores" in own:
            values = [v for v in own["valores"] if v in item["valores"]]
            if not values:
                ignored.append({**item, "motivo": "o bloco já tem outro valor neste campo"})
                continue
            own["valores"] = values
            own.pop("rotulo", None)
        else:
            candidate["filtros"].append({"campo": item["campo"], "valores": item["valores"]})
        try:
            current, _notes = validate(candidate)
            applied.append(item)
        except ValueError as exc:
            ignored.append({**item, "motivo": str(exc)})
    return current, applied, ignored


def _towns_for(spec: dict[str, Any], base: Base, progress=None) -> list[str]:
    """Municípios que o bloco precisa ler: o do recorte, os de comparação (com agrupamento por
    município) ou os escolhidos num filtro de município (por exemplo, um clique no mapa)."""
    recorte = spec["recorte"]
    town_filter = next((f["valores"] for f in spec["filtros"] if f["campo"] == "municipio"), None)
    if "municipio" in spec["linhas"] + spec["colunas"]:
        compare = recorte.get("comparar") or []
        main = [] if recorte.get("incluir_principal") is False else [recorte["municipio"]]
        towns = base.source.all_municipalities(recorte, progress) if compare == "uf" else [*main, *compare]
        return [t for t in towns if town_filter is None or t in town_filter] or towns
    if town_filter:
        return list(dict.fromkeys(town_filter))[:MAX_COMPARE * 3]
    return [recorte["municipio"]]


def run(payload: dict[str, Any], progress=None) -> dict[str, Any]:
    spec, notes = validate(payload.get("especificacao"))
    base = get_base(spec["base"])
    panel_filters = _clean_panel_filters(payload.get("filtros_painel"))
    stored_spec = spec
    applied, ignored = [], []
    if panel_filters:
        spec, applied, ignored = _apply_panel_filters(spec, panel_filters)
    recorte = spec["recorte"]
    if not recorte.get("municipio_nome"):
        recorte["municipio_nome"] = _municipality_name(recorte["uf"], recorte["municipio"])
        stored_spec["recorte"]["municipio_nome"] = recorte["municipio_nome"]
    started = time.time()
    towns = _towns_for(spec, base, progress)
    ctx = base.source.load(recorte, spec, base, notes, progress, towns)
    ctx["started"] = started
    ctx["municipios"] = towns
    ctx.setdefault("dictionaries", {})["municipios"] = {m["code"]: m["name"] for m in _municipalities(recorte["uf"])}
    if any(base.measures[m]["tipo"] == "taxa_populacao" for m in spec["medidas"]):
        if progress: progress("Consultando a população do IBGE")
        ctx["populacao"] = population(recorte, towns, notes)
    if progress: progress("Agrupando e calculando")
    result = _compute(base, spec, ctx, notes)
    # Indicador (sem agrupamento): também a série mensal, para a minilinha do cartão.
    if not spec["linhas"] and not spec["colunas"] and len(ctx["published"]) > 1:
        monthly_spec = json.loads(json.dumps(spec))
        monthly_spec["linhas"] = ["mes"]
        monthly_spec["transformacao"] = ""
        monthly_spec["visual"] = {"tipo": "linha", "ordenar": "", "limite": 0}
        try:
            monthly = _compute(base, validate(monthly_spec)[0], ctx, [])
            measure = spec["medidas"][0]
            result["serie"] = [{"mes": int(cell["linha"]), "valor": cell["valores"].get(measure)} for cell in monthly["celulas"]]
        except ValueError:
            pass
    result["especificacao"] = stored_spec
    if panel_filters:
        # Texto, título e cartão descrevem o bloco em si, sem os filtros passageiros do painel.
        dictionaries = ctx.get("dictionaries") or {}
        result.update(titulo=title(stored_spec, dictionaries), dsl=to_dsl(stored_spec, dictionaries), cartao=describe(stored_spec, dictionaries))
    result["filtros_painel"] = {"aplicados": applied, "ignorados": ignored}
    if ignored:
        result["notas"].insert(0, "Filtro do painel que não vale para este bloco: " + "; ".join(f"{i.get('rotulo') or i['campo']} ({i['motivo']})" for i in ignored))
    return result


def _compute(base: Base, spec: dict[str, Any], ctx: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    calc = Calc(base, spec, ctx)
    notes = list(notes)
    dictionaries = ctx.get("dictionaries") or {}
    rows_dim, cols_dim = calc.rows_dim, calc.cols_dim
    measures = spec["medidas"]
    infos = {m: base.measures[m] for m in measures}
    proportions = {m: info for m, info in infos.items() if info["tipo"] in {"proporcao", "razao"}}
    # Contagens com condição ("onde"): ex. confirmados = classificação confirmada; óbitos = evolução óbito.
    # Com "valor", soma um número da ficha (ex.: contatos examinados) em vez de contar fichas.
    conditional = {m: info.get("onde") for m, info in infos.items() if info.get("onde") or info.get("valor")}
    index = base.index

    def amount(fact, name, weight):
        return fact[index[name]] if name else weight

    def proportion_flags(fact, info):
        if info["tipo"] == "razao":  # numerador e denominador independentes (ex.: sífilis congênita ÷ em gestantes)
            return base.matches_all(fact, info.get("denominador")), base.matches_all(fact, info.get("numerador")), True
        in_den = not base.matches(fact, info.get("exclui")) and base.matches_all(fact, info.get("denominador"))
        in_num = base.matches_all(fact, info.get("numerador")) if info.get("numerador") or not info.get("valor_numerador") else True
        return in_den, in_num, False
    restrict = base.source.fact_filter(spec, base)
    allowed = {f["campo"]: set(f["valores"]) for f in calc.filters if "valores" in f}
    pop = ctx.get("populacao")

    groups = calc.groups
    for fact in calc.facts:
        if not calc.passes(fact) or (restrict and not restrict(fact)):
            continue
        weight = fact[-1]
        row_keys = base.keys(fact, rows_dim)
        col_keys = base.keys(fact, cols_dim)
        if rows_dim in allowed:
            row_keys = [k for k in row_keys if k in allowed[rows_dim]]
        if cols_dim in allowed:
            col_keys = [k for k in col_keys if k in allowed[cols_dim]]
        flags = {m: proportion_flags(fact, info) for m, info in proportions.items()}
        hits = [m for m, conds in conditional.items() if base.matches_all(fact, conds)]
        for row_key in row_keys:
            for col_key in col_keys:
                bucket = groups.setdefault((row_key, col_key), {"w": 0})
                bucket["w"] += weight
                for m in hits:
                    bucket[m + ":s"] = bucket.get(m + ":s", 0) + amount(fact, infos[m].get("valor"), weight)
                for m, (in_den, in_num, independent) in flags.items():
                    info = proportions[m]
                    if in_den:
                        bucket[m + ":d"] = bucket.get(m + ":d", 0) + amount(fact, info.get("valor_denominador"), weight)
                    if in_num and (in_den or independent):
                        bucket[m + ":n"] = bucket.get(m + ":n", 0) + amount(fact, info.get("valor_numerador"), weight)
    if len(groups) > MAX_GROUPS:
        raise ValueError("O resultado tem categorias demais. Use um filtro ou um agrupamento menor.")

    def expected(dim_id: str | None) -> list[str]:
        if dim_id is None:
            return []
        if dim_id == "mes" or base.dims[dim_id].get("tipo") == "mes":
            return [str(m) for m in calc.months_in_scope]
        if str(base.dims[dim_id].get("derivada", "")).startswith("plugin:"):
            codes = base.static_codes(dim_id) or []
            return [c for c in codes if dim_id not in allowed or c in allowed[dim_id]]
        return []
    row_keys = sorted({k[0] for k in groups} | set(expected(rows_dim)), key=lambda c: base.sort_key(rows_dim, c)) if rows_dim else [""]
    col_keys = sorted({k[1] for k in groups} | set(expected(cols_dim)), key=lambda c: base.sort_key(cols_dim, c)) if cols_dim else [""]

    def rnd(value, measure):
        return None if value is None else round(value, infos[measure].get("casas", 1))

    def from_buckets(measure: str, buckets: list[dict], towns: list[str] | None = None) -> Any:
        info = infos[measure]
        total = sum(b.get(measure + ":s", 0) for b in buckets) if info.get("onde") or info.get("valor") else sum(b.get("w", 0) for b in buckets)
        if info["tipo"] == "soma":
            if info.get("fator"):  # ex.: horas ÷ 40 = profissionais equivalentes a 40 h semanais
                return rnd(total * info["fator"], measure)
            return rnd(total, measure) if isinstance(total, float) else total
        if info["tipo"] in {"proporcao", "razao"}:
            den = sum(b.get(measure + ":d", 0) for b in buckets); num = sum(b.get(measure + ":n", 0) for b in buckets)
            return rnd(info.get("fator", 100) * num / den, measure) if den else None
        if info["tipo"] == "taxa_populacao":
            people = pop_for(towns)
            return rnd(total / people * info["fator"], measure) if people else None
        return None

    def pop_for(towns) -> int:
        return sum((pop or {}).get(t, 0) for t in (towns if towns is not None else calc.municipalities_for("", "", ignore_dims=True)))

    def value(measure: str, row_code: str, col_code: str):
        info = infos[measure]
        if info["tipo"] == "especial":
            return base.source.special(calc, info["calculo"], row_code, col_code)
        return from_buckets(measure, [groups.get((row_code, col_code), {})], calc.municipalities_for(row_code, col_code))

    cells = [{"linha": r, "coluna": c, "valores": {m: value(m, r, c) for m in measures}} for r in row_keys for c in col_keys]

    # Contagens com condição criam categorias vazias (ex.: "menor de 1 ano" entre gestantes, que só
    # existe na ficha da criança). Some com linhas/colunas zeradas, exceto em tempo e listas fixas.
    def droppable(dim_id):
        if not dim_id or not all(infos[m]["tipo"] == "soma" for m in measures):
            return False
        dim = base.dims[dim_id]
        return dim.get("tipo") != "mes" and not dim.get("temporal") and not str(dim.get("derivada", "")).startswith("plugin:")
    for axis, dim_id in (("linha", rows_dim), ("coluna", cols_dim)):
        if droppable(dim_id):
            keep = {c[axis] for c in cells if any(c["valores"][m] for m in measures)}
            if keep:
                cells = [c for c in cells if c[axis] in keep]
                if axis == "linha":
                    row_keys = [r for r in row_keys if r in keep]
                else:
                    col_keys = [k for k in col_keys if k in keep]

    row_totals: dict[str, dict] = {}
    if cols_dim:
        for r in row_keys:
            row_totals[r] = {m: (None if infos[m]["tipo"] == "especial" else from_buckets(m, [groups.get((r, c), {}) for c in col_keys])) for m in measures}
    grand: dict[str, Any] = {}
    components: dict[str, Any] = {}
    all_buckets = [groups.get((r, c), {}) for r in row_keys for c in col_keys]
    for m in measures:
        info = infos[m]
        if info["tipo"] == "especial":
            grand[m] = base.source.special_total(calc, info["calculo"])
            comp = base.source.components(calc, info["calculo"])
            if comp:
                components[m] = comp
        else:
            # Com dimensão derivada de várias categorias (vacina do indicador) a soma das linhas conta uma dose mais de uma vez.
            multi = any(base.is_multi(d) for d in (rows_dim, cols_dim) if d)
            grand[m] = None if multi and info["tipo"] == "soma" and rows_dim else from_buckets(m, all_buckets)
            if not rows_dim and not cols_dim:
                bucket = groups.get(("", ""), {})
                if info["tipo"] in {"proporcao", "razao"}:
                    components[m] = {"num": bucket.get(m + ":n", 0), "den": bucket.get(m + ":d", 0), "rotulo_num": info.get("rotulo_num", ""), "rotulo_den": info.get("rotulo_den", "")}
                elif info["tipo"] == "taxa_populacao" and pop_for(None):
                    components[m] = {"num": bucket.get(m + ":s", 0) if info.get("onde") or info.get("valor") else bucket.get("w", 0), "den": pop_for(None), "rotulo_num": info.get("rotulo_num") or base.data["unidade_contagem"], "rotulo_den": "habitantes"}

    # Cálculos sobre a medida: % do total, variação mensal, acumulado.
    transform = spec.get("transformacao") or ""
    measure_meta = []
    for m in measures:
        info = infos[m]
        meta = {"id": m, "label": info["rotulo"], "unit": info.get("unidade", ""), "decimals": info.get("casas", 0)}
        applies = transform and (transform == "variacao" or info["tipo"] == "soma")
        if applies:
            for c in col_keys:
                series = [next(cell for cell in cells if cell["linha"] == r and cell["coluna"] == c) for r in row_keys]
                raw = [cell["valores"][m] for cell in series]
                if transform == "pct_total":
                    total = sum(v or 0 for v in raw)
                    new = [round(100 * (v or 0) / total, 1) if total else None for v in raw]
                elif transform == "acumulado":
                    running, new = 0, []
                    for v in raw:
                        running += v or 0
                        new.append(running)
                else:
                    new = [None] + [round(100 * (cur - prev) / prev, 1) if (cur is not None and prev) else None for prev, cur in zip(raw, raw[1:])]
                for cell, v in zip(series, new):
                    cell["valores"][m] = v
            meta["label"] = _measure_label(base, m, transform)
            if transform in {"pct_total", "variacao"}:
                meta.update(unit="%", decimals=1)
                grand[m] = 100.0 if transform == "pct_total" else None
                for r in row_totals:
                    row_totals[r][m] = None
        measure_meta.append(meta)

    # Ordenação e limite (só para a lista de linhas; colunas mantêm a ordem natural).
    visual = spec["visual"]
    order_measure = measures[0]
    if visual.get("ordenar") in {"desc", "asc"} and rows_dim and rows_dim != "mes" and not base.dims[rows_dim].get("temporal"):
        def row_score(code):
            if cols_dim:
                v = row_totals.get(code, {}).get(order_measure)
                if v is None:
                    v = sum((cell["valores"].get(order_measure) or 0) for cell in cells if cell["linha"] == code)
            else:
                v = next((cell["valores"].get(order_measure) for cell in cells if cell["linha"] == code), None)
            return v if v is not None else -1
        row_keys = sorted(row_keys, key=row_score, reverse=visual["ordenar"] == "desc")
    hidden = 0
    if visual.get("limite") and rows_dim and len(row_keys) > visual["limite"]:
        hidden = len(row_keys) - visual["limite"]
        row_keys = row_keys[:visual["limite"]]
        kept = set(row_keys)
        cells = [cell for cell in cells if cell["linha"] in kept]
        row_totals = {k: v for k, v in row_totals.items() if k in kept}

    row_labels = base.labels(rows_dim, dictionaries) if rows_dim else {}
    col_labels = base.labels(cols_dim, dictionaries) if cols_dim else {}
    labels = {"linhas": {c: row_labels.get(c, f"Código {c}" if c else "Não informado") for c in row_keys} if rows_dim else {},
              "colunas": {c: col_labels.get(c, f"Código {c}" if c else "Não informado") for c in col_keys} if cols_dim else {}}
    details = {c: d for c, d in (base.details(rows_dim, dictionaries) if rows_dim else {}).items() if c in row_keys}
    if hidden:
        notes.append(f"Mostrando as {visual['limite']} primeiras linhas; outras {hidden} ficaram de fora do gráfico e da tabela.")
    for m in measures:
        if infos[m].get("nota"):
            notes.append(infos[m]["nota"])
    for line in base.data.get("notas") or []:
        notes.append(line.replace("{ano}", str(spec["recorte"]["ano"])))
    goal = next((infos[m]["meta"] for m in measures if infos[m].get("meta")), None)
    unit = base.data.get("unidade_contagem", "")
    if len(measures) == 1 and infos[measures[0]]["tipo"] == "soma" and (infos[measures[0]].get("onde") or infos[measures[0]].get("valor")):
        # Contagem com condição (casos novos, óbitos): o rótulo da medida descreve melhor que "notificações".
        label = _lower(infos[measures[0]]["rotulo"])
        unit = label if len(label) <= 18 else "total"

    return {
        "ok": True,
        "base": {"id": base.id, "nome": base.name, "nome_curto": base.data["nome_curto"], "cor": base.data.get("cor"), "unidade_contagem": unit},
        "especificacao": spec,
        "titulo": title(spec, dictionaries),
        "cartao": describe(spec, dictionaries),
        "dsl": to_dsl(spec, dictionaries),
        "dimensoes": {"linhas": rows_dim, "colunas": cols_dim,
                      "rotulo_linhas": base.dims[rows_dim]["rotulo"] if rows_dim else "",
                      "rotulo_colunas": base.dims[cols_dim]["rotulo"] if cols_dim else ""},
        "medidas": measure_meta,
        "linhas": row_keys, "colunas": col_keys, "rotulos": labels, "detalhes": details,
        "celulas": cells, "totais_linha": row_totals, "total_geral": grand,
        "meta": {"valor": goal} if goal and not transform else {},
        "componentes": components,
        "meses_incompletos": base.source.gap_months(calc),
        "rotulo_incompleto": getattr(base.source, "gap_label", "SINASC incompleto"),
        "meses_publicados": ctx["published"], "meses_ausentes": ctx.get("missing", []),
        "notas": notes, "registros": sum(f[-1] for f in calc.facts), "segundos": round(time.time() - ctx["started"], 2),
    }


# ---------------------------------------------------------------------------
# Catálogo para a interface
# ---------------------------------------------------------------------------

def bases(_payload: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "bases": [{"id": b.id, "nome": b.name, "nome_curto": b.data["nome_curto"], "categoria": b.data["categoria"],
                                    "cor": b.data.get("cor"), "descricao": b.data["descricao"], "primeiro_ano": b.data.get("primeiro_ano"),
                                    "modelos": [{"id": m["id"], "nome": m["nome"], "descricao": m.get("descricao", ""),
                                                 "blocos": len(m.get("blocos") or []),
                                                 "layout": [{"largura": _width(part.get("largura"), part), "tipo": part["visual"]["tipo"]} for part in m.get("blocos") or []]}
                                                for m in b.data.get("modelos") or []]}
                                   for b in all_bases()]}


def catalog(payload: dict[str, Any]) -> dict[str, Any]:
    base = get_base(payload.get("base"))
    recorte = _clean_recorte(payload.get("recorte") or {}, base)
    dictionaries = base.source.dictionaries(recorte)
    try:
        published = base.source.published_months(recorte)
        preparing = False
    except FileNotFoundError:
        published, preparing = None, True
    values = {}
    for dim_id, dim in base.dims.items():
        if base.is_interval(dim_id):
            continue
        labels = base.labels(dim_id, dictionaries)
        detail = base.details(dim_id, dictionaries)
        codes = base.static_codes(dim_id) or sorted(labels, key=lambda c: labels[c].casefold())
        values[dim_id] = [{"id": c, "rotulo": labels.get(c, c), **({"detalhe": detail[c]} if detail.get(c) else {})} for c in codes if c in labels]
    return {
        "ok": True,
        "base": {"id": base.id, "nome": base.name, "nome_curto": base.data["nome_curto"], "categoria": base.data["categoria"], "fonte": base.data["fonte"],
                 "descricao": base.data["descricao"], "cor": base.data.get("cor"), "unidade_contagem": base.data.get("unidade_contagem"),
                 "primeiro_ano": base.data.get("primeiro_ano"), "uf_inteira": bool(base.data.get("uf_inteira"))},
        "dimensoes": [{"id": k, "rotulo": v["rotulo"], "agrupa": bool(v.get("agrupa")), "tipo": v.get("tipo", "categoria"),
                       "sequencial": bool(v.get("sequencial")), "cores": v.get("cores") or {}} for k, v in base.dims.items()],
        "medidas": [{"id": k, "rotulo": v["rotulo"], "tipo": v["tipo"], "unidade": v.get("unidade", "")} for k, v in base.measures.items()],
        "visuais": [{"id": k, "rotulo": v} for k, v in VISUALS.items()],
        "transformacoes": [{"id": k, "rotulo": v} for k, v in TRANSFORMS.items()],
        "destaques": [{"id": k, "rotulo": v} for k, v in HIGHLIGHTS.items()],
        "valores": values,
        "meses_publicados": published,
        "preparando": preparing,
        "sugestoes": base.data.get("sugestoes") or [],
        "modelos": base.data.get("modelos") or [],
    }


# ---------------------------------------------------------------------------
# Painéis salvos (uploads/.cache/studio/paineis/*.json)
# ---------------------------------------------------------------------------

WIDTHS = tuple(range(3, 13))  # colunas de uma grade de 12; arrastar a alça deixa escolher qualquer uma
DEFAULT_BOARD_WIDTH = 1200
MIN_BOARD_WIDTH = 600
MAX_BOARD_WIDTH = 3600
MIN_BOARD_HEIGHT = 600
MAX_BOARD_HEIGHT = 19992


def _clean_board(raw: Any) -> dict[str, int]:
    """Dimensões da prancheta em pixels, encaixadas na mesma grade dos cartões."""
    raw = raw if isinstance(raw, dict) else {}
    width = raw.get("largura_px")
    height = raw.get("altura_px")
    if not isinstance(width, (int, float)) or isinstance(width, bool):
        width = DEFAULT_BOARD_WIDTH
    if not isinstance(height, (int, float)) or isinstance(height, bool):
        height = 0
    width = max(MIN_BOARD_WIDTH, min(MAX_BOARD_WIDTH, int(round(width / 12) * 12)))
    height = 0 if height <= 0 else max(MIN_BOARD_HEIGHT, min(MAX_BOARD_HEIGHT, int(round(height / 12) * 12)))
    return {"largura_px": width, "altura_px": height}


def _geometry(block: dict[str, Any]) -> dict[str, int]:
    """Dimensões e posição em pixels na prancheta ajustável."""
    values: dict[str, int] = {}
    width = block.get("largura_px")
    if isinstance(width, (int, float)) and not isinstance(width, bool) and 240 <= width <= MAX_BOARD_WIDTH:
        width = max(240, min(MAX_BOARD_WIDTH, int(round(width / 12) * 12)))
        values["largura_px"] = width
        x = block.get("x_px")
        if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= MAX_BOARD_WIDTH:
            values["x_px"] = max(0, min(MAX_BOARD_WIDTH - width, int(round(x / 12) * 12)))
    y = block.get("y_px")
    if isinstance(y, (int, float)) and not isinstance(y, bool) and 0 <= y <= 20000:
        values["y_px"] = max(0, min(19992, int(round(y / 12) * 12)))
    return values


def _height(value: Any) -> dict[str, int]:
    """Altura do quadro, em pixels, encaixada na grade de 12 px."""
    return {"altura": int(round(value / 12) * 12)} if isinstance(value, (int, float)) and not isinstance(value, bool) and 120 <= value <= 1000 else {}


def _width(value: Any, spec: dict[str, Any]) -> int:
    """Largura do bloco em colunas de uma grade de 12 (painéis antigos usavam 1 ou 2)."""
    if value in WIDTHS:
        return int(value)
    if value == 2:
        return 12
    return 3 if spec["visual"]["tipo"] == "indicador" else 6


def _panel_path(panel_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{16}", str(panel_id or "")):
        raise ValueError("Painel inválido.")
    return PANELS / f"{panel_id}.json"


def _first_page_blocks(data: dict[str, Any]) -> list[dict[str, Any]]:
    pages = data.get("paginas") or []
    blocks = data.get("blocos") or []
    if not pages:
        return blocks
    first = pages[0].get("id")
    return [b for b in blocks if b.get("pagina", first) == first]


def _thumb(block: dict[str, Any]) -> dict[str, Any]:
    """Miniatura do bloco para a tela inicial: largura na grade e tipo de visual."""
    if block.get("tipo") == "texto":
        return {"largura": 12, "tipo": "texto"}
    if block.get("tipo") == "filtro":
        return {"largura": int(block.get("largura") or 4), "tipo": "filtro"}
    spec = block.get("especificacao") or {}
    kind = ((spec.get("visual") or {}).get("tipo")) or "barras"
    try:
        width = _width(block.get("largura"), {"visual": {"tipo": kind}})
    except (TypeError, KeyError):
        width = 6
    return {"largura": width, "tipo": "tabela" if block.get("vista") == "tabela" else kind}


def panel_list(_payload: dict[str, Any]) -> dict[str, Any]:
    items = []
    if PANELS.is_dir():
        for path in PANELS.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                items.append({"id": data["id"], "nome": data.get("nome") or "Painel sem nome", "blocos": len(data.get("blocos") or []),
                              "recorte": data.get("recorte"), "atualizado_em": data.get("atualizado_em", 0),
                              "bases": sorted({(b.get("base") if b.get("tipo") == "filtro" else (b.get("especificacao") or {}).get("base", DEFAULT_BASE)) for b in data.get("blocos") or [] if b.get("tipo") != "texto"}),
                              "paginas": len(data.get("paginas") or []) or 1,
                              "layout": [_thumb(b) for b in _first_page_blocks(data)[:12]]})
            except (OSError, ValueError, KeyError):
                continue
    items.sort(key=lambda item: -float(item["atualizado_em"] or 0))
    return {"ok": True, "paineis": items}


def _upgrade_spec(spec: Any) -> Any:
    """Painéis salvos antes das bases declarativas não tinham "transformacao"."""
    if isinstance(spec, dict):
        spec.setdefault("base", DEFAULT_BASE)
        spec.setdefault("transformacao", "")
    return spec


def _clean_empty_visual_spec(raw: Any) -> dict[str, Any]:
    """Mantém o tipo do visual escolhido enquanto o bloco ainda não tem medidas."""
    if not isinstance(raw, dict):
        raise ValueError("Visual vazio inválido.")
    base = get_base(raw.get("base"))
    recorte = _clean_recorte(raw.get("recorte") or {}, base)
    visual = raw.get("visual") if isinstance(raw.get("visual"), dict) else {}
    kind = visual.get("tipo")
    if kind not in VISUALS:
        raise ValueError("Escolha um tipo de visual válido.")
    return {"versao_spec": SPEC_VERSION, "base": base.id, "recorte": recorte, "linhas": [], "colunas": [],
            "medidas": [], "filtros": [], "transformacao": "", "visual": {"tipo": kind, "ordenar": "", "limite": 0}}


def _hex_color(value: Any, fallback: str) -> str:
    value = str(value or "")
    return value if re.fullmatch(r"#[0-9a-fA-F]{6}", value) else fallback


def _clean_appearance(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    palette = raw.get("palette") if raw.get("palette") in ("azuis", "suave") else "azuis"
    theme = raw.get("theme") if raw.get("theme") in ("light", "dark") else "light"
    table = raw.get("table") if isinstance(raw.get("table"), dict) else {}
    defaults = {"headBg": "#eaf2fb", "headColor": "#254f7c", "rowBg": "#f4f8fd", "rowColor": "#294c70", "cellBg": "#ffffff", "cellColor": "#29435f"}
    alignments = {"headAlign": {"left", "center", "right"}, "rowAlign": {"left", "center", "right", "justify"}, "valueAlign": {"left", "center", "right"}}
    clean_table = {key: _hex_color(table.get(key), fallback) for key, fallback in defaults.items()}
    clean_table["theme"] = table.get("theme") if table.get("theme") in ("azul", "claro", "escuro", "personalizado") else "azul"
    for key, allowed in alignments.items():
        value = table.get(key)
        clean_table[key] = value if isinstance(value, str) and value in allowed else {"headAlign": "center", "rowAlign": "left", "valueAlign": "right"}[key]
    clean_table["orientation"] = "vertical" if table.get("orientation") == "vertical" else "horizontal"
    flags = ("showTitle", "showContext", "showBase", "showFilters", "showDescription", "showNotes", "showLegend", "showLabels")
    clean = {
        "palette": palette, "theme": theme,
        "cardMode": "transparent" if raw.get("cardMode") == "transparent" else "solid",
        "cardColor": _hex_color(raw.get("cardColor"), "#132f54" if theme == "dark" else "#ffffff"),
        "textColor": _hex_color(raw.get("textColor"), "#e8f1fb" if theme == "dark" else "#173f70"),
        "seriesColors": [_hex_color(color, "") for color in (raw.get("seriesColors") if isinstance(raw.get("seriesColors"), list) else [])[:40]],
        "hiddenItems": [str(item)[:80] for item in (raw.get("hiddenItems") if isinstance(raw.get("hiddenItems"), list) else [])[:100] if isinstance(item, (str, int)) and not isinstance(item, bool)],
        "hiddenParts": [key for key in (raw.get("hiddenParts") if isinstance(raw.get("hiddenParts"), list) else [])[:20] if isinstance(key, str) and key in {"title", "context", "base", "filters", "notes", "legend", "description", "value", "chart", "tableHead", "tableRows", "tableValues", "textBody", "filterControl"}],
        "partColors": {}, "partScales": {},
        "contextCustomized": raw.get("contextCustomized") is True,
        "table": clean_table,
    }
    part_colors = raw.get("partColors") if isinstance(raw.get("partColors"), dict) else {}
    part_scales = raw.get("partScales") if isinstance(raw.get("partScales"), dict) else {}
    part_keys = {"title", "context", "base", "filters", "notes", "legend", "description", "value", "chart", "tableHead", "tableRows", "tableValues", "textBody", "filterControl"}
    clean["partColors"] = {key: _hex_color(value, "") for key, value in part_colors.items() if key in part_keys and _hex_color(value, "")}
    clean["partScales"] = {key: min(1.5, max(0.75, float(value))) for key, value in part_scales.items() if key in part_keys and isinstance(value, (int, float)) and not isinstance(value, bool)}
    clean["seriesColors"] = [color for color in clean["seriesColors"] if color]
    clean.update({key: raw.get(key) is not False for key in flags})
    return clean


class _RichTextSanitizer(HTMLParser):
    """Preserva só formatação inline de texto; remove scripts, atributos e estilos livres."""

    ALLOWED = {"p", "div", "h2", "h3", "h4", "b", "strong", "i", "em", "u", "br", "ul", "ol", "li", "span"}
    VOID = {"br"}
    BLOCKED = {"script", "style", "iframe", "object", "svg", "math"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.blocked = 0

    def _style(self, attrs: list[tuple[str, str | None]]) -> str:
        raw = next((value or "" for key, value in attrs if key.lower() == "style"), "")
        clean: list[str] = []
        for declaration in raw.split(";"):
            if ":" not in declaration:
                continue
            key, value = (part.strip() for part in declaration.split(":", 1))
            if key == "color" and (re.fullmatch(r"#[0-9a-fA-F]{3,8}", value) or re.fullmatch(r"rgba?\([\d.,%\s]+\)", value)):
                clean.append(f"color:{value}")
            elif key == "font-size" and re.fullmatch(r"(?:[1-4]?\d)(?:\.\d+)?px", value):
                size = float(value[:-2])
                if 10 <= size <= 48:
                    clean.append(f"font-size:{size:g}px")
            elif key == "text-align" and value in {"left", "center", "right", "justify"}:
                clean.append(f"text-align:{value}")
        return f' style="{html_escape(";".join(clean), quote=True)}"' if clean else ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.BLOCKED:
            self.blocked += 1
            return
        if self.blocked or tag not in self.ALLOWED:
            return
        self.parts.append(f"<{tag}{self._style(attrs)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BLOCKED:
            self.blocked = max(0, self.blocked - 1)
            return
        if not self.blocked and tag in self.ALLOWED and tag not in self.VOID:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self.blocked:
            self.parts.append(html_escape(data, quote=False))


def _clean_rich_text(value: Any) -> str:
    parser = _RichTextSanitizer()
    parser.feed(str(value or "")[:16000])
    parser.close()
    return "".join(parser.parts)[:24000]


def panel_get(payload: dict[str, Any]) -> dict[str, Any]:
    path = _panel_path(payload.get("id"))
    if not path.is_file():
        raise ValueError("Este painel não existe mais.")
    data = json.loads(path.read_text(encoding="utf-8"))
    for block in data.get("blocos") or []:
        if block.get("tipo") != "texto":
            _upgrade_spec(block.get("especificacao"))
    data.setdefault("filtros", [])
    data.setdefault("prancheta", _clean_board(None))
    return {"ok": True, "painel": data}


def _clean_pages(raw: Any) -> list[dict[str, str]]:
    """Páginas (telas) do painel; painéis antigos têm uma só."""
    pages, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        page_id = re.sub(r"[^a-z0-9]", "", str(item.get("id") or ""))[:16]
        if not page_id or page_id in seen:
            continue
        seen.add(page_id)
        pages.append({"id": page_id, "nome": str(item.get("nome") or "").strip()[:40] or f"Página {len(pages) + 1}"})
        if len(pages) >= 12:
            break
    return pages or [{"id": "p1", "nome": "Página 1"}]


def panel_save(payload: dict[str, Any]) -> dict[str, Any]:
    panel = payload.get("painel")
    if not isinstance(panel, dict):
        raise ValueError("Painel inválido.")
    name = str(panel.get("nome") or "").strip()[:80] or "Painel sem nome"
    blocks = panel.get("blocos")
    if not isinstance(blocks, list) or len(blocks) > 160:
        raise ValueError("O painel precisa ter até 160 blocos.")
    pages = _clean_pages(panel.get("paginas"))
    board = _clean_board(panel.get("prancheta"))
    page_ids = {page["id"] for page in pages}
    recorte_raw = panel.get("recorte") or {}
    clean_blocks = []
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("Bloco inválido.")
        if block.get("tipo") == "texto":
            text = str(block.get("texto") or "")
            if len(text) > 4000:
                raise ValueError("O texto de um bloco pode ter até 4.000 caracteres.")
            clean_blocks.append({"id": re.sub(r"[^a-z0-9]", "", str(block.get("id") or ""))[:16] or secrets.token_hex(6), "tipo": "texto",
                                 "titulo": str(block.get("titulo") or "")[:140], "texto": text, "texto_html": _clean_rich_text(block.get("texto_html")),
                                 "aparencia": _clean_appearance(block.get("aparencia")),
                                 "largura": int(block["largura"]) if block.get("largura") in WIDTHS else 12,
                                 "pagina": block.get("pagina") if block.get("pagina") in page_ids else pages[0]["id"], **_geometry(block), **_height(block.get("altura"))})
            continue
        if block.get("tipo") == "filtro":
            base = get_base(block.get("base"))
            field = str(block.get("campo") or "")
            if not PANEL_FILTER_FIELD.fullmatch(field) or field not in base.dims or base.is_interval(field):
                raise ValueError("Escolha uma dimensão válida para o filtro.")
            raw_control = block.get("controle")
            control = raw_control if isinstance(raw_control, str) and raw_control in {"buttons", "checkbox", "select", "radio"} else "checkbox"
            selected = block.get("selecionados") if isinstance(block.get("selecionados"), list) else []
            if len(selected) > 20 or not all(re.fullmatch(r"[A-Za-z0-9_]{1,12}", str(value)) for value in selected):
                raise ValueError("As opções selecionadas neste filtro são inválidas.")
            if control in {"select", "radio"} and len(selected) > 1:
                selected = selected[:1]
            clean_blocks.append({"id": re.sub(r"[^a-z0-9]", "", str(block.get("id") or ""))[:16] or secrets.token_hex(6),
                                 "tipo": "filtro", "titulo": str(block.get("titulo") or base.dims[field]["rotulo"])[:140],
                                 "base": base.id, "campo": field, "controle": control, "selecionados": [str(value) for value in selected],
                                 "aparencia": _clean_appearance(block.get("aparencia")),
                                 "largura": int(block["largura"]) if block.get("largura") in WIDTHS else 4,
                                 "pagina": block.get("pagina") if block.get("pagina") in page_ids else pages[0]["id"], **_geometry(block), **_height(block.get("altura"))})
            continue
        empty_visual = bool(block.get("vazio_visual"))
        if empty_visual:
            spec = _clean_empty_visual_spec(_upgrade_spec(block.get("especificacao")))
        else:
            spec, _notes = validate(_upgrade_spec(block.get("especificacao")))
        clean_blocks.append({"id": re.sub(r"[^a-z0-9]", "", str(block.get("id") or ""))[:16] or secrets.token_hex(6),
                             "especificacao": spec, "titulo": str(block.get("titulo") or "")[:140],
                             "pedido": str(block.get("pedido") or "")[:400], "largura": _width(block.get("largura"), spec),
                             "aparencia": _clean_appearance(block.get("aparencia")),
                             "pagina": block.get("pagina") if block.get("pagina") in page_ids else pages[0]["id"],
                             **({"vazio_visual": True} if empty_visual else {}), **_geometry(block), **_height(block.get("altura"))})
    for page in pages:
        if sum(1 for b in clean_blocks if b["pagina"] == page["id"]) > 40:
            raise ValueError(f"A página “{page['nome']}” passou de 40 blocos: divida em mais páginas.")
    data_blocks = [b for b in clean_blocks if b.get("tipo") not in {"texto", "filtro"}]
    recorte = _clean_recorte(recorte_raw, get_base(data_blocks[0]["especificacao"]["base"] if data_blocks else DEFAULT_BASE))
    fixed = _clean_panel_filters(panel.get("filtros"))
    panel_id = panel.get("id") if re.fullmatch(r"[a-f0-9]{16}", str(panel.get("id") or "")) else secrets.token_hex(8)
    board["largura_px"] = max(board["largura_px"], max((b.get("x_px", 0) + b.get("largura_px", 0) for b in clean_blocks), default=0))
    board["altura_px"] = max(board["altura_px"], max((b.get("y_px", 0) + b.get("altura", 0) for b in clean_blocks), default=0))
    board["largura_px"] = min(MAX_BOARD_WIDTH, int(round(board["largura_px"] / 12) * 12))
    board["altura_px"] = 0 if board["altura_px"] <= 0 else min(MAX_BOARD_HEIGHT, int(round(board["altura_px"] / 12) * 12))
    data = {"versao": 6, "id": panel_id, "nome": name, "recorte": recorte, "prancheta": board, "paginas": pages, "blocos": clean_blocks, "filtros": fixed, "atualizado_em": time.time()}
    PANELS.mkdir(parents=True, exist_ok=True)
    target = _panel_path(panel_id)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)
    return {"ok": True, "painel": data}


def panel_delete(payload: dict[str, Any]) -> dict[str, Any]:
    path = _panel_path(payload.get("id"))
    if path.is_file():
        path.unlink()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Execução em segundo plano
# ---------------------------------------------------------------------------
# O servidor PHP embutido atende um pedido por vez. Um cálculo que baixa meses do PNI ou
# organiza o SINASC não pode prender esse pedido; por isso o motor roda num processo separado
# e a interface consulta o andamento, como fazem os relatórios prontos.

JOBS = STUDIO_ROOT / "jobs"
RESULT_LIFETIME = 30 * 60
RESULT_FORMAT = 12  # muda quando o formato do resultado muda, para não reaproveitar cálculos antigos
STALE_AFTER = 20 * 60


def _job_paths(job_id: str) -> tuple[Path, Path]:
    if not re.fullmatch(r"[a-f0-9]{32}", str(job_id or "")):
        raise ValueError("Cálculo inválido.")
    return JOBS / f"{job_id}.json", JOBS / f"{job_id}.result.json"


def _write_state(path: Path, data: dict[str, Any]) -> None:
    # No Windows a troca falha se outro processo estiver lendo o arquivo naquele instante
    # (a consulta de andamento); tenta de novo por alguns instantes.
    temporary = path.with_suffix(f".{secrets.token_hex(3)}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for attempt in range(40):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            time.sleep(0.05 + attempt * 0.01)
    temporary.unlink(missing_ok=True)
    raise PermissionError(f"Não foi possível atualizar o andamento do cálculo ({path.name}).")


def _read_state(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run_start(payload: dict[str, Any]) -> dict[str, Any]:
    import hashlib
    import os
    import subprocess
    spec, _notes = validate(_upgrade_spec(payload.get("especificacao")))
    panel_filters = _clean_panel_filters(payload.get("filtros_painel"))
    job_id = hashlib.sha256(json.dumps([spec, panel_filters, RESULT_FORMAT], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]
    JOBS.mkdir(parents=True, exist_ok=True)
    state_path, result_path = _job_paths(job_id)
    if result_path.is_file() and time.time() - result_path.stat().st_mtime < RESULT_LIFETIME:
        return {"ok": True, "job_id": job_id, "status": "done", "result": json.loads(result_path.read_text(encoding="utf-8"))}
    state = _read_state(state_path)
    if state.get("status") == "running" and time.time() - state_path.stat().st_mtime < STALE_AFTER:
        return {"ok": True, "job_id": job_id, "status": "running", "stage": state.get("stage", "")}
    _write_state(state_path, {"status": "running", "stage": "Preparando o cálculo", "spec": spec, "panel_filters": panel_filters, "started": time.time()})
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", job_id]
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0x08) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)) if os.name == "nt" else 0
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, start_new_session=os.name != "nt", cwd=str(Path(__file__).resolve().parents[1]))
    return {"ok": True, "job_id": job_id, "status": "running", "stage": "Preparando o cálculo"}


def run_status(payload: dict[str, Any]) -> dict[str, Any]:
    state_path, result_path = _job_paths(payload.get("job_id"))
    state = _read_state(state_path)
    if not state:
        raise ValueError("Este cálculo não existe mais. Recalcule o bloco.")
    if state.get("status") == "done" and result_path.is_file():
        return {"ok": True, "status": "done", "result": json.loads(result_path.read_text(encoding="utf-8"))}
    if state.get("status") == "error":
        return {"ok": True, "status": "error", "error": state.get("error") or "O cálculo falhou."}
    if time.time() - state_path.stat().st_mtime > STALE_AFTER:
        return {"ok": True, "status": "error", "error": "O cálculo parou de responder. Tente de novo."}
    return {"ok": True, "status": "running", "stage": state.get("stage", "")}


def _worker(job_id: str) -> None:
    state_path, result_path = _job_paths(job_id)
    state = _read_state(state_path)

    def progress(stage: str) -> None:
        state["stage"] = stage
        try:
            _write_state(state_path, state)
        except OSError:
            pass  # o andamento é só informativo; o cálculo continua

    try:
        result = run({"especificacao": state.get("spec"), "filtros_painel": state.get("panel_filters") or []}, progress)
        temporary = result_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, default=str), encoding="utf-8")
        temporary.replace(result_path)
        state.update(status="done", stage="Pronto")
    except Exception as exc:  # noqa: BLE001 - a mensagem vai para a interface
        state.update(status="error", error=str(exc))
    _write_state(state_path, state)
    for old in JOBS.glob("*.json"):
        try:
            if time.time() - old.stat().st_mtime > 24 * 3600:
                old.unlink()
        except OSError:
            pass


GEO = STUDIO_ROOT / "geo"


def geo(payload: dict[str, Any]) -> dict[str, Any]:
    """Contornos dos municípios da UF (malha do IBGE), já projetados em caminhos SVG."""
    import math
    uf = str(payload.get("uf") or "").upper()
    if uf not in tb.PREDEFINED_UF_CODES:
        raise ValueError("UF inválida.")
    GEO.mkdir(parents=True, exist_ok=True)
    target = GEO / f"{uf}-v1.json"
    if target.is_file():
        return json.loads(target.read_text(encoding="utf-8"))
    code = tb.PREDEFINED_UF_CODES[uf]
    data = tb._sinan_json_request(f"https://servicodados.ibge.gov.br/api/v3/malhas/estados/{code}?formato=application/vnd.geo%2Bjson&qualidade=minima&intrarregiao=municipio",
                                  "servicodados.ibge.gov.br", timeout=40, max_bytes=30_000_000)
    features = data.get("features") or []
    rings: dict[str, list] = {}
    for feature in features:
        town = str((feature.get("properties") or {}).get("codarea") or "")[:6]
        geometry = feature.get("geometry") or {}
        polygons = geometry.get("coordinates") or []
        if geometry.get("type") == "Polygon":
            polygons = [polygons]
        for polygon in polygons:
            for ring in polygon[:1]:  # só o contorno externo
                rings.setdefault(town, []).append(ring)
    points = [pt for town_rings in rings.values() for ring in town_rings for pt in ring]
    if not points:
        raise ValueError("O IBGE não devolveu a malha dos municípios desta UF.")
    min_x, max_x = min(p[0] for p in points), max(p[0] for p in points)
    min_y, max_y = min(p[1] for p in points), max(p[1] for p in points)
    factor = math.cos(math.radians((min_y + max_y) / 2))
    width = 1000.0
    scale = width / max(1e-9, (max_x - min_x) * factor)
    height = (max_y - min_y) * scale
    paths = {}
    for town, town_rings in rings.items():
        parts = []
        for ring in town_rings:
            coords, last = [], None
            for lon, lat in ring:
                point = (round((lon - min_x) * factor * scale, 1), round((max_y - lat) * scale, 1))
                if point != last:
                    coords.append(point); last = point
            if len(coords) > 2:
                parts.append("M" + "L".join(f"{x:g},{y:g}" for x, y in coords) + "Z")
        if parts:
            paths[town] = "".join(parts)
    result = {"ok": True, "uf": uf, "largura": width, "altura": round(height, 1), "municipios": paths, "fonte": "Malha municipal do IBGE (qualidade mínima)"}
    target.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


ACTIONS = {
    "studio_geo": geo,
    "studio_bases": bases,
    "studio_catalog": catalog,
    "studio_interpret": interpret,
    "studio_parse_dsl": parse_dsl,
    "studio_run_start": run_start,
    "studio_run_status": run_status,
    "studio_panel_list": panel_list,
    "studio_panel_get": panel_get,
    "studio_panel_save": panel_save,
    "studio_panel_delete": panel_delete,
}


def handle(request: dict[str, Any]) -> dict[str, Any]:
    action = request.get("action")
    if action not in ACTIONS:
        raise ValueError("Ação do Studio inválida.")
    return ACTIONS[action](request)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--worker":
        _worker(sys.argv[2])
        raise SystemExit(0)
    try:
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8")
        result = handle(json.load(sys.stdin))
        sys.stdout.write(json.dumps(result, ensure_ascii=True, default=str))
    except Exception as exc:  # noqa: BLE001 - a interface mostra a mensagem
        sys.stdout.write(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        raise SystemExit(2)
