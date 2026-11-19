"""Fontes de dados do TabulaStudio (protótipo).

Cada base declarada em `studio_bases/*.json` aponta para um carregador daqui. O carregador
entrega "fatos": tuplas na ordem de `campos` do JSON, com o peso (doses, nascidos) no fim.
O motor genérico do `studio.py` agrupa, filtra e calcula as medidas comuns (soma, proporção,
taxa por população). O que é próprio de uma base fica aqui:

- PNI: leitura da release de dados por município e mês, a vacina do indicador 4 (a hexavalente
  conta para penta e pólio) e a cobertura, que usa os nascidos vivos do SINASC como denominador.
- SINASC: um "cubo" por UF e ano, montado uma vez a partir do CSV anual oficial, com as
  variáveis já agrupadas em faixas (peso, idade da mãe), e guardado na biblioteca local.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import re
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import tabulation as tb

MONTHS = tb.PQAVS_MONTHS
STUDIO_CACHE = tb.UPLOADS / ".cache" / "studio"
UF_BY_CODE = {code: uf for uf, code in tb.PREDEFINED_UF_CODES.items()}


def month_list(months) -> str:
    return ", ".join(MONTHS[m - 1].lower() for m in months)


def age_bounds(value: str) -> tuple[int, int] | None:
    """Idade da base pública do PNI: '7', '20-29' ou '80+'."""
    value = str(value or "").strip()
    if value.isdigit():
        return int(value), int(value)
    match = re.fullmatch(r"(\d+)-(\d+)", value)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = re.fullmatch(r"(\d+)\+", value)
    if match:
        return int(match.group(1)), 200
    return None


def population(recorte: dict[str, Any], municipalities: list[str], notes: list[str]) -> dict[str, int]:
    """População residente (IBGE) de cada município, na estimativa mais recente até o ano do recorte."""
    try:
        series = tb._sisagua_population(recorte["uf"], recorte["ano"])
    except Exception as exc:  # noqa: BLE001 - vira nota no bloco
        notes.append(f"Não foi possível consultar a população do IBGE ({exc}); as taxas por habitantes ficam sem cálculo.")
        return {}
    out, labels = {}, set()
    for code in municipalities:
        value, _year, label = tb._sisagua_population_for(series, code, recorte["ano"])
        if value:
            out[code] = value; labels.add(label)
    if len(municipalities) == 1 and out:
        notes.append(f"População residente: {next(iter(out.values())):,} habitantes (IBGE, {', '.join(sorted(labels))}).".replace(",", "."))
    elif out:
        notes.append(f"População residente de {len(out)} municípios (IBGE, {', '.join(sorted(labels))}).")
    return out


def sinasc_births(year: int, municipalities: list[str], notes: list[str], progress=None) -> tuple[dict[str, dict[int, int]], set[int], str]:
    """Nascidos vivos por município e mês (mães residentes) e meses ainda incompletos no SINASC preliminar."""
    try:
        if progress: progress(f"Somando os nascidos vivos do SINASC {year} (a primeira vez baixa o arquivo anual)")
        sinasc = tb._sinasc_resident_births(year, (lambda _p, stage: progress(stage)) if progress else None)
    except Exception as exc:  # noqa: BLE001 - o motivo vai para a nota do bloco
        notes.append(f"Os nascidos vivos do SINASC de {year} não puderam ser lidos ({exc}).")
        return {}, set(range(1, 13)), ""
    incomplete_from = tb._pni_sinasc_incomplete_from(sinasc["groups"])
    wanted = set(municipalities)
    births = {code: {m: 0 for m in range(1, 13)} for code in municipalities}
    for item in sinasc["groups"]:
        if item["municipalityCode"] in wanted:
            births[item["municipalityCode"]][int(item["month"])] += int(item["births"])
    return births, set(range(incomplete_from, 13)), str(sinasc.get("updatedAt") or "")


# ---------------------------------------------------------------------------
# PNI · doses aplicadas em moradores
# ---------------------------------------------------------------------------

class PniSource:
    """Doses do PNI por município e mês (release pni-dados-AAAA do TabulaSUS)."""

    def published_months(self, recorte: dict[str, Any]) -> list[int]:
        manifest, _stale = tb._pni_manifest(recorte["ano"])
        return sorted(int(m) for m in (manifest.get("meses") or {}))

    def dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        manifest, _stale = tb._pni_manifest(recorte["ano"])
        for month in sorted((manifest.get("meses") or {}), key=int):
            info = manifest["meses"][month]
            _data, dictionaries = tb._pni_month_data(recorte["ano"], int(month), recorte["uf"], recorte["municipio"], str(info.get("processado_em") or ""))
            if dictionaries:
                return dictionaries
        return {}

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        year, uf, municipality = recorte["ano"], recorte["uf"], recorte["municipio"]
        municipalities = municipalities or [municipality]
        manifest, stale = tb._pni_manifest(year)
        if stale:
            notes.append("Não foi possível consultar a release de dados agora; usei a última lista de meses salva neste computador.")
        available, missing = [], []
        for month in recorte["meses"]:
            info = (manifest.get("meses") or {}).get(str(month))
            (available if info else missing).append((month, info) if info else month)
        done: list[int] = []
        tasks = [(code, month, info) for code in municipalities for month, info in available]

        def fetch(task):
            code, month, info = task
            result = tb._pni_month_data(year, month, uf, code, str(info.get("processado_em") or ""))
            done.append(month)
            if progress: progress(f"Lendo as doses do PNI · {len(done)} de {len(tasks)} arquivos de município e mês prontos")
            return result

        if progress and tasks: progress(f"Lendo as doses do PNI · 0 de {len(tasks)} arquivos de município e mês prontos")
        with ThreadPoolExecutor(max_workers=6) as pool:
            loaded = list(pool.map(fetch, tasks))
        facts: list[tuple] = []
        dictionaries: dict[str, Any] = {}
        published, empty = [month for month, _info in available], []
        for (code, month, _info), (data, month_dicts) in zip(tasks, loaded):
            for key, value in (month_dicts or {}).items():
                if isinstance(value, dict):
                    dictionaries.setdefault(key, {}).update(value)
            rows = (data or {}).get("cobertura") or []
            if not rows and code == municipality:
                empty.append(month)
            for vaccine, dose, age, sex, condition, outside, count in rows:
                facts.append((month, str(vaccine), str(dose), str(age), str(sex), str(condition or ""), "1" if outside else "0", code, int(count)))
        if missing:
            notes.insert(0, "Ainda não publicados pelo Ministério (não representam zero): " + month_list(missing) + ".")
        if empty:
            notes.append("Sem doses registradas para moradores em: " + month_list(empty) + ".")
        ctx = {"facts": facts, "dictionaries": dictionaries, "published": published, "missing": missing}
        if any(base.measures[m].get("calculo") in {"pni_cobertura", "pni_nascidos"} for m in spec["medidas"]):
            births, incomplete, updated = sinasc_births(year, municipalities, notes, progress)
            if incomplete & set(recorte["meses"]):
                notes.append("O SINASC preliminar ainda não tem todos os nascidos vivos de " + month_list(sorted(incomplete & set(recorte["meses"])))
                             + "; esses meses ficam sem cobertura e não entram no total do período.")
            if updated:
                notes.append(f"SINASC atualizado em {updated}.")
            ctx.update(births=births, incomplete=incomplete)
        return ctx

    # A hexavalente acelular (3ª dose) conta para a pentavalente e para a poliomielite ao mesmo tempo.
    def derived(self, name: str, fact: tuple, base) -> list[str]:
        if name == "pni_indicador":
            vaccine, dose = fact[base.index["vacina"]], fact[base.index["dose"]]
            return [item["key"] for item in tb.PNI_INDICATOR_VACCINES if dose == item["dose"] and vaccine in item["codes"]]
        return []

    def fact_filter(self, spec: dict[str, Any], base):
        """Com a cobertura no bloco, só contam as doses que entram no indicador 4 (última dose, até 1 ano)."""
        if not any(base.measures[m].get("calculo") == "pni_cobertura" for m in spec["medidas"]):
            return None
        age_index = base.index["idade"]
        return lambda fact: bool(self.derived("pni_indicador", fact, base)) and fact[age_index] in tb.PNI_INDICATOR_AGES

    def validate(self, spec: dict[str, Any], base, notes: list[str]) -> None:
        used = set(spec["linhas"] + spec["colunas"])
        filters = spec["filtros"]
        kinds = {base.measures[m].get("calculo") for m in spec["medidas"]}
        if "pni_cobertura" in kinds:
            if not used <= {"mes", "vacina_indicador", "municipio"}:
                raise ValueError("A cobertura só pode ser agrupada por mês, município e vacina do indicador 4, porque o denominador (nascidos vivos) não tem vacina, dose, idade ou sexo.")
            chosen = next((f["valores"] for f in filters if f["campo"] == "vacina_indicador"), [])
            if "vacina_indicador" not in used and len(chosen) != 1:
                raise ValueError("Para a cobertura, agrupe por vacina do indicador 4 ou escolha uma única vacina do indicador.")
            blocked = [f["campo"] for f in filters if f["campo"] not in {"vacina_indicador", "mes", "municipio"}]
            if blocked:
                raise ValueError("A cobertura do indicador 4 tem vacina, dose e idade fixas e não aceita outros filtros ("
                                 + ", ".join(base.dims[b]["rotulo"].lower() for b in blocked) + "): o denominador, nascidos vivos, não tem essas informações. "
                                 "Para ver esse recorte, peça as doses aplicadas.")
        if "pni_nascidos" in kinds:
            if not used <= {"mes", "municipio"}:
                raise ValueError("Nascidos vivos só podem ser agrupados por mês e por município.")
            if any(f["campo"] not in {"mes", "municipio"} for f in filters):
                notes.append("Nascidos vivos não têm vacina, dose, idade ou sexo: os filtros não se aplicam a eles.")

    # ---- medidas especiais -------------------------------------------------
    def _births_for(self, calc, row_code: str, col_code: str) -> int | None:
        births, incomplete = calc.ctx.get("births", {}), calc.ctx.get("incomplete", set())
        towns = calc.municipalities_for(row_code, col_code)
        if calc.rows_dim == "mes" or calc.cols_dim == "mes":
            month = int(row_code if calc.rows_dim == "mes" else col_code)
            return None if month in incomplete else sum(births.get(t, {}).get(month, 0) for t in towns)
        usable = [m for m in calc.months_in_scope if m not in incomplete]
        return sum(births.get(t, {}).get(m, 0) for t in towns for m in usable) if usable else None

    def _coverage_doses(self, calc, row_code: str, col_code: str) -> int:
        if calc.rows_dim == "mes" or calc.cols_dim == "mes":
            return calc.groups.get((row_code, col_code), {}).get("w", 0)
        # Total do período: só os meses com SINASC completo entram no numerador.
        incomplete = calc.ctx.get("incomplete", set())
        base = calc.base
        total = 0
        for fact in calc.facts:
            if fact[0] in incomplete or (calc.month_filter and fact[0] not in calc.month_filter) or not calc.passes(fact):
                continue
            indicators = self.derived("pni_indicador", fact, base)
            if not indicators or fact[base.index["idade"]] not in tb.PNI_INDICATOR_AGES:
                continue
            if (calc.rows_dim == "vacina_indicador" and row_code not in indicators) or (calc.cols_dim == "vacina_indicador" and col_code not in indicators):
                continue
            town = fact[base.index["municipio"]]
            if (calc.rows_dim == "municipio" and town != row_code) or (calc.cols_dim == "municipio" and town != col_code):
                continue
            total += fact[-1]
        return total

    def special(self, calc, calculation: str, row_code: str, col_code: str):
        if calculation == "pni_nascidos":
            return self._births_for(calc, row_code, col_code)
        if calculation == "pni_cobertura":
            den = self._births_for(calc, row_code, col_code)
            return round(100 * self._coverage_doses(calc, row_code, col_code) / den, 1) if den else None
        return None

    def special_total(self, calc, calculation: str):
        if calculation == "pni_nascidos" and calc.rows_dim in {"mes", "municipio"} and not calc.cols_dim:
            incomplete = calc.ctx.get("incomplete", set())
            usable = [m for m in calc.months_in_scope if m not in incomplete]
            towns = calc.municipalities_for("", "", ignore_dims=True)
            return sum(calc.ctx["births"].get(t, {}).get(m, 0) for t in towns for m in usable) if usable else None
        if not calc.rows_dim and not calc.cols_dim:
            return self.special(calc, calculation, "", "")
        return None

    def components(self, calc, calculation: str) -> dict[str, Any] | None:
        if calculation == "pni_cobertura" and not calc.rows_dim and not calc.cols_dim:
            return {"num": self._coverage_doses(calc, "", ""), "den": self._births_for(calc, "", ""), "rotulo_num": "doses", "rotulo_den": "nascidos vivos"}
        return None

    def gap_months(self, calc) -> list[int]:
        return sorted(m for m in calc.ctx.get("incomplete", set()) if m in calc.months_in_scope)


# ---------------------------------------------------------------------------
# SINASC · nascidos vivos de mães residentes
# ---------------------------------------------------------------------------

SINASC_FORMAT = 1


def _peso(raw: str) -> str:
    value = raw.strip()
    if not value.isdigit():
        return "ign"
    grams = int(value)
    if grams <= 0 or grams > 8000:
        return "ign"
    if grams < 1500: return "mbp"
    if grams < 2500: return "bp"
    if grams < 4000: return "adequado"
    return "ge4000"


def _idade_mae(raw: str) -> str:
    value = raw.strip()
    if not value.isdigit():
        return "ign"
    age = int(value)
    if age < 10 or age > 65: return "ign"
    if age < 15: return "10_14"
    if age < 20: return "15_19"
    if age < 25: return "20_24"
    if age < 30: return "25_29"
    if age < 35: return "30_34"
    if age < 40: return "35_39"
    return "40"


def _code(raw: str, allowed: str) -> str:
    value = raw.strip().lstrip("0") or raw.strip()
    return value if value in allowed.split() else "9"


class SinascSource:
    """Cubo do SINASC: nascidos vivos agrupados por município de residência e variáveis."""

    def _folder(self, year: int) -> Path:
        return STUDIO_CACHE / "sinasc"

    def _cube_path(self, year: int, stamp: str, uf: str) -> Path:
        return STUDIO_CACHE / "sinasc" / f"{year}-{stamp}" / f"{uf}.json.gz"

    def _build(self, year: int, progress=None) -> tuple[Path, str]:
        """Monta (uma vez por versão do arquivo anual) um cubo por UF a partir do CSV oficial."""
        archive, updated_at = tb._sinasc_archive(year, (lambda _p, stage: progress(stage)) if progress else None)
        stamp = f"{int(archive.stat().st_mtime)}-f{SINASC_FORMAT}"
        folder = STUDIO_CACHE / "sinasc" / f"{year}-{stamp}"
        done = folder / "pronto.json"
        if done.is_file():
            return folder, updated_at
        folder.mkdir(parents=True, exist_ok=True)
        with tb.interprocess_lock(folder / "montagem.lock"):
            if done.is_file():
                return folder, updated_at
            by_uf: dict[str, dict[str, dict[tuple, int]]] = {}
            scanned = 0
            with zipfile.ZipFile(archive) as bundle:
                member = next(item for item in bundle.infolist() if item.filename.replace("\\", "/").rsplit("/", 1)[-1].casefold() == f"sinasc_{year}.csv")
                with bundle.open(member) as binary, io.TextIOWrapper(binary, encoding="latin1", newline="") as stream:
                    reader = csv.reader(stream, delimiter=";")
                    fields = {name.lstrip("﻿").strip().upper(): i for i, name in enumerate(next(reader))}
                    need = ["CODMUNRES", "DTNASC", "SEXO", "PARTO", "CONSULTAS", "GESTACAO", "PESO", "IDADEMAE", "RACACOR",
                            "ESCMAE", "LOCNASC", "GRAVIDEZ", "IDANOMAL", "CODMUNNASC", "KOTELCHUCK"]
                    missing = [name for name in need if name not in fields]
                    if missing:
                        raise ValueError("O CSV do SINASC não tem as colunas " + ", ".join(missing) + ".")
                    idx = [fields[name] for name in need]
                    width = max(idx)
                    for row in reader:
                        scanned += 1
                        if progress and scanned % 200000 == 0:
                            progress(f"Organizando o SINASC {year} por município · {scanned:,} nascimentos lidos (só na primeira vez)".replace(",", "."))
                        if len(row) <= width:
                            continue
                        (res, dtnasc, sexo, parto, consultas, gestacao, peso, idademae, racacor, escmae, locnasc, gravidez,
                         idanomal, munnasc, kotel) = (row[i] for i in idx)
                        res = re.sub(r"\D", "", res)[:6]
                        born = tb._public_health_date(dtnasc)
                        if len(res) != 6 or born is None or born.year != year:
                            continue
                        uf = UF_BY_CODE.get(res[:2])
                        if not uf:
                            continue
                        key = (born.month, _code(sexo, "1 2"), _code(parto, "1 2"), _code(consultas, "1 2 3 4"), _code(gestacao, "1 2 3 4 5 6"),
                               _peso(peso), _idade_mae(idademae), _code(racacor, "1 2 3 4 5"), _code(escmae, "1 2 3 4 5"),
                               _code(locnasc, "1 2 3 4 5"), _code(gravidez, "1 2 3"), _code(idanomal, "1 2"),
                               "0" if re.sub(r"\D", "", munnasc)[:6] == res else "1", _code(kotel, "1 2 3 4 5"))
                        bucket = by_uf.setdefault(uf, {}).setdefault(res, {})
                        bucket[key] = bucket.get(key, 0) + 1
            if progress: progress("Salvando o SINASC organizado por município neste computador")
            for uf in tb.PREDEFINED_UF_CODES:
                payload = {"formato": SINASC_FORMAT, "ano": year, "uf": uf, "atualizado": updated_at,
                           "municipios": {mun: [[*key, count] for key, count in rows.items()] for mun, rows in by_uf.get(uf, {}).items()}}
                temporary = folder / f"{uf}.tmp"
                with gzip.open(temporary, "wt", encoding="utf-8") as output:
                    json.dump(payload, output, ensure_ascii=True, separators=(",", ":"))
                temporary.replace(folder / f"{uf}.json.gz")
            done.write_text(json.dumps({"lidos": scanned, "atualizado": updated_at, "montado_em": time.time()}), encoding="utf-8")
        for old in (STUDIO_CACHE / "sinasc").glob(f"{year}-*"):
            if old != folder and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
        return folder, updated_at

    def _cube(self, recorte: dict[str, Any], progress=None) -> tuple[list[list], str]:
        folder, updated_at = self._build(recorte["ano"], progress)
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            data = json.load(stream)
        return data["municipios"].get(recorte["municipio"], []), updated_at

    def _ready_folder(self, year: int) -> Path | None:
        """Cubo já montado (o mais recente), sem baixar nem montar nada."""
        folders = [f for f in (STUDIO_CACHE / "sinasc").glob(f"{year}-*-f{SINASC_FORMAT}") if (f / "pronto.json").is_file()]
        return max(folders, key=lambda f: f.stat().st_mtime) if folders else None

    def published_months(self, recorte: dict[str, Any]) -> list[int]:
        # O catálogo é pedido na hora; montar o cubo leva um ou dois minutos e fica para o
        # primeiro cálculo, que roda em segundo plano.
        folder = self._ready_folder(recorte["ano"])
        if folder is None:
            raise FileNotFoundError("cubo do SINASC ainda não montado")
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            rows = json.load(stream)["municipios"].get(recorte["municipio"], [])
        return sorted({int(row[0]) for row in rows})

    def dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        return {}

    def all_municipalities(self, recorte: dict[str, Any], progress=None) -> list[str]:
        folder, _updated = self._build(recorte["ano"], progress)
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            return sorted(json.load(stream)["municipios"])

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        municipalities = municipalities or [recorte["municipio"]]
        if progress: progress(f"Lendo o SINASC {recorte['ano']} de {len(municipalities)} município(s)")
        folder, updated_at = self._build(recorte["ano"], progress)
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            cube = json.load(stream)["municipios"]
        wanted = set(recorte["meses"])
        facts = [tuple([int(row[0]), *[str(v) for v in row[1:-1]], code, int(row[-1])]) for code in municipalities for row in cube.get(code, []) if int(row[0]) in wanted]
        present = sorted({fact[0] for fact in facts})
        missing = [m for m in recorte["meses"] if m not in present]
        if missing:
            notes.insert(0, "Sem nascidos vivos de mães residentes no arquivo para: " + month_list(missing) + " (mês ainda não publicado ou sem registros).")
        _births, incomplete, _updated = sinasc_births(recorte["ano"], [recorte["municipio"]], [], None)
        gaps = sorted(incomplete & set(present))
        if gaps:
            notes.append("O SINASC preliminar ainda está incompleto em " + month_list(gaps) + ": os números desses meses tendem a subir com as atualizações.")
        if updated_at:
            notes.append(f"Arquivo anual do SINASC atualizado em {updated_at}.")
        return {"facts": facts, "dictionaries": {}, "published": present, "missing": missing, "incomplete": set(gaps)}

    def derived(self, name: str, fact: tuple, base) -> list[str]:
        return []

    def fact_filter(self, spec, base):
        return None

    def validate(self, spec, base, notes) -> None:
        return None

    def special(self, calc, calculation, row_code, col_code):
        return None

    def special_total(self, calc, calculation):
        return None

    def components(self, calc, calculation):
        return None

    def gap_months(self, calc) -> list[int]:
        return sorted(m for m in calc.ctx.get("incomplete", set()) if m in calc.months_in_scope)


SOURCES = {"pni": PniSource(), "sinasc": SinascSource()}


# ---------------------------------------------------------------------------
# SINAN · arboviroses (dengue, chikungunya e zika), por município de residência
# ---------------------------------------------------------------------------

SINAN_FORMAT = 1
SINAN_AGRAVOS = (("dengue", "sinan-dengue"), ("chikungunya", "sinan-chikungunya"), ("zika", "sinan-zika"))


def _sinan_age(raw: str) -> str:
    """NU_IDADE_N: primeiro dígito é a unidade (1 hora, 2 dia, 3 mês, 4 ano)."""
    value = re.sub(r"\D", "", raw or "")
    if len(value) < 2:
        return "ign"
    unit, amount = value[0], int(value[1:] or 0)
    if unit in "123":
        return "lt1"
    if unit != "4" or amount > 120:
        return "ign"
    for key, low, high in (("lt1", 0, 0), ("a1_4", 1, 4), ("a5_9", 5, 9), ("a10_19", 10, 19), ("a20_39", 20, 39), ("a40_59", 40, 59), ("a60", 60, 120)):
        if low <= amount <= high:
            return key
    return "ign"


def _sinan_situation(agravo: str, classification: str, criterion: str) -> str:
    """Mesmas regras do relatório pronto: confirmado, descartado, em investigação ou outro."""
    if agravo == "dengue":
        if classification in {"1", "2", "3", "4", "10", "11", "12"} and criterion in {"1", "2"}:
            return "confirmado"
        if classification == "5":
            return "descartado"
    elif agravo == "chikungunya":
        if classification == "13":
            return "confirmado"
        if classification == "5":
            return "descartado"
    else:
        if classification == "1":
            return "confirmado"
        if classification == "2":
            return "descartado"
    if classification in {"", "0", "8", "9"}:
        return "investigacao"
    return "outro"


def _sinan_class(agravo: str, classification: str) -> str:
    if agravo == "dengue":
        return {"10": "dengue", "1": "dengue", "11": "alarme", "2": "alarme", "12": "grave", "3": "grave", "4": "grave", "5": "descartado", "8": "inconclusivo"}.get(classification, "investigacao")
    if agravo == "chikungunya":
        return {"13": "chik", "5": "descartado", "8": "inconclusivo"}.get(classification, "investigacao")
    return {"1": "zika", "2": "descartado", "8": "inconclusivo"}.get(classification, "investigacao")


class SinanArboSource(SinascSource):
    """Cubo do SINAN (arboviroses) por UF e ano, montado a partir dos CSV anuais oficiais."""

    lifetime_current = 24 * 3600

    def _ready_folder(self, year: int) -> Path | None:
        folders = [f for f in (STUDIO_CACHE / "sinan").glob(f"{year}-*-f{SINAN_FORMAT}") if (f / "pronto.json").is_file()]
        return max(folders, key=lambda f: f.stat().st_mtime) if folders else None

    def _build(self, year: int, progress=None) -> tuple[Path, str]:
        ready = self._ready_folder(year)
        lifetime = self.lifetime_current if year == time.localtime().tm_year else 30 * 86400
        if ready and time.time() - (ready / "pronto.json").stat().st_mtime < lifetime:
            info = json.loads((ready / "pronto.json").read_text(encoding="utf-8"))
            return ready, info.get("atualizado", "")
        (STUDIO_CACHE / "sinan").mkdir(parents=True, exist_ok=True)
        with tb.interprocess_lock(STUDIO_CACHE / "sinan" / f"{year}.lock"):
            ready = self._ready_folder(year)
            if ready and time.time() - (ready / "pronto.json").stat().st_mtime < lifetime:
                return ready, json.loads((ready / "pronto.json").read_text(encoding="utf-8")).get("atualizado", "")
            folder = STUDIO_CACHE / "sinan" / f"{year}-{int(time.time())}-f{SINAN_FORMAT}"
            folder.mkdir(parents=True, exist_ok=True)
            by_uf: dict[str, dict[str, dict[tuple, int]]] = {}
            dates, read, skipped = [], 0, 0
            for agravo, report_id in SINAN_AGRAVOS:
                if progress: progress(f"Baixando o arquivo anual do SINAN · {agravo} {year} (só na primeira vez do dia)")
                try:
                    archive, updated_at = tb._sinan_dengue_archive(year, report_id, (lambda _p, stage: progress(stage)) if progress else None)
                except ValueError as exc:
                    if "ainda não está disponível" in str(exc):
                        continue
                    raise
                dates.append(f"{agravo} {updated_at}")
                try:
                    with zipfile.ZipFile(archive) as bundle:
                        member = next(e for e in bundle.infolist() if not e.is_dir() and e.filename.lower().endswith(".csv"))
                        with bundle.open(member) as binary, io.TextIOWrapper(binary, encoding="latin1", newline="") as stream:
                            reader = csv.reader(stream, delimiter=",")
                            fields = {name.lstrip("﻿").strip().upper(): i for i, name in enumerate(next(reader))}
                            need = ["NU_ANO", "ID_MUNICIP", "ID_MN_RESI", "DT_SIN_PRI", "SEM_PRI", "NU_IDADE_N", "CS_SEXO", "CS_GESTANT", "CS_RACA",
                                    "CLASSI_FIN", "CRITERIO", "EVOLUCAO", "HOSPITALIZ", "TPAUTOCTO"]
                            optional = {"CS_GESTANT", "HOSPITALIZ", "TPAUTOCTO", "CRITERIO"}  # nem todo agravo tem
                            missing = [n for n in need if n not in fields and n not in optional]
                            if missing:
                                raise ValueError(f"O CSV do SINAN ({agravo}) não tem as colunas " + ", ".join(missing) + ".")
                            idx = [fields.get(n, -1) for n in need]; width = max(idx)
                            for row in reader:
                                read += 1
                                if progress and read % 100000 == 0:
                                    progress(f"Organizando o SINAN {year} por município · {read:,} notificações lidas (só na primeira vez)".replace(",", "."))
                                if len(row) <= width:
                                    continue
                                (ano, notif, res, onset, week, age, sex, preg, race, classi, crit, evol, hosp, auto) = (row[i] if i >= 0 else "" for i in idx)
                                if ano.strip() != str(year):
                                    continue
                                born = tb._public_health_date(onset)
                                res = re.sub(r"\D", "", tb._sinan_code(res))[:6]
                                if born is None or born.year != year or len(res) != 6 or res == "000000":
                                    skipped += 1
                                    continue
                                uf = UF_BY_CODE.get(res[:2])
                                if not uf:
                                    continue
                                raw_week = re.sub(r"\D", "", week)
                                semana = str(int(raw_week[-2:])) if len(raw_week) >= 2 and 1 <= int(raw_week[-2:]) <= 53 else "0"
                                classi, crit, evol = tb._sinan_code(classi), tb._sinan_code(crit), tb._sinan_code(evol)
                                key = (born.month, semana, agravo, _sinan_class(agravo, classi), _sinan_situation(agravo, classi, crit),
                                       evol if evol in {"1", "2", "3", "4"} else "9", _code(sex.strip().upper().replace("M", "1").replace("F", "2"), "1 2"),
                                       _sinan_age(age), _code(race, "1 2 3 4 5"),
                                       "1" if tb._sinan_code(preg) in {"1", "2", "3", "4"} else ("0" if tb._sinan_code(preg) in {"5", "6"} else "9"),
                                       _code(tb._sinan_code(hosp), "1 2"), "0" if re.sub(r"\D", "", tb._sinan_code(notif))[:6] == res else "1",
                                       _code(tb._sinan_code(auto), "1 2 3"))
                                bucket = by_uf.setdefault(uf, {}).setdefault(res, {})
                                bucket[key] = bucket.get(key, 0) + 1
                finally:
                    archive.unlink(missing_ok=True)
            if not dates:
                raise ValueError(f"Os arquivos anuais do SINAN de {year} ainda não estão disponíveis.")
            if progress: progress("Salvando o SINAN organizado por município neste computador")
            for uf in tb.PREDEFINED_UF_CODES:
                payload = {"formato": SINAN_FORMAT, "ano": year, "uf": uf,
                           "municipios": {mun: [[*key, count] for key, count in rows.items()] for mun, rows in by_uf.get(uf, {}).items()}}
                temporary = folder / f"{uf}.tmp"
                with gzip.open(temporary, "wt", encoding="utf-8") as output:
                    json.dump(payload, output, ensure_ascii=True, separators=(",", ":"))
                temporary.replace(folder / f"{uf}.json.gz")
            updated = "; ".join(dates)
            (folder / "pronto.json").write_text(json.dumps({"lidos": read, "sem_residencia_ou_data": skipped, "atualizado": updated, "montado_em": time.time()}), encoding="utf-8")
        for old in (STUDIO_CACHE / "sinan").glob(f"{year}-*"):
            if old != folder and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
        return folder, updated

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        municipalities = municipalities or [recorte["municipio"]]
        if progress: progress(f"Lendo o SINAN {recorte['ano']} de {len(municipalities)} município(s)")
        folder, updated_at = self._build(recorte["ano"], progress)
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            cube = json.load(stream)["municipios"]
        wanted = set(recorte["meses"])
        facts = [tuple([int(row[0]), *[str(v) for v in row[1:-1]], code, int(row[-1])]) for code in municipalities for row in cube.get(code, []) if int(row[0]) in wanted]
        present = sorted({fact[0] for fact in facts})
        if updated_at:
            notes.append(f"Arquivos anuais do SINAN atualizados em: {updated_at}.")
        return {"facts": facts, "dictionaries": {}, "published": present or list(recorte["meses"]), "missing": [], "incomplete": set()}


SOURCES["sinan_arbo"] = SinanArboSource()


# ---------------------------------------------------------------------------
# SINAN em DBC (arquivos nacionais do DATASUS): fonte configurada pelo JSON da base
# ---------------------------------------------------------------------------
# A seção "extracao" do JSON diz quais arquivos ler (prefixo, como TUBE ou HANS), que campo é
# a data de referência e o município, como cada dimensão é tirada da ficha e que números
# somar (por exemplo, contatos examinados). Regras que não cabem num de-para (quem entra no
# indicador do PQA-VS) são funções nomeadas aqui embaixo, as mesmas do relatório pronto.

SINAN_DBC_FORMAT = 2


def _tb_lab(row) -> bool:
    return row["BACILOSC_E"] == "1" or row["BACILOS_E2"] == "1" or row["CULTURA_ES"] == "1" or tb._sinan_code(row["TEST_MOLEC"]) in {"1", "2"}


DBC_RULES = {
    # Confirmação laboratorial da tuberculose: baciloscopia, cultura ou teste rápido molecular positivo.
    "tb_laboratorio": (("BACILOSC_E", "BACILOS_E2", "CULTURA_ES", "TEST_MOLEC"), lambda row: "1" if _tb_lab(row) else "0"),
    # PQA-VS indicador 10: caso novo (1, 4 ou 6), forma pulmonar (1 ou 3), sem mudança de diagnóstico, com confirmação laboratorial.
    "tb_indicador10": (("TRATAMENTO", "FORMA", "SITUA_ENCE", "BACILOSC_E", "BACILOS_E2", "CULTURA_ES", "TEST_MOLEC"),
                       lambda row: "1" if (tb._sinan_code(row["TRATAMENTO"]) in {"1", "4", "6"} and tb._sinan_code(row["FORMA"]) in {"1", "3"}
                                           and tb._sinan_code(row["SITUA_ENCE"]) != "6" and _tb_lab(row)) else "0"),
    # PQA-VS indicador 9: caso novo, sem erro diagnóstico nem transferência; PB com PQT/PB ou MB com PQT/MB.
    "hans_indicador9": (("MODOENTR", "TPALTA_N", "CLASSATUAL", "ESQ_ATU_N"),
                        lambda row: ("pb" if tb._sinan_code(row["CLASSATUAL"]) == "1" and tb._sinan_code(row["ESQ_ATU_N"]) == "1"
                                     else "mb" if tb._sinan_code(row["CLASSATUAL"]) == "2" and tb._sinan_code(row["ESQ_ATU_N"]) == "2" else "nao")
                        if tb._sinan_code(row["MODOENTR"]) == "1" and tb._sinan_code(row["TPALTA_N"]) not in {"3", "4", "5", "8", "9"} else "nao"),
    # Chagas crônica: tratamento com benznidazol ou nifurtimox.
    "chagas_tratado": (("TRAT_BNZ", "TRAT_NFX"), lambda row: "1" if "sim" in {tb._chagas_text(row["TRAT_BNZ"]), tb._chagas_text(row["TRAT_NFX"])} else "0"),
    # Sífilis congênita que entra no painel do DATHI: recente (1), aborto (3) e natimorto (4).
    "sifc_conta": (("EVO_DIAG_N",), lambda row: "1" if tb._sinan_code(row["EVO_DIAG_N"]) in {"1", "3", "4"} else "0"),
}


class SinanDbcSource(SinascSource):
    """Cubos por arquivo nacional (prefixo + ano do arquivo); a base soma os anos de arquivo pedidos."""

    def __init__(self, base_data: dict[str, Any]):
        self.base_id = base_data["id"]
        self.spec = base_data["extracao"]
        self.dims = [f for f in base_data["campos"] if f != "mes"]
        self.values = list(base_data.get("valores") or [])

    # ---- arquivos e cubos ---------------------------------------------------
    def _folder(self, prefix: str, file_year: int) -> Path:
        return STUDIO_CACHE / "sinan_dbc" / self.base_id / f"{prefix}-{file_year}"

    def _ready(self, prefix: str, file_year: int) -> dict | None:
        marker = self._folder(prefix, file_year) / f"pronto-f{SINAN_DBC_FORMAT}.json"
        if not marker.is_file():
            return None
        info = json.loads(marker.read_text(encoding="utf-8"))
        info["_age"] = time.time() - marker.stat().st_mtime
        return info

    def _fresh(self, info: dict | None) -> bool:
        if not info:
            return False
        lifetime = 86400 if info.get("ausente") else 60 * 86400 if info.get("estagio") == "FINAIS" else 7 * 86400
        return info["_age"] < lifetime

    def _file_spec(self, item: dict[str, Any]) -> dict[str, Any]:
        merged = {k: v for k, v in self.spec.items() if k != "arquivos"}
        merged.update(item)
        merged["campos"] = {**(self.spec.get("campos") or {}), **(item.get("campos") or {})}
        merged["valores"] = {**(self.spec.get("valores") or {}), **(item.get("valores") or {})}
        return merged

    def _build_file(self, item: dict[str, Any], file_year: int, progress=None) -> dict:
        spec = self._file_spec(item)
        prefix = spec["prefixo"]
        info = self._ready(prefix, file_year)
        if self._fresh(info) or file_year > time.localtime().tm_year:
            return info or {"ausente": True}
        folder = self._folder(prefix, file_year)
        folder.mkdir(parents=True, exist_ok=True)
        with tb.interprocess_lock(folder / "montagem.lock"):
            info = self._ready(prefix, file_year)
            if self._fresh(info):
                return info
            if progress: progress(f"Baixando {prefix} {file_year} do DATASUS (só na primeira vez)")
            dbc, stage = tb._sinan_dbc_download(prefix, file_year, (lambda _p, s: progress(s)) if progress else None)
            marker = folder / f"pronto-f{SINAN_DBC_FORMAT}.json"
            if dbc is None:
                marker.write_text(json.dumps({"ausente": True, "montado_em": time.time()}), encoding="utf-8")
                return {"ausente": True, "_age": 0}
            dbf = None
            try:
                dbf = Path(tb.decompress(dbc))
                fields: list[str] = list(spec["data"]) + list(spec["municipio"])
                if spec.get("ano_da_ficha"): fields.append(spec["ano_da_ficha"])
                for rule in spec["campos"].values():
                    source = rule.get("de")
                    if isinstance(source, list): fields.extend(source)
                    elif source: fields.append(source)
                    if rule.get("tipo") == "regra": fields.extend(DBC_RULES[rule["regra"]][0])
                    if rule.get("tipo") == "lista": fields.extend(rule["itens"].values())
                for rule in spec["valores"].values():
                    fields.append(rule["de"])
                _c, _h, _r, layout = tb.dbf_layout(dbf)
                fields = [f for f in dict.fromkeys(fields)]
                absent = [f for f in fields if f not in layout]
                if absent:
                    raise ValueError(f"O arquivo {prefix} {file_year} não tem os campos " + ", ".join(absent) + ".")
                by_uf: dict[str, dict[str, dict[tuple, list[int]]]] = {}
                processed = [0]
                parse_date = tb._chagas_br_date if spec.get("data_formato") == "dd/mm/aaaa" else tb._pqavs_date

                def scan(done, total):
                    if progress: progress(f"Organizando {prefix} {file_year} por município · {done:,} de {total:,} fichas (só na primeira vez)".replace(",", "."))

                for raw in tb.iter_dbf_fields(dbf, fields, processed_counter=processed, scan_callback=scan):
                    row = dict(zip(fields, raw))
                    when = next((d for d in (parse_date(row[f]) for f in spec["data"]) if d), None)
                    town = next((m for m in (tb._pqavs_municipality(row[f]) for f in spec["municipio"]) if m), "")
                    if when is None or not town:
                        continue
                    uf = UF_BY_CODE.get(town[:2])
                    if not uf:
                        continue
                    if spec.get("ano_da_ficha"):
                        # Ano de referência é o da ficha (NU_ANO), como no relatório pronto; datas de
                        # outro ano caem em janeiro ou dezembro.
                        year = tb._pqavs_year(row[spec["ano_da_ficha"]]) or when.year
                        if year != file_year:
                            continue
                        month = when.month if when.year == year else (1 if when.year < year else 12)
                        key = [year, month]
                    else:
                        key = [when.year, when.month]
                    for dim in self.dims:
                        rule = spec["campos"].get(dim)
                        if rule is None:
                            key.append(str((spec.get("constantes") or {}).get(dim, "9")))
                            continue
                        kind = rule.get("tipo", "codigo")
                        if kind == "regra":
                            key.append(DBC_RULES[rule["regra"]][1](row))
                        elif kind == "idade_sinan":
                            key.append(_sinan_age(row[rule["de"]]))
                        elif kind == "sexo":
                            key.append({"M": "1", "F": "2"}.get(row[rule["de"]].strip().upper()[:1], "9"))
                        elif kind == "lista":
                            yes = rule.get("sim", "1")
                            key.append(",".join(code for code, field in rule["itens"].items() if tb._sinan_code(row[field]).lstrip("0") == yes))
                        elif kind == "igual":
                            first, second = (tb._pqavs_municipality(row[f]) for f in rule["de"])
                            key.append("0" if first and first == second else "1")
                        elif kind == "texto":
                            value = tb._chagas_text(row[rule["de"]])
                            value = (rule.get("mapa") or {}).get(value, rule.get("padrao", "9") if value else rule.get("vazio", "9"))
                            key.append(value)
                        else:
                            value = tb._sinan_code(row[rule["de"]])
                            value = value.lstrip("0") or value
                            value = (rule.get("mapa") or {}).get(value, value)
                            key.append(value if not rule.get("validos") or value in rule["validos"] else rule.get("padrao", "9"))
                    numbers = [tb._pqavs_int(row[spec["valores"][name]["de"]]) if name in spec["valores"] else 0 for name in self.values]
                    bucket = by_uf.setdefault(uf, {}).setdefault(town, {})
                    current = bucket.setdefault(tuple(key), [0] * (len(numbers) + 1))
                    for i, n in enumerate(numbers):
                        current[i] += n
                    current[-1] += 1
                for uf in tb.PREDEFINED_UF_CODES:
                    payload = {"formato": SINAN_DBC_FORMAT, "prefixo": prefix, "ano_arquivo": file_year,
                               "municipios": {m: [[*k, *v] for k, v in rows.items()] for m, rows in by_uf.get(uf, {}).items()}}
                    temporary = folder / f"{uf}.tmp"
                    with gzip.open(temporary, "wt", encoding="utf-8") as output:
                        json.dump(payload, output, ensure_ascii=True, separators=(",", ":"))
                    temporary.replace(folder / f"{uf}.json.gz")
                info = {"estagio": stage, "fichas": processed[0], "montado_em": time.time(), "data_download": time.strftime("%Y-%m-%d")}
                marker.write_text(json.dumps(info), encoding="utf-8")
                info["_age"] = 0
                return info
            finally:
                dbc.unlink(missing_ok=True)
                if dbf is not None:
                    dbf.unlink(missing_ok=True)

    def _files(self, recorte: dict[str, Any]):
        items = self.spec.get("arquivos") or [{}]
        for item in items:
            for offset in self.spec.get("anos_arquivo") or [0]:
                yield item, recorte["ano"] + offset

    def _rows(self, recorte, item, file_year) -> dict[str, list]:
        spec = self._file_spec(item)
        folder = self._folder(spec["prefixo"], file_year)
        path = folder / f"{recorte['uf']}.json.gz"
        if not path.is_file():
            return {}
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            return json.load(stream)["municipios"]

    def published_months(self, recorte: dict[str, Any]) -> list[int]:
        ready = [(item, year) for item, year in self._files(recorte) if self._ready(self._file_spec(item)["prefixo"], year)]
        if not ready:
            raise FileNotFoundError("arquivos do SINAN ainda não organizados")
        months = set()
        for item, year in ready:
            rows = self._rows(recorte, item, year).get(recorte["municipio"], [])
            months.update(int(r[1]) for r in rows if int(r[0]) == recorte["ano"])
        return sorted(months) or list(range(1, 13))

    def all_municipalities(self, recorte: dict[str, Any], progress=None) -> list[str]:
        towns = set()
        for item, year in self._files(recorte):
            self._build_file(item, year, progress)
            towns.update(self._rows(recorte, item, year).keys())
        return sorted(towns)

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        municipalities = municipalities or [recorte["municipio"]]
        wanted = set(recorte["meses"]); facts = []; stages = []; missing_files = []
        n_values = len(self.values)
        failed = []
        for item, year in self._files(recorte):
            prefix = self._file_spec(item)["prefixo"]
            try:
                info = self._build_file(item, year, progress)
            except ValueError as exc:
                # O arquivo do ano seguinte só completa o ano pedido (notificações atrasadas):
                # se o portal falhar, o cálculo segue com aviso; o do próprio ano é obrigatório.
                if year == recorte["ano"]:
                    raise
                failed.append(f"{prefix} {year}")
                continue
            if info.get("ausente"):
                missing_files.append(f"{prefix} {year}")
                continue
            stages.append(f"{prefix} {year} ({'base final' if info.get('estagio') == 'FINAIS' else 'base preliminar'}, baixado em {info.get('data_download', '?')})")
            cube = self._rows(recorte, item, year)
            for town in municipalities:
                for row in cube.get(town, []):
                    if int(row[0]) != recorte["ano"] or int(row[1]) not in wanted:
                        continue
                    dims = [str(v) for v in row[2:2 + len(self.dims)]]
                    numbers = [int(v) for v in row[2 + len(self.dims):2 + len(self.dims) + n_values]]
                    facts.append(tuple([int(row[1]), *dims, town, *numbers, int(row[-1])]))
        if not stages:
            raise ValueError("O DATASUS ainda não publicou os arquivos do SINAN para este período. Isso não significa zero casos.")
        notes.append("Arquivos do SINAN lidos: " + "; ".join(stages) + ".")
        if missing_files:
            notes.append("Ainda não publicados (não representam zero): " + ", ".join(missing_files) + ".")
        if failed:
            notes.insert(0, "O DATASUS não entregou agora " + ", ".join(failed) + ": casos de " + str(recorte["ano"]) + " notificados no ano seguinte ficaram de fora. Tente de novo mais tarde.")
        present = sorted({f[0] for f in facts})
        return {"facts": facts, "dictionaries": {}, "published": present or list(recorte["meses"]), "missing": [], "incomplete": set()}
