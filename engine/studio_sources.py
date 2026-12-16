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
import os
import re
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import lru_cache
from itertools import product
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
        """Monta um cubo por UF a partir do CSV oficial e apaga o pacote anual depois."""
        lifetime = 24 * 3600 if year == time.localtime().tm_year else 30 * 86400
        ready = self._ready_folder(year)
        if ready and time.time() - (ready / "pronto.json").stat().st_mtime < lifetime:
            return ready, json.loads((ready / "pronto.json").read_text(encoding="utf-8")).get("atualizado", "")
        archive, updated_at = tb._sinasc_archive(year, (lambda _p, stage: progress(stage)) if progress else None)
        stamp = f"{int(time.time())}-f{SINASC_FORMAT}"
        folder = STUDIO_CACHE / "sinasc" / f"{year}-{stamp}"
        done = folder / "pronto.json"
        folder.mkdir(parents=True, exist_ok=True)
        with tb.interprocess_lock(STUDIO_CACHE / "sinasc" / f"{year}.lock"):
            ready = self._ready_folder(year)
            if ready and time.time() - (ready / "pronto.json").stat().st_mtime < lifetime:
                shutil.rmtree(folder, ignore_errors=True)
                return ready, json.loads((ready / "pronto.json").read_text(encoding="utf-8")).get("atualizado", "")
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
                    output.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))  # dumps usa o codificador em C
                temporary.replace(folder / f"{uf}.json.gz")
            done.write_text(json.dumps({"lidos": scanned, "atualizado": updated_at, "montado_em": time.time()}), encoding="utf-8")
        for old in (STUDIO_CACHE / "sinasc").glob(f"{year}-*"):
            if old != folder and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
        # O resumo de nascidos por município (usado na cobertura vacinal) sai do mesmo pacote: monta
        # agora, enquanto ele está aqui, e depois apaga o pacote anual (não fica salvo no computador).
        try:
            tb._sinasc_resident_births(year, None)
        except Exception:
            pass
        archive.unlink(missing_ok=True)
        archive.with_suffix(".json").unlink(missing_ok=True)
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

SINAN_FORMAT = 2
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


@lru_cache(maxsize=64)
def _sinan_first_week(year: int) -> date:
    # A SE começa no domingo; a SE 01 é a semana que contém 4 de janeiro.
    jan4 = date(year, 1, 4)
    return jan4 - timedelta(days=(jan4.weekday() + 1) % 7)


def _sinan_arbo_week(onset: date, raw: str) -> tuple[int, str]:
    code = tb._sinan_code(raw)
    if code.isascii() and code.isdecimal() and len(code) == 6:
        epi_year, week = int(code[:4]), int(code[4:])
        if abs(epi_year - onset.year) <= 1 and 1 <= week <= 53:
            return epi_year, str(week)
    # Sem uma semana válida na fonte, preserve a categoria "Sem semana".
    year = onset.year
    if onset.month == 1 and onset < _sinan_first_week(year):
        year -= 1
    elif onset.month == 12 and onset >= _sinan_first_week(year + 1):
        year += 1
    return year, "0"


class SinanArboSource(SinascSource):
    """Cubo do SINAN (arboviroses) por UF e ano, montado a partir dos CSV anuais oficiais."""

    lifetime_current = 24 * 3600

    def _ready_folder(self, year: int) -> Path | None:
        folders = [f for f in (STUDIO_CACHE / "sinan").glob(f"{year}-*-f{SINAN_FORMAT}") if (f / "pronto.json").is_file()]
        return max(folders, key=lambda f: f.stat().st_mtime) if folders else None

    def _build(self, year: int, progress=None) -> tuple[Path, str]:
        ready = self._ready_folder(year)
        # O ano anterior ainda recebe notificações do arquivo do ano corrente.
        current_year = date.today().year
        lifetime = self.lifetime_current if year >= current_year - 1 else 30 * 86400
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
            dates, gaps, read, skipped = [], [], 0, 0
            # Os arquivos são particionados por ano de notificação. O seguinte
            # pode completar o ano de início dos sintomas. Se a SE 01 começa
            # em dezembro, o anterior também pode conter casos do ano epidemiológico.
            file_years = [year]
            if _sinan_first_week(year).year < year:
                file_years.insert(0, year - 1)
            if year < current_year:
                file_years.append(year + 1)
            for file_year, (agravo, report_id) in product(file_years, SINAN_AGRAVOS):
                file_year_text = str(file_year)
                if progress: progress(f"Baixando o arquivo anual do SINAN · {agravo} {file_year}")
                try:
                    archive, updated_at = tb._sinan_dengue_archive(file_year, report_id, (lambda _p, stage: progress(stage)) if progress else None)
                except ValueError as exc:
                    if "ainda não está disponível" in str(exc) or file_year != year:
                        gaps.append(f"{agravo} {file_year}")
                        continue
                    raise
                dates.append(f"{agravo} {file_year}: {updated_at}")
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
                                if ano.strip() != file_year_text:
                                    continue
                                born = tb._public_health_date(onset)
                                res = re.sub(r"\D", "", tb._sinan_code(res))[:6]
                                if born is None or len(res) != 6 or res == "000000":
                                    skipped += 1
                                    continue
                                uf = UF_BY_CODE.get(res[:2])
                                if not uf:
                                    continue
                                epi_year, semana = _sinan_arbo_week(born, week)
                                if born.year != year and epi_year != year:
                                    continue
                                classi, crit, evol = tb._sinan_code(classi), tb._sinan_code(crit), tb._sinan_code(evol)
                                key = (born.year, epi_year, born.month, semana, agravo, _sinan_class(agravo, classi), _sinan_situation(agravo, classi, crit),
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
                    output.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))  # dumps usa o codificador em C
                temporary.replace(folder / f"{uf}.json.gz")
            updated = "; ".join(dates)
            marker = folder / "pronto.tmp"
            marker.write_text(json.dumps({"lidos": read, "sem_residencia_ou_data": skipped, "atualizado": updated,
                                          "arquivos_indisponiveis": gaps, "montado_em": time.time()}), encoding="utf-8")
            marker.replace(folder / "pronto.json")
        for old in (STUDIO_CACHE / "sinan").glob(f"{year}-*-f{SINAN_FORMAT}"):
            if old != folder and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
        return folder, updated

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        municipalities = municipalities or [recorte["municipio"]]
        if progress: progress(f"Lendo o SINAN {recorte['ano']} de {len(municipalities)} município(s)")
        folder, updated_at = self._build(recorte["ano"], progress)
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            cube = json.load(stream)["municipios"]
        weekly = (
            "semana" in (spec.get("linhas") or []) + (spec.get("colunas") or [])
            or any(f.get("campo") == "semana" for f in spec.get("filtros") or [])
        )
        year = recorte["ano"]
        wanted = set(recorte["meses"])
        facts, present = [], set()
        for code in municipalities:
            for civil_year, epi_year, month, *row in cube.get(code, []):
                if (epi_year if weekly else civil_year) != year:
                    continue
                # O recorte semanal inclui a semana de borda inteira em jan/dez.
                # A dimensão mês na tabela continua mostrando o mês real dos sintomas.
                cut_month = 1 if civil_year < year else 12 if civil_year > year else month
                if cut_month in wanted:
                    facts.append((month, *map(str, row[:-1]), code, int(row[-1])))
                    present.add(month)
        if weekly:
            notes.append(
                f"Recorte por ano epidemiológico ({year}). As semanas de borda entram em janeiro/dezembro "
                "no recorte; o agrupamento por mês mostra o mês real de início dos sintomas."
            )
        if updated_at:
            notes.append(f"Arquivos anuais do SINAN atualizados em: {updated_at}.")
        coverage = json.loads((folder / "pronto.json").read_text(encoding="utf-8"))
        gaps = coverage.get("arquivos_indisponiveis") or []
        if gaps:
            notes.append("Arquivos do SINAN não consultados: " + ", ".join(gaps) + ". Os totais podem mudar quando esses arquivos estiverem disponíveis.")
        if year == date.today().year:
            notes.append("O arquivo do ano seguinte ainda não foi consultado; notificações tardias podem alterar os totais.")
        return {"facts": facts, "dictionaries": {}, "published": sorted(present) or list(recorte["meses"]), "missing": [], "incomplete": set()}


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
                        output.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))  # dumps usa o codificador em C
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


# ---------------------------------------------------------------------------
# Cubos anuais por UF a partir de CSV oficiais grandes (SIM e SIVEP-Gripe)
# ---------------------------------------------------------------------------

class AnnualCubeSource(SinascSource):
    """Lê o arquivo anual uma vez (em fluxo), soma por município de residência e guarda um cubo
    por UF. Cada fonte só diz como baixar o arquivo e que chave tirar de cada registro."""

    folder = "anual"
    fmt = 1
    label = "Arquivo anual"
    lifetime_current = 24 * 3600

    def rows(self, year: int, progress=None):  # pragma: no cover - definido em cada fonte
        raise NotImplementedError

    def _ready_folder(self, year: int) -> Path | None:
        folders = [f for f in (STUDIO_CACHE / self.folder).glob(f"{year}-*-f{self.fmt}") if (f / "pronto.json").is_file()]
        return max(folders, key=lambda f: f.stat().st_mtime) if folders else None

    def _lifetime(self, year: int) -> float:
        return self.lifetime_current if year == time.localtime().tm_year else 30 * 86400

    def _build(self, year: int, progress=None) -> tuple[Path, str]:
        lifetime = self._lifetime(year)
        ready = self._ready_folder(year)
        if ready and time.time() - (ready / "pronto.json").stat().st_mtime < lifetime:
            return ready, json.loads((ready / "pronto.json").read_text(encoding="utf-8")).get("atualizado", "")
        root = STUDIO_CACHE / self.folder
        root.mkdir(parents=True, exist_ok=True)
        with tb.interprocess_lock(root / f"{year}.lock"):
            ready = self._ready_folder(year)
            if ready and time.time() - (ready / "pronto.json").stat().st_mtime < lifetime:
                return ready, json.loads((ready / "pronto.json").read_text(encoding="utf-8")).get("atualizado", "")
            folder = root / f"{year}-{int(time.time())}-f{self.fmt}"
            folder.mkdir(parents=True, exist_ok=True)
            by_uf: dict[str, dict[str, dict[tuple, int]]] = {}
            self.updated_at = ""
            self.names_by_uf: dict[str, dict[str, str]] = {}
            read = 0
            for town, key in self.rows(year, progress):
                read += 1
                uf = UF_BY_CODE.get(town[:2])
                if not uf:
                    continue
                bucket = by_uf.setdefault(uf, {}).setdefault(town, {})
                bucket[key] = bucket.get(key, 0) + 1
            if progress: progress(f"Salvando o {self.label} organizado por município neste computador")
            for uf in tb.PREDEFINED_UF_CODES:
                payload = {"formato": self.fmt, "ano": year, "uf": uf, "nomes": self.names_by_uf.get(uf, {}),
                           "municipios": {mun: [[*key, count] for key, count in rows.items()] for mun, rows in by_uf.get(uf, {}).items()}}
                temporary = folder / f"{uf}.tmp"
                with gzip.open(temporary, "wt", encoding="utf-8") as output:
                    output.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))  # dumps usa o codificador em C
                temporary.replace(folder / f"{uf}.json.gz")
            updated = self.updated_at
            (folder / "pronto.json").write_text(json.dumps({"lidos": read, "atualizado": updated, "montado_em": time.time()}), encoding="utf-8")
        for old in root.glob(f"{year}-*"):
            if old != folder and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
        return folder, updated

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        municipalities = municipalities or [recorte["municipio"]]
        if progress: progress(f"Lendo o {self.label} {recorte['ano']} de {len(municipalities)} município(s)")
        folder, updated_at = self._build(recorte["ano"], progress)
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            cube = json.load(stream)["municipios"]
        wanted = set(recorte["meses"])
        facts = [tuple([int(row[0]), *[str(v) for v in row[1:-1]], code, int(row[-1])]) for code in municipalities for row in cube.get(code, []) if int(row[0]) in wanted]
        present = sorted({fact[0] for fact in facts})
        if updated_at:
            notes.append(f"{self.label} atualizado em {updated_at}.")
        return {"facts": facts, "dictionaries": self.dictionaries(recorte), "published": present or list(recorte["meses"]), "missing": [], "incomplete": set()}


SIM_AGE_BANDS = (("lt1", 0, 0), ("a1_4", 1, 4), ("a5_9", 5, 9), ("a10_19", 10, 19), ("a20_39", 20, 39), ("a40_59", 40, 59),
                 ("a60_69", 60, 69), ("a70_79", 70, 79), ("a80", 80, 200))


def _sim_age(raw: str) -> str:
    """IDADE do SIM: 1º dígito é a unidade (0 minuto, 1 hora, 2 dia, 3 mês, 4 ano, 5 = 100 anos ou mais)."""
    value = re.sub(r"\D", "", raw or "")
    if len(value) != 3:
        return "ign"
    unit, amount = value[0], int(value[1:])
    if unit in "0123":
        return "lt1"
    if unit == "5":
        return "a80"
    if unit != "4":
        return "ign"
    return next((key for key, low, high in SIM_AGE_BANDS if low <= amount <= high), "ign")


def _cid_chapter(cause: str) -> str:
    for index, (start, end, _label) in enumerate(tb.SIM_CID_CHAPTERS, 1):
        if start <= cause <= end:
            return f"c{index:02d}"
    return "ni"


class SimSource(AnnualCubeSource):
    """SIM: óbitos não fetais (CSV anual "Mortalidade Geral" do Ministério da Saúde), por residência."""

    folder = "sim"
    fmt = 1
    label = "SIM (Mortalidade Geral)"

    def dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        names = tb._sim_cid_names()
        out = {code: f"{code} · {name}" for code, name in names.items()}
        out["NI"] = "Causa não informada"
        return {"cid": out}

    def rows(self, year: int, progress=None):
        if progress: progress(f"Baixando o arquivo anual do SIM {year} (só na primeira vez)")
        archive, updated_at = tb._sinan_dengue_archive(year, "sim-mortalidade", (lambda _p, stage: progress(stage)) if progress else None)
        self.updated_at = updated_at
        try:
            with zipfile.ZipFile(archive) as bundle:
                member = next(item for item in bundle.infolist() if item.filename.replace("\\", "/").rsplit("/", 1)[-1].casefold() == f"mortalidade_geral_{year}.csv")
                with bundle.open(member) as binary, io.TextIOWrapper(binary, encoding="latin1", newline="") as stream:
                    reader = csv.reader(stream, delimiter=";")
                    fields = {name.lstrip("﻿").strip().upper(): i for i, name in enumerate(next(reader))}
                    need = ["TIPOBITO", "DTOBITO", "CODMUNRES", "CODMUNOCOR", "CAUSABAS", "CIRCOBITO", "IDADE", "SEXO", "RACACOR",
                            "ESC2010", "ESTCIV", "LOCOCOR", "ASSISTMED", "NECROPSIA"]
                    missing = [n for n in need if n not in fields]
                    if missing:
                        raise ValueError("O CSV do SIM não tem as colunas " + ", ".join(missing) + ".")
                    idx = [fields[n] for n in need]
                    width = max(idx)
                    for number, row in enumerate(reader, 1):
                        if progress and number % 200000 == 0:
                            progress(f"Organizando o SIM {year} por município · {number:,} óbitos lidos (só na primeira vez)".replace(",", "."))
                        if len(row) <= width:
                            continue
                        (kind, raw_date, res, occ, cause, circ, age, sex, race, esc, civil, place, assist, necro) = (row[i] for i in idx)
                        if kind.strip() != "2":
                            continue
                        died = tb._public_health_date(raw_date)
                        res = re.sub(r"\D", "", res)[:6]
                        if died is None or died.year != year or len(res) != 6 or res in {"000000", "999999"}:
                            continue
                        cause = re.sub(r"[^A-Z0-9]", "", cause.upper())[:3] or "NI"
                        sex = {"M": "1", "F": "2"}.get(sex.strip().upper(), sex.strip())
                        key = (died.month, _cid_chapter(cause) if cause != "NI" else "ni", cause, _code(circ, "1 2 3 4"),
                               _sim_age(age), _code(sex, "1 2"), _code(race, "1 2 3 4 5"), _code(esc, "0 1 2 3 4 5"),
                               _code(civil, "1 2 3 4 5"), _code(place, "1 2 3 4 5 6"), _code(assist, "1 2"), _code(necro, "1 2"),
                               "0" if re.sub(r"\D", "", occ)[:6] == res else "1")
                        yield res, key
        finally:
            archive.unlink(missing_ok=True)


class SragSource(AnnualCubeSource):
    """SIVEP-Gripe: casos de síndrome respiratória aguda grave hospitalizados ou óbitos, por residência."""

    folder = "srag"
    fmt = 1
    label = "SIVEP-Gripe (SRAG)"
    lifetime_current = 24 * 3600

    def rows(self, year: int, progress=None):
        import urllib.request
        if progress: progress("Localizando o arquivo anual de SRAG no portal de dados abertos")
        request = urllib.request.Request("https://dadosabertos.saude.gov.br/dataset/srag-2019-a-2026", headers={"User-Agent": "TabulaSUS/1.0", "Accept": "text/html"})
        with tb.open_verified_https(request, "dadosabertos.saude.gov.br", 35) as response:
            catalog = response.read(8 * 1024 * 1024 + 1).decode("utf-8", "replace")
        pattern = rf"https://s3\.sa-east-1\.amazonaws\.com/ckan\.saude\.gov\.br/SRAG/{year}/INFLUD{year % 100:02d}-(\d{{2}})-(\d{{2}})-(\d{{4}})\.csv"
        links = {m.group(0): (int(m.group(3)), int(m.group(2)), int(m.group(1))) for m in re.finditer(pattern, catalog, flags=re.I)}
        if not links:
            raise ValueError(f"O portal ainda não oferece o arquivo de SRAG de {year}.")
        url = max(links, key=links.get)
        y, m, d = links[url]
        self.updated_at = f"{y}-{m:02d}-{d:02d}"
        if progress: progress(f"Lendo o arquivo anual de SRAG {year} (só na primeira vez do dia; pode levar alguns minutos)")
        request = urllib.request.Request(url, headers={"User-Agent": "TabulaSUS/1.0", "Accept": "text/csv"})
        with tb.open_verified_https(request, tb.SINAN_DENGUE_ARCHIVE_HOST, 120) as response:
            size = int(response.headers.get("Content-Length") or 0)
            if not 0 < size <= 900 * 1024 * 1024:
                raise ValueError("O tamanho do arquivo oficial de SRAG não está dentro do limite seguro.")
            with io.TextIOWrapper(response, encoding="utf-8-sig", errors="replace", newline="") as stream:
                reader = csv.reader(stream, delimiter=";")
                fields = {name.strip().strip('"'): i for i, name in enumerate(next(reader, []))}
                need = ["DT_SIN_PRI", "SEM_PRI", "CO_MUN_RES", "CLASSI_FIN", "PCR_VSR", "AN_VSR", "UTI", "EVOLUCAO", "TP_IDADE", "NU_IDADE_N",
                        "CS_SEXO", "CS_RACA", "HOSPITAL", "VACINA", "VACINA_COV", "CS_GESTANT", "FATOR_RISC", "SUPORT_VEN"]
                missing = [n for n in need if n not in fields]
                if missing:
                    raise ValueError("O arquivo de SRAG não tem as colunas " + ", ".join(missing) + ".")
                idx = [fields[n] for n in need]
                width = max(idx)
                for number, row in enumerate(reader, 1):
                    if progress and number % 50000 == 0:
                        progress(f"Organizando a SRAG {year} por município · {number:,} notificações lidas (só na primeira vez)".replace(",", "."))
                    if len(row) <= width:
                        continue
                    (onset_raw, week_raw, res, classi, pcr_vsr, an_vsr, icu, evol, age_unit, age, sex, race, hosp, flu_vac, covid_vac,
                     pregnant, risk, vent) = (row[i].strip() for i in idx)
                    res = re.sub(r"\D", "", res)[:6]
                    try:
                        onset = date.fromisoformat(onset_raw[:10])
                    except ValueError:
                        continue
                    if onset.year != year or len(res) != 6 or not week_raw.isdigit() or not 1 <= int(week_raw) <= 53:
                        continue
                    if classi == "1": agent = "influenza"
                    elif classi == "5": agent = "covid"
                    elif classi == "2": agent = "vsr" if pcr_vsr == "1" or an_vsr == "1" else "outro_virus"
                    elif classi == "3": agent = "outro_agente"
                    elif classi == "4": agent = "nao_especificada"
                    else: agent = "investigacao"
                    if age_unit in {"1", "2"} or (age_unit == "3" and age.isdigit() and int(age) < 1):
                        band = "lt1"
                    elif age_unit == "3" and age.isdigit():
                        years = int(age)
                        band = next((k for k, lo, hi in (("a1_4", 1, 4), ("a5_9", 5, 9), ("a10_19", 10, 19), ("a20_39", 20, 39), ("a40_59", 40, 59),
                                                         ("a60_69", 60, 69), ("a70_79", 70, 79), ("a80", 80, 200)) if lo <= years <= hi), "ign")
                    else:
                        band = "ign"
                    key = (onset.month, str(int(week_raw)), agent, band, {"M": "1", "F": "2"}.get(sex.upper(), "9"), _code(race, "1 2 3 4 5"),
                           _code(icu, "1 2"), _code(evol, "1 2 3"), _code(hosp, "1 2"), _code(flu_vac, "1 2"), _code(covid_vac, "1 2"),
                           "1" if pregnant in {"1", "2", "3", "4"} else ("0" if pregnant in {"5", "6"} else "9"),
                           "1" if risk in {"1", "S"} else ("2" if risk in {"2", "N"} else "9"), _code(vent, "1 2 3"))
                    yield res, key


SOURCES["sim"] = SimSource()
SOURCES["srag"] = SragSource()


# ---------------------------------------------------------------------------
# SIH · AIH reduzida (RD), por município de residência, um cubo por UF e competência
# ---------------------------------------------------------------------------

SIH_FORMAT = 1
SIH_FIELDS = ["MUNIC_RES", "MUNIC_MOV", "DIAG_PRINC", "PROC_REA", "SEXO", "IDADE", "COD_IDADE", "RACA_COR", "CAR_INT", "COMPLEX",
              "ESPEC", "CNES", "IDENT", "MORTE", "DIAS_PERM", "VAL_TOT", "UTI_MES_TO"]
SIH_RACE = {"01": "1", "02": "2", "03": "4", "04": "3", "05": "5"}  # SIH: 03 parda, 04 amarela -> códigos do Studio


def _sih_age(raw_age: str, unit: str) -> str:
    """IDADE + COD_IDADE do SIH (2 dias, 3 meses, 4 anos, 5 centena de anos)."""
    try:
        amount = int(raw_age)
    except ValueError:
        return "ign"
    unit = unit.strip()
    if unit in {"2", "3"} or (unit == "4" and amount == 0):
        return "lt1"
    if unit == "5":
        return "a80"
    if unit != "4":
        return "ign"
    return next((key for key, low, high in SIM_AGE_BANDS if low <= amount <= high), "ign")


def _sih_number(raw: str) -> float:
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return 0.0


class DatasusMonthlySource(SinascSource):
    """Arquivos mensais por UF da biblioteca do TabulaSUS (baixa o que faltar pelo mesmo caminho da
    tela Buscar arquivos) e um cubo por UF e competência. Cada sistema diz que campos ler e que
    chave tirar de cada registro."""

    system = ""          # "sih" ou "sia"
    kind = ""            # "RD", "PA"
    folder_name = ""
    fmt = 1
    fields: list[str] = []
    n_values = 0
    record_word = "registros"
    archive = ""         # "SIH" ou "SIA" (pacote TAB_ das definições)

    def row(self, month: int, row: dict[str, str], uf: str):  # pragma: no cover - em cada sistema
        raise NotImplementedError

    def note(self, recorte: dict[str, Any], outside: int) -> str:
        return ""

    def _folder(self, uf: str) -> Path:
        return STUDIO_CACHE / self.folder_name / uf

    def _cube_path(self, uf: str, year: int, month: int) -> Path:
        return self._folder(uf) / f"{year}{month:02d}-f{self.fmt}.json.gz"

    def dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        """Nomes guardados num JSON pequeno (30 dias). O pacote de definições TAB_ que o Studio baixar
        só para isso é apagado depois; se o usuário já o tinha (a tela Tabular dados usa), fica."""
        path = STUDIO_CACHE / "nomes" / f"{type(self).__name__}-{recorte['uf']}-v{self.fmt}.json"
        if path.is_file() and time.time() - path.stat().st_mtime < 30 * 86400:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        originals = tb.UPLOADS / "DEFINICOES" / "originais"
        had = {system: (originals / f"TAB_{system}.zip").is_file() for system in ("SIA", "SIH")}
        out = self._build_dictionaries(recorte)
        if out:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        for system, existed in had.items():
            if not existed:
                (originals / f"TAB_{system}.zip").unlink(missing_ok=True)
                shutil.rmtree(tb.UPLOADS / "DEFINICOES" / system / "referencias", ignore_errors=True)
        return out

    def _build_dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        return {}

    def _mapping(self, relation: str, desc: str | None = None) -> dict:
        option = {"relation": relation}
        if desc:
            option["descField"] = desc
        try:
            return tb.relation_mapping(self.archive, option) or {}
        except Exception:
            return {}

    def _library_file(self, uf: str, year: int, month: int) -> Path | None:
        """Arquivo que o próprio usuário já baixou pela tela Buscar arquivos (esse nunca é apagado)."""
        folder = tb.UPLOADS / self.system.upper() / str(year) / f"{month:02d}" / self.kind
        name = f"{self.kind}{uf}{year % 100:02d}{month:02d}.dbc"
        existing = next((p for p in folder.glob("*") if p.name.upper() == name.upper()), None) if folder.is_dir() else None
        return existing if existing and existing.stat().st_size > 0 else None

    def _download_temporary(self, uf: str, year: int, month: int, progress=None) -> Path | None:
        """Baixa para uma pasta temporária do Studio, fora da biblioteca; quem chama apaga depois."""
        import datasus
        name = f"{self.kind}{uf}{year % 100:02d}{month:02d}.dbc"
        available = [item for item in datasus.select_files(self.system, year, month, uf) if str(item.get("name", "")).upper() == name.upper()]
        if not available:
            return None
        item = available[0]
        folder = STUDIO_CACHE / "temporarios"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{name}.{os.getpid()}.part"
        if progress: progress(f"Baixando {name} do DATASUS (o arquivo é apagado depois de organizado)")
        try:
            try:
                datasus.portal_download_file(item["remote"], item["name"], target)
            except Exception:
                datasus._download_via_ftp(item["remote"], target, item.get("size"))
            datasus.validate_dbc_header(target)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return target

    def _remote_size(self, uf: str, year: int, month: int) -> int | None:
        """Tamanho do arquivo no FTP do DATASUS (None quando não dá para saber)."""
        import datasus
        name = f"{self.kind}{uf}{year % 100:02d}{month:02d}.dbc"
        ftp = None
        try:
            ftp = datasus.connect()
            ftp.voidcmd("TYPE I")
            return ftp.size(f"{datasus.REMOTE[self.system]}/{name}")
        except Exception:
            return None
        finally:
            try:
                if ftp: ftp.close()
            except OSError:
                pass

    def _republished(self, uf: str, year: int, month: int, cached: dict, target: Path) -> bool:
        """Competências dos últimos 18 meses são conferidas no DATASUS no máximo a cada 3 dias."""
        now = time.localtime()
        age_months = (now.tm_year - year) * 12 + now.tm_mon - month
        marker = target.with_name(target.name + ".conferido")
        last_check = max(target.stat().st_mtime, marker.stat().st_mtime if marker.is_file() else 0)
        if cached.get("origem") != "temporario" or age_months > 18 or time.time() - last_check < 3 * 86400:
            return False
        size = self._remote_size(uf, year, month)
        if size is None:
            return False
        if cached.get("tamanho") == size:
            marker.write_text(str(int(time.time())), encoding="utf-8")  # conferido agora: a próxima fica para daqui a 3 dias
            return False
        return True

    def _ensure_file(self, uf: str, year: int, month: int, progress=None) -> tuple[Path, bool] | None:
        """(arquivo, temporário?) ou None quando a competência ainda não foi publicada."""
        library = self._library_file(uf, year, month)
        if library is not None:
            return library, False
        temporary = self._download_temporary(uf, year, month, progress)
        return (temporary, True) if temporary is not None else None

    def _read_cube(self, uf: str, year: int, month: int) -> tuple[dict | None, bool]:
        """(resumo guardado, ainda vale?) — o resumo vale enquanto o arquivo de origem não mudou."""
        target = self._cube_path(uf, year, month)
        if not target.is_file():
            return None, False
        with gzip.open(target, "rt", encoding="utf-8") as stream:
            cached = json.load(stream)
        return cached, self._still_valid(uf, year, month, cached, target)

    def _still_valid(self, uf: str, year: int, month: int, cached: dict, target: Path) -> bool:
        """Só refaz se o usuário tiver um arquivo novo na biblioteca para esta competência
        ou se o DATASUS republicou um arquivo recente (os gestores mandam a produção aos poucos)."""
        library = self._library_file(uf, year, month) if hasattr(self, "_library_file") else None
        if library is None:
            return not self._republished(uf, year, month, cached, target)
        return cached.get("origem") == f"{library.stat().st_size}-{int(library.stat().st_mtime)}"

    # Cópia do resumo dividida por município: um arquivo com cada município comprimido em separado
    # e um índice com onde cada um começa. Um bloco de um município lê só a parte dele.
    def _split_paths(self, target: Path) -> tuple[Path, Path]:
        stem = target.name[:-len(".json.gz")] if target.name.endswith(".json.gz") else target.name
        return target.with_name(stem + ".mun"), target.with_name(stem + ".mun.json")

    def _write_split(self, target: Path, cube: dict) -> dict:
        data_path, index_path = self._split_paths(target)
        index: dict[str, list[int]] = {}
        part = data_path.with_name(data_path.name + f".{os.getpid()}.tmp")
        with part.open("wb") as output:
            for town, rows in cube["municipios"].items():
                blob = gzip.compress(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("ascii"), compresslevel=6, mtime=0)
                index[town] = [output.tell(), len(blob)]
                output.write(blob)
        part.replace(data_path)
        stat = target.stat()
        meta = {"cubo": f"{stat.st_size}-{stat.st_mtime_ns}", "origem": cube.get("origem"), "tamanho": cube.get("tamanho"),
                "fora_da_uf": cube.get("fora_da_uf", 0), "municipios": index}
        part = index_path.with_name(index_path.name + f".{os.getpid()}.tmp")
        part.write_text(json.dumps(meta, separators=(",", ":")), encoding="utf-8")
        part.replace(index_path)
        return meta

    def _read_split(self, target: Path) -> dict | None:
        data_path, index_path = self._split_paths(target)
        try:
            meta = json.loads(index_path.read_text(encoding="utf-8"))
            stat = target.stat()
        except (OSError, ValueError):
            return None
        if meta.get("cubo") != f"{stat.st_size}-{stat.st_mtime_ns}" or not data_path.is_file():
            return None  # resumo refeito depois da divisão: a divisão é refeita
        return meta

    def _month_towns(self, uf: str, year: int, month: int, towns: list[str], progress=None) -> tuple[dict[str, list] | None, int]:
        """Linhas de cada município pedido numa competência (None quando não foi publicada)."""
        target = self._cube_path(uf, year, month)
        meta = self._read_split(target) if target.is_file() else None
        if meta is not None and self._still_valid(uf, year, month, meta, target):
            data_path, _index = self._split_paths(target)
            out: dict[str, list] = {}
            try:
                with data_path.open("rb") as stream:
                    for town in towns:
                        entry = meta["municipios"].get(town)
                        if not entry:
                            out[town] = []
                            continue
                        stream.seek(entry[0])
                        out[town] = json.loads(gzip.decompress(stream.read(entry[1])))
                return out, int(meta.get("fora_da_uf") or 0)
            except (OSError, ValueError, EOFError):
                pass  # divisão estragada: lê o resumo inteiro e refaz a divisão
        cube = self._build_month(uf, year, month, progress)
        if cube is None:
            return None, 0
        try:
            self._write_split(target, cube)
        except OSError:
            pass
        return {town: cube["municipios"].get(town, []) for town in towns}, int(cube.get("fora_da_uf") or 0)

    def row_reader(self, month: int, uf: str):
        """Leitor rápido opcional: recebe a tupla de campos e devolve o mesmo que row()."""
        return None

    def _build_month(self, uf: str, year: int, month: int, progress=None) -> dict | None:
        target = self._cube_path(uf, year, month)
        cached, fresh = self._read_cube(uf, year, month)
        if fresh:
            return cached
        self._folder(uf).mkdir(parents=True, exist_ok=True)
        # A trava vem antes do download: blocos calculados ao mesmo tempo esperam um único download
        # e um único resumo da competência, em vez de cada um baixar o mesmo arquivo.
        with tb.interprocess_lock(self._folder(uf) / f"{self.kind}-{year}{month:02d}.lock"):
            if target.is_file():
                again, fresh = self._read_cube(uf, year, month)
                if fresh:
                    return again
                cached = again
            found = self._ensure_file(uf, year, month, progress)
            if found is None:
                return cached
            source, is_temporary = found
            try:
                stamp = "temporario" if is_temporary else f"{source.stat().st_size}-{int(source.stat().st_mtime)}"
                remote_size = source.stat().st_size
                dbf = Path(tb.decompress(source))
                try:
                    _c, _h, _r, layout = tb.dbf_layout(dbf)
                    missing = [f for f in self.fields if f not in layout]
                    if missing:
                        raise ValueError(f"O arquivo {self.kind}{uf}{year % 100:02d}{month:02d} não tem os campos " + ", ".join(missing) + ".")
                    towns: dict[str, dict[tuple, list]] = {}
                    outside = 0
                    label = f"{self.kind}{uf}{year % 100:02d}{month:02d}"
                    width = self.n_values + 1

                    def scan(done, total):
                        if progress: progress(f"Organizando {label} por município · {done:,} de {total:,} {self.record_word} (só na primeira vez)".replace(",", "."))

                    reader = self.row_reader(month, uf)
                    fields = self.fields
                    for raw in tb.iter_dbf_fields(dbf, fields, scan_callback=scan, processed_counter=[0], as_bytes=bool(getattr(reader, "as_bytes", False))):
                        item = reader(raw) if reader else self.row(month, dict(zip(fields, raw)), uf)
                        if item is None:
                            outside += 1
                            continue
                        town, key, numbers = item
                        bucket = towns.get(town)
                        if bucket is None:
                            bucket = towns[town] = {}
                        current = bucket.get(key)
                        if current is None:
                            current = bucket[key] = [0] * width
                        for i, n in enumerate(numbers):
                            current[i] += n
                        current[-1] += 1
                finally:
                    dbf.unlink(missing_ok=True)
                payload = {"formato": self.fmt, "origem": stamp, "tamanho": remote_size, "arquivo": f"{self.kind}{uf}{year % 100:02d}{month:02d}.dbc", "fora_da_uf": outside,
                           "municipios": {t: [[*k, *(round(x, 2) if isinstance(x, float) else x for x in v)] for k, v in rows.items()] for t, rows in towns.items()}}
                temporary = target.with_suffix(".tmp")
                with gzip.open(temporary, "wt", encoding="utf-8") as output:
                    output.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))  # dumps usa o codificador em C
                temporary.replace(target)
                return payload
            finally:
                if is_temporary:
                    source.unlink(missing_ok=True)

    def published_months(self, recorte: dict[str, Any]) -> list[int]:
        # Oferece o ano todo (até o mês corrente): o que o DATASUS ainda não publicou vira nota no cálculo.
        ready = [m for m in range(1, 13) if self._cube_path(recorte["uf"], recorte["ano"], m).is_file()]
        if not ready:
            raise FileNotFoundError(f"competências do {self.system.upper() or self.kind} ainda não organizadas")
        now = time.localtime()
        last = 12 if recorte["ano"] < now.tm_year else max(max(ready), now.tm_mon - 1)
        return list(range(1, last + 1))

    def all_municipalities(self, recorte: dict[str, Any], progress=None) -> list[str]:
        towns = set()
        for month in recorte["meses"]:
            cube = self._build_month(recorte["uf"], recorte["ano"], month, progress)
            if cube:
                towns.update(cube["municipios"])
        return sorted(towns)

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        municipalities = municipalities or [recorte["municipio"]]
        facts, present, missing, outside = [], [], [], 0
        n_dims = len(base.fields) - 1
        for month in recorte["meses"]:
            if progress: progress(f"Lendo {self.kind}{recorte['uf']} de {MONTHS_PT[month - 1]}/{recorte['ano']}")
            by_town, out_of_uf = self._month_towns(recorte["uf"], recorte["ano"], month, municipalities, progress)
            if by_town is None:
                missing.append(month)
                continue
            present.append(month)
            outside += out_of_uf
            for town in municipalities:
                for row in by_town.get(town, []):
                    dims = [str(v) for v in row[1:1 + n_dims]]
                    values = row[1 + n_dims:-1]
                    facts.append(tuple([int(row[0]), *dims, town, *values, int(row[-1])]))
        if not present:
            raise ValueError("O DATASUS ainda não publicou os arquivos deste período. Isso não significa produção zero.")
        if missing:
            notes.insert(0, "Competências ainda não publicadas pelo DATASUS (não representam zero): " + month_list(missing) + ".")
        extra = self.note(recorte, outside)
        if extra:
            notes.append(extra)
        return {"facts": facts, "dictionaries": self.dictionaries(recorte), "published": present, "missing": missing, "incomplete": set()}


class SihSource(DatasusMonthlySource):
    """SIH · AIH reduzida (RD): soma por município de residência, só moradores da própria UF."""

    system, kind, folder_name, fmt, archive = "sih", "RD", "sih", SIH_FORMAT, "SIH"
    fields = SIH_FIELDS
    n_values = 4
    record_word = "AIHs"

    def _build_dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {"cid": {code: f"{code} · {name}" for code, name in tb._sim_cid_names().items()}}
        out["cid"]["NI"] = "Diagnóstico não informado"
        try:
            tb.ensure_archive("SIH")
        except Exception:
            return out
        out["procedimento"] = {code.strip(): f"{code.strip()} · {name.strip().capitalize()}" for code, name in self._mapping("DBF/TB_SIGTAW.DBF").items() if code.strip()}
        out["subgrupo"] = {code.strip()[-4:]: name.strip().capitalize() for code, name in self._mapping("DBF/TB_SUBGR.DBF").items() if code.strip()}
        out["cnes"] = {code.strip().zfill(7): (name.strip().title() or f"CNES {code}") for code, name in self._mapping(f"DBF/TCNES{recorte['uf']}.DBF", "NOMEFANT").items() if code.strip()}
        beds = self._mapping("CNV/LEITOS.CNV")
        if beds:
            out["leito"] = {f"{n:02d}": re.sub(r"^\d+-", "", tb.cnv_label(beds, f"{n:02d}")) for n in range(1, 100) if tb.cnv_label(beds, f"{n:02d}") != f"{n:02d}"}
        return out

    def row(self, month, row, uf):
        town = re.sub(r"\D", "", row["MUNIC_RES"])[:6]
        if len(town) != 6 or UF_BY_CODE.get(town[:2]) != uf:
            return None
        diag = re.sub(r"[^A-Z0-9]", "", row["DIAG_PRINC"].upper())[:3] or "NI"
        proc = re.sub(r"\D", "", row["PROC_REA"])[:10]
        sex = {"1": "1", "2": "2", "3": "2"}.get(row["SEXO"].strip(), "9")
        days_icu = int(_sih_number(row["UTI_MES_TO"]))
        key = (month, _cid_chapter(diag) if diag != "NI" else "ni", diag, proc[:2] or "00", proc[:4] or "0000", proc or "0",
               row["CAR_INT"].strip().zfill(2) if row["CAR_INT"].strip() else "99", _code(row["COMPLEX"].strip().lstrip("0"), "1 2 3"),
               row["ESPEC"].strip().zfill(2) if row["ESPEC"].strip() else "99", re.sub(r"\D", "", row["CNES"]).zfill(7),
               _sih_age(row["IDADE"], row["COD_IDADE"]), sex, SIH_RACE.get(row["RACA_COR"].strip().zfill(2), "9"),
               "0" if re.sub(r"\D", "", row["MUNIC_MOV"])[:6] == town else "1", _code(row["IDENT"], "1 5"), "1" if days_icu > 0 else "2")
        return town, key, [_sih_number(row["VAL_TOT"]), int(_sih_number(row["DIAS_PERM"])), 1 if row["MORTE"].strip() == "1" else 0, days_icu]

    def note(self, recorte, outside):
        return (f"Arquivos RD{recorte['uf']} da biblioteca do TabulaSUS (competência = mês de processamento da AIH). "
                f"{outside:,} AIHs de moradores de outras UFs internados aqui ficaram fora da contagem por residência.".replace(",", "."))


SIA_FIELDS = ["PA_UFMUN", "PA_PROC_ID", "PA_DOCORIG", "PA_NIVCPL", "PA_TPFIN", "PA_CODUNI", "PA_CBOCOD", "PA_SEXO", "PA_IDADE",
              "PA_CATEND", "PA_MUNPCN", "PA_GESTAO", "PA_QTDAPR", "PA_VALAPR", "PA_QTDPRO", "PA_VALPRO"]


class SiaSource(DatasusMonthlySource):
    """SIA · produção ambulatorial (PA): soma pelo município do estabelecimento que atendeu."""

    system, kind, folder_name, fmt, archive = "sia", "PA", "sia", 2, "SIA"
    fields = SIA_FIELDS
    n_values = 4
    record_word = "registros"

    def _build_dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        try:
            tb.ensure_archive("SIA")
        except Exception:
            return out
        out["procedimento"] = {code.strip(): f"{code.strip()} · {name.strip().capitalize()}" for code, name in self._mapping("DBF/TB_SIGTAW.DBF").items() if code.strip()}
        out["subgrupo"] = {code.strip()[-4:]: name.strip().capitalize() for code, name in self._mapping("DBF/TB_SUBGR.DBF").items() if code.strip()}
        out["forma"] = {code.strip()[-6:]: name.strip().capitalize() for code, name in self._mapping("DBF/TB_FORMA.DBF").items() if code.strip()}
        out["cnes"] = {code.strip().zfill(7): (name.strip().title() or f"CNES {code}") for code, name in self._mapping(f"DBF/CADGER{recorte['uf']}.dbf", "FANTASIA").items() if code.strip()}
        out["cbo"] = {code.strip(): f"{code.strip()} · {name.strip()}" for code, name in self._mapping("DBF/CBO.dbf").items() if code.strip()}
        managers = self._mapping("CNV/br_municgestor.cnv")
        prefix = tb.PREDEFINED_UF_CODES.get(recorte["uf"], "")
        if managers and prefix:
            out["gestor"] = {code: re.sub(r"^\d{6}\s*", "", label) + " · gestão municipal" for code, label in managers.items()
                             if code != "\x00ranges" and len(code) == 6 and code.startswith(prefix)}
            out["gestor"][f"{prefix}0000"] = f"Gestão estadual · {recorte['uf']}"
        return out

    def row(self, month, row, uf):
        town = re.sub(r"\D", "", row["PA_UFMUN"])[:6]
        if len(town) != 6:
            return None
        proc = re.sub(r"\D", "", row["PA_PROC_ID"])[:10] or "0"
        age = row["PA_IDADE"].strip()
        band = next((key for key, low, high in SIM_AGE_BANDS if age.isdigit() and int(age) < 130 and low <= int(age) <= high), "ign")
        patient = re.sub(r"\D", "", row["PA_MUNPCN"])[:6]
        resident = "9" if len(patient) != 6 or patient in {"000000", "999999"} else ("0" if patient == town else "1")
        key = (month, proc, row["PA_DOCORIG"].strip() or "?", _code(row["PA_NIVCPL"].strip() or "9", "0 1 2 3"),
               row["PA_TPFIN"].strip().zfill(2) or "99", re.sub(r"\D", "", row["PA_CODUNI"]).zfill(7), row["PA_CBOCOD"].strip() or "0",
               {"M": "1", "F": "2"}.get(row["PA_SEXO"].strip().upper(), "9"), band,
               row["PA_CATEND"].strip().zfill(2) if row["PA_CATEND"].strip() else "99", resident, *self._manager(row["PA_GESTAO"]))
        return town, key, [int(_sih_number(row["PA_QTDAPR"])), _sih_number(row["PA_VALAPR"]), int(_sih_number(row["PA_QTDPRO"])), _sih_number(row["PA_VALPRO"])]

    def row_reader(self, month: int, uf: str):
        """Mesmo resultado de row(), mas cada valor distinto de um campo é convertido uma vez só
        (municípios, procedimentos, CNES e CBO se repetem milhares de vezes num mês)."""
        def memo(fn):
            # A chave são os bytes crus do campo; a conversão usa o mesmo texto que o leitor comum
            # entregaria (latin1 e sem espaços nas pontas), então o resultado é idêntico ao de row().
            cache: dict[bytes, Any] = {}

            def get(value):
                try:
                    return cache[value]
                except KeyError:
                    result = cache[value] = fn(value.decode("latin1").strip())
                    return result
            return get

        def band(age: str) -> str:
            age = age.strip()
            return next((key for key, low, high in SIM_AGE_BANDS if age.isdigit() and int(age) < 130 and low <= int(age) <= high), "ign")

        town_of = memo(lambda v: re.sub(r"\D", "", v)[:6])
        proc_of = memo(lambda v: re.sub(r"\D", "", v)[:10] or "0")
        band_of = memo(band)
        doc_of = memo(lambda v: v.strip() or "?")
        level_of = memo(lambda v: _code(v.strip() or "9", "0 1 2 3"))
        fin_of = memo(lambda v: v.strip().zfill(2) or "99")
        cnes_of = memo(lambda v: re.sub(r"\D", "", v).zfill(7))
        cbo_of = memo(lambda v: v.strip() or "0")
        sex_of = memo(lambda v: {"M": "1", "F": "2"}.get(v.strip().upper(), "9"))
        care_of = memo(lambda v: v.strip().zfill(2) if v.strip() else "99")
        manager_of = memo(self._manager)
        number = memo(_sih_number)
        i = {name: n for n, name in enumerate(self.fields)}
        (i_town, i_proc, i_doc, i_level, i_fin, i_cnes, i_cbo, i_sex, i_age, i_care, i_patient, i_manager,
         i_qa, i_va, i_qp, i_vp) = (i[f] for f in ("PA_UFMUN", "PA_PROC_ID", "PA_DOCORIG", "PA_NIVCPL", "PA_TPFIN", "PA_CODUNI", "PA_CBOCOD",
                                                    "PA_SEXO", "PA_IDADE", "PA_CATEND", "PA_MUNPCN", "PA_GESTAO", "PA_QTDAPR", "PA_VALAPR", "PA_QTDPRO", "PA_VALPRO"))
        unknown = {"000000", "999999"}

        def read(raw):
            town = town_of(raw[i_town])
            if len(town) != 6:
                return None
            patient = town_of(raw[i_patient])
            resident = "9" if len(patient) != 6 or patient in unknown else ("0" if patient == town else "1")
            key = (month, proc_of(raw[i_proc]), doc_of(raw[i_doc]), level_of(raw[i_level]), fin_of(raw[i_fin]), cnes_of(raw[i_cnes]),
                   cbo_of(raw[i_cbo]), sex_of(raw[i_sex]), band_of(raw[i_age]), care_of(raw[i_care]), resident, *manager_of(raw[i_manager]))
            return town, key, [int(number(raw[i_qa])), number(raw[i_va]), int(number(raw[i_qp])), number(raw[i_vp])]
        read.as_bytes = True
        return read

    gap_label = "gestor ainda sem produção no DATASUS"

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        out = super().load(recorte, spec, base, notes, progress, municipalities)
        if "gestor" not in base.index:
            return out
        position = base.index["gestor"]
        by_month: dict[int, set[str]] = {m: set() for m in out["published"]}
        for fact in out["facts"]:
            by_month.setdefault(fact[0], set()).add(fact[position])
        seen: dict[str, int] = {}
        for managers in by_month.values():
            for code in managers:
                seen[code] = seen.get(code, 0) + 1
        regular = {code for code, n in seen.items() if n >= 2 and code != "000000"}
        lacking = {m: regular - managers for m, managers in by_month.items() if regular - managers}
        if lacking:
            names = out["dictionaries"].get("gestor", {})
            out["incomplete"] = set(lacking)
            groups: dict[tuple[str, ...], list[int]] = {}
            for month, codes in sorted(lacking.items()):
                groups.setdefault(tuple(sorted(names.get(c, c) for c in codes)), []).append(month)
            parts = [f"{month_list(months)}: falta {', '.join(who)}" for who, months in groups.items()]
            notes.insert(0, "Arquivo do DATASUS ainda incompleto (não é queda de produção) · " + "; ".join(parts)
                         + ". O gestor ainda não enviou ou o DATASUS ainda não processou essa produção; o Studio confere o arquivo de novo a cada 3 dias.")
        return out

    def gap_months(self, calc) -> list[int]:
        return sorted(m for m in calc.ctx.get("incomplete", set()) if m in calc.months_in_scope)

    @staticmethod
    def _manager(raw: str) -> tuple[str, str]:
        """Gestor da produção (PA_GESTAO): código UF+0000 é a secretaria estadual; os demais, a municipal."""
        code = re.sub(r"\D", "", raw)[:6]
        if len(code) != 6:
            return "000000", "ni"
        return code, "estadual" if code.endswith("0000") else "municipal"

    def note(self, recorte, outside):
        return f"Arquivos PA{recorte['uf']} da biblioteca do TabulaSUS (competência = mês de processamento), pelo município do estabelecimento que atendeu."


MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
SOURCES["sih"] = SihSource()
SOURCES["sia"] = SiaSource()


# ---------------------------------------------------------------------------
# CNES · cadastro mensal (ST estabelecimentos, LT leitos, PF profissionais)
# ---------------------------------------------------------------------------
# O CNES é uma fotografia do mês, não um fluxo: somar meses não faz sentido. Sem agrupar por mês,
# o bloco usa só a competência mais recente do período; agrupado por mês, mostra a evolução.
# Do arquivo de profissionais só ficam contagens e horas por CBO e estabelecimento: nomes, CPF e
# CNS nunca são lidos.

CNES_DIRECTORY = "/dissemin/publicos/CNES/200508_/Dados"


class CnesSource(DatasusMonthlySource):
    folder_name = "cnes"
    archive = "SIA"

    def _library_file(self, uf: str, year: int, month: int) -> Path | None:
        return None  # o CNES não fica na biblioteca: sempre baixa, organiza e apaga

    def _remote_size(self, uf: str, year: int, month: int) -> int | None:
        import datasus
        ftp = None
        try:
            ftp = datasus.connect()
            ftp.voidcmd("TYPE I")
            return ftp.size(f"{CNES_DIRECTORY}/{self.kind}/{self.kind}{uf}{year % 100:02d}{month:02d}.dbc")
        except Exception:
            return None
        finally:
            try:
                if ftp: ftp.close()
            except OSError:
                pass

    def _ensure_file(self, uf: str, year: int, month: int, progress=None) -> tuple[Path, bool] | None:
        from ftplib import FTP, error_perm
        folder = STUDIO_CACHE / "temporarios"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{self.kind}{uf}{year % 100:02d}{month:02d}.dbc"
        absent = STUDIO_CACHE / "cnes" / f"{name}.ausente"
        if absent.is_file() and time.time() - absent.stat().st_mtime < 12 * 3600:
            return None
        target = folder / f"{name}.{os.getpid()}.part"
        remote = f"{CNES_DIRECTORY}/{self.kind}/{name}"
        ftp = FTP("ftp.datasus.gov.br", timeout=60)
        try:
            ftp.login(); ftp.set_pasv(True)
            try:
                size = ftp.size(remote)
            except error_perm as exc:
                if "550" in str(exc):
                    absent.parent.mkdir(parents=True, exist_ok=True)
                    absent.write_text(str(time.time()), encoding="utf-8")
                    return None
                raise
            if progress: progress(f"Baixando {name} do CNES/DATASUS (o arquivo é apagado depois de organizado)")
            with target.open("wb") as stream:
                ftp.retrbinary("RETR " + remote, stream.write, blocksize=1024 * 1024)
            if size and target.stat().st_size != size:
                target.unlink(missing_ok=True)
                raise ValueError(f"O arquivo {name} chegou incompleto do DATASUS.")
            absent.unlink(missing_ok=True)
            return target, True
        except Exception:
            target.unlink(missing_ok=True)
            raise
        finally:
            try: ftp.close()
            except OSError: pass

    def _cube_path(self, uf: str, year: int, month: int) -> Path:
        return self._folder(uf) / f"{self.kind}-{year}{month:02d}-f{self.fmt}.json.gz"

    def _build_dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        try:
            tb.ensure_archive("SIA")
        except Exception:
            return out
        out["cnes"] = {code.strip().zfill(7): (name.strip().title() or f"CNES {code}") for code, name in self._mapping(f"DBF/CADGER{recorte['uf']}.dbf", "FANTASIA").items() if code.strip()}
        units = self._mapping("CNV/TP_ESTAB.CNV")
        if units:
            out["tipo_unidade"] = {f"{n:02d}": re.sub(r"^\d+\s*[-–]?\s*", "", tb.cnv_label(units, f"{n:02d}")).strip().capitalize() for n in range(1, 100) if tb.cnv_label(units, f"{n:02d}") != f"{n:02d}"}
        natures = self._mapping("CNV/NATJUR.CNV")
        if natures:
            out["natureza"] = {code: re.sub(r"^\d+\s+", "", re.sub(r"^\d+\s*[-–]?\s*", "", label)).strip() for code, label in natures.items() if code != "\x00ranges" and len(code) == 4}
        out["cbo"] = {code.strip(): f"{code.strip()} · {name.strip()}" for code, name in self._mapping("DBF/CBO.dbf").items() if code.strip()}
        return out

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None, municipalities: list[str] | None = None) -> dict[str, Any]:
        uses_month = "mes" in (spec.get("linhas") or []) + (spec.get("colunas") or [])
        if not uses_month:
            # Fotografia: a competência mais recente do período que já foi publicada.
            chosen = None
            for month in sorted(recorte["meses"], reverse=True):
                if self._build_month(recorte["uf"], recorte["ano"], month, progress) is not None:
                    chosen = month
                    break
            if chosen is None:
                raise ValueError("O DATASUS ainda não publicou o CNES deste período.")
            recorte = {**recorte, "meses": [chosen]}
            notes.insert(0, f"Cadastro do CNES na competência {chosen:02d}/{recorte['ano']} (fotografia do mês; para ver a evolução, agrupe por mês).")
        else:
            notes.insert(0, "Cada mês é a fotografia do cadastro naquela competência; o total do período não soma meses.")
        ctx = super().load(recorte, spec, base, notes, progress, municipalities)
        return ctx

    def note(self, recorte, outside):
        return f"Arquivos {self.kind}{recorte['uf']} do CNES/DATASUS, pelo município do estabelecimento."


class CnesStSource(CnesSource):
    kind, fmt, n_values, record_word = "ST", 1, 0, "estabelecimentos"
    fields = ["CNES", "CODUFMUN", "TP_UNID", "TPGESTAO", "VINC_SUS", "NAT_JUR", "PF_PJ", "TURNO_AT"]

    def row(self, month, row, uf):
        town = re.sub(r"\D", "", row["CODUFMUN"])[:6]
        if len(town) != 6:
            return None
        key = (month, row["TP_UNID"].strip().zfill(2) or "99", _code(row["TPGESTAO"].strip().upper(), "M E D"), _code(row["VINC_SUS"], "0 1"),
               (row["NAT_JUR"].strip() or "0000").zfill(4), _code(row["PF_PJ"], "1 3"), row["TURNO_AT"].strip().zfill(2) if row["TURNO_AT"].strip() else "99",
               re.sub(r"\D", "", row["CNES"]).zfill(7))
        return town, key, []


class CnesLtSource(CnesSource):
    kind, fmt, n_values, record_word = "LT", 1, 3, "registros de leitos"
    fields = ["CNES", "CODUFMUN", "TP_LEITO", "CODLEITO", "TP_UNID", "TPGESTAO", "NAT_JUR", "QT_EXIST", "QT_SUS", "QT_NSUS"]

    def _build_dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        out = super()._build_dictionaries(recorte)
        try:
            tb.ensure_archive("SIH")
            beds = tb.relation_mapping("SIH", {"relation": "CNV/LEITOS.CNV"}) or {}
        except Exception:
            beds = {}
        if beds:
            out["leito"] = {f"{n:02d}": re.sub(r"^\d+-", "", tb.cnv_label(beds, f"{n:02d}")) for n in range(1, 100) if tb.cnv_label(beds, f"{n:02d}") != f"{n:02d}"}
        return out

    def row(self, month, row, uf):
        town = re.sub(r"\D", "", row["CODUFMUN"])[:6]
        if len(town) != 6:
            return None
        key = (month, _code(row["TP_LEITO"], "1 2 3 4 5 6 7"), row["CODLEITO"].strip().zfill(2) or "99", row["TP_UNID"].strip().zfill(2) or "99",
               _code(row["TPGESTAO"].strip().upper(), "M E D"), (row["NAT_JUR"].strip() or "0000").zfill(4), re.sub(r"\D", "", row["CNES"]).zfill(7))
        return town, key, [int(_sih_number(row["QT_EXIST"])), int(_sih_number(row["QT_SUS"])), int(_sih_number(row["QT_NSUS"]))]


class CnesPfSource(CnesSource):
    kind, fmt, n_values, record_word = "PF", 1, 4, "vínculos"
    fields = ["CNES", "CODUFMUN", "CBO", "TP_UNID", "TPGESTAO", "PROF_SUS", "NAT_JUR", "HORA_AMB", "HORAHOSP", "HORAOUTR"]

    def row(self, month, row, uf):
        town = re.sub(r"\D", "", row["CODUFMUN"])[:6]
        if len(town) != 6:
            return None
        amb, hosp, other = (int(_sih_number(row[f])) for f in ("HORA_AMB", "HORAHOSP", "HORAOUTR"))
        key = (month, row["CBO"].strip() or "0", row["TP_UNID"].strip().zfill(2) or "99", _code(row["TPGESTAO"].strip().upper(), "M E D"),
               _code(row["PROF_SUS"], "0 1"), (row["NAT_JUR"].strip() or "0000").zfill(4), re.sub(r"\D", "", row["CNES"]).zfill(7))
        return town, key, [amb, hosp, other, amb + hosp + other]


SOURCES["cnes_st"] = CnesStSource()
SOURCES["cnes_lt"] = CnesLtSource()
SOURCES["cnes_pf"] = CnesPfSource()


# ---------------------------------------------------------------------------
# SISAGUA · vigilância da qualidade da água (parâmetros básicos)
# ---------------------------------------------------------------------------
# Padrões da Portaria GM/MS 888/2021 (Anexo XX) usados para "fora do padrão". MENOR_LQ (abaixo do
# limite de quantificação) conta como dentro do padrão, exceto no cloro residual, onde fica abaixo
# do mínimo de 0,2 mg/L.
SISAGUA_PARAMETERS = {"turbidez": "turbidez", "cloro residual livre": "cloro_livre", "cloro residual combinado": "cloro_combinado",
                      "dioxido de cloro": "dioxido", "ph": "ph", "cor aparente": "cor", "fluoreto": "fluoreto"}
SISAGUA_LIMITS = {"turbidez": (None, 5.0), "cloro_livre": (0.2, 5.0), "cloro_combinado": (2.0, None), "dioxido": (0.2, None), "ph": (6.0, 9.0), "cor": (None, 15.0), "fluoreto": (None, 1.5)}


def _sisagua_conformity(parameter: str, raw: str) -> str:
    raw = raw.strip().upper()
    low, high = SISAGUA_LIMITS[parameter]
    if not raw:
        return "sem_resultado"
    if raw.startswith("MENOR"):
        return "fora" if low is not None else "dentro"
    if raw.startswith("MAIOR"):
        return "fora" if high is not None else "dentro"
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return "sem_resultado"
    if (low is not None and value < low) or (high is not None and value > high):
        return "fora"
    return "dentro"


class SisaguaSource(AnnualCubeSource):
    """Análises de vigilância (parâmetros básicos) do SISAGUA, pelo município da coleta."""

    folder = "sisagua"
    fmt = 1
    label = "SISAGUA (vigilância · parâmetros básicos)"

    def _lifetime(self, year: int) -> float:
        # O ano anterior ainda recebe digitações: o arquivo é republicado com frequência.
        return 24 * 3600 if year >= time.localtime().tm_year - 1 else 30 * 86400

    def dictionaries(self, recorte: dict[str, Any]) -> dict[str, Any]:
        folder = self._ready_folder(recorte["ano"])
        if folder is None:
            return {}
        with gzip.open(folder / f"{recorte['uf']}.json.gz", "rt", encoding="utf-8") as stream:
            return {"solucao": json.load(stream).get("nomes") or {}}

    def rows(self, year: int, progress=None):
        archive, updated_at = tb._sisagua_archive_download(year, (lambda _p, stage: progress(stage)) if progress else None)
        self.updated_at = updated_at
        cache: dict[str, str | None] = {}
        try:
            with zipfile.ZipFile(archive) as bundle:
                member = next(item for item in bundle.infolist() if not item.is_dir() and item.filename.lower().endswith(".csv"))
                with bundle.open(member) as raw:
                    reader = csv.reader(io.TextIOWrapper(raw, encoding="latin-1", errors="replace", newline=""), delimiter=";")
                    fields = {name.strip().strip('"').upper(): i for i, name in enumerate(next(reader, []))}
                    need = ["SG_UF", "CO_MUNICIPIO_IBGE", "NU_MES", "TP_MOTIVO_COLETA", "TP_ABASTECIMENTO", "NU_SOLUCAO_ABASTECIMENTO", "NO_SOLUCAO_ABASTECIMENTO",
                            "TP_PROCEDENCIA_COLETA", "TP_ZONA", "PARAMETRO", "RESULTADO"]
                    missing = [n for n in need if n not in fields]
                    if missing:
                        raise ValueError("O arquivo do SISAGUA não tem as colunas " + ", ".join(missing) + ".")
                    idx = [fields[n] for n in need]
                    width = max(idx)
                    for number, row in enumerate(reader, 1):
                        if progress and number % 200000 == 0:
                            progress(f"Organizando o SISAGUA {year} por município · {number:,} análises lidas (só na primeira vez do dia)".replace(",", "."))
                        if len(row) <= width:
                            continue
                        (uf, town, month, motive, supply, solution, solution_name, origin, zone, parameter, result) = (row[i] for i in idx)
                        if parameter not in cache:
                            cache[parameter] = SISAGUA_PARAMETERS.get(tb._sisagua_fold(parameter).split(" (")[0])
                        param = cache[parameter]
                        town = re.sub(r"\D", "", town)[:6]
                        if not param or len(town) != 6 or not month.strip().isdigit() or not 1 <= int(month) <= 12:
                            continue
                        motive_key = {"rotina": "rotina", "surto": "surto", "desastre": "desastre", "denuncia": "denuncia"}.get(tb._sisagua_fold(motive), "outro")
                        supply = supply.strip().upper() or "NI"
                        solution = solution.strip()[:20] or "NI"
                        uf = uf.strip().upper()
                        names = self.names_by_uf.setdefault(uf, {})
                        if solution not in names:
                            names[solution] = (solution_name.strip().title() or solution)[:120]
                        origin_key = {"sistema de distribuicao": "distribuicao", "intra-domiciliar / intra-predial": "intradomiciliar", "solucao alternativa": "alternativa",
                                      "estacao de tratamento de agua": "eta"}.get(tb._sisagua_fold(origin), "outra")
                        key = (int(month), param, supply, motive_key, origin_key, {"urbana": "urbana", "rural": "rural"}.get(tb._sisagua_fold(zone), "ni"),
                               _sisagua_conformity(param, result), solution)
                        yield town, key
        finally:
            archive.unlink(missing_ok=True)


SOURCES["sisagua"] = SisaguaSource()
