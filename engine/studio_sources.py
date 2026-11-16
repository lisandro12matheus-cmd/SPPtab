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


def population(recorte: dict[str, Any], notes: list[str]) -> int | None:
    """População residente (IBGE) do município, na estimativa mais recente até o ano do recorte."""
    try:
        series = tb._sisagua_population(recorte["uf"], recorte["ano"])
        value, year, label = tb._sisagua_population_for(series, recorte["municipio"], recorte["ano"])
    except Exception as exc:  # noqa: BLE001 - vira nota no bloco
        notes.append(f"Não foi possível consultar a população do IBGE ({exc}); as taxas por habitantes ficam sem cálculo.")
        return None
    if value:
        notes.append(f"População residente: {value:,} habitantes (IBGE, {label}).".replace(",", "."))
    return value


def sinasc_births(year: int, municipality: str, notes: list[str], progress=None) -> tuple[dict[int, int], set[int], str]:
    """Nascidos vivos por mês (mães residentes) e meses ainda incompletos no SINASC preliminar."""
    try:
        if progress: progress(f"Somando os nascidos vivos do SINASC {year} (a primeira vez baixa o arquivo anual)")
        sinasc = tb._sinasc_resident_births(year, (lambda _p, stage: progress(stage)) if progress else None)
    except Exception as exc:  # noqa: BLE001 - o motivo vai para a nota do bloco
        notes.append(f"Os nascidos vivos do SINASC de {year} não puderam ser lidos ({exc}).")
        return {}, set(range(1, 13)), ""
    incomplete_from = tb._pni_sinasc_incomplete_from(sinasc["groups"])
    births = {m: 0 for m in range(1, 13)}
    for item in sinasc["groups"]:
        if item["municipalityCode"] == municipality:
            births[int(item["month"])] += int(item["births"])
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

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None) -> dict[str, Any]:
        year, uf, municipality = recorte["ano"], recorte["uf"], recorte["municipio"]
        manifest, stale = tb._pni_manifest(year)
        if stale:
            notes.append("Não foi possível consultar a release de dados agora; usei a última lista de meses salva neste computador.")
        available, missing = [], []
        for month in recorte["meses"]:
            info = (manifest.get("meses") or {}).get(str(month))
            (available if info else missing).append((month, info) if info else month)
        done: list[int] = []

        def fetch(item):
            month, info = item
            result = tb._pni_month_data(year, month, uf, municipality, str(info.get("processado_em") or ""))
            done.append(month)
            if progress: progress(f"Lendo as doses do PNI · {len(done)} de {len(available)} meses prontos")
            return result

        if progress and available: progress(f"Lendo as doses do PNI · 0 de {len(available)} meses prontos")
        with ThreadPoolExecutor(max_workers=4) as pool:
            loaded = list(pool.map(fetch, available))
        facts: list[tuple] = []
        dictionaries: dict[str, Any] = {}
        published, empty = [], []
        for (month, _info), (data, month_dicts) in zip(available, loaded):
            for key, value in (month_dicts or {}).items():
                if isinstance(value, dict):
                    dictionaries.setdefault(key, {}).update(value)
            published.append(month)
            rows = (data or {}).get("cobertura") or []
            if not rows:
                empty.append(month)
            for vaccine, dose, age, sex, condition, outside, count in rows:
                facts.append((month, str(vaccine), str(dose), str(age), str(sex), str(condition or ""), "1" if outside else "0", int(count)))
        if missing:
            notes.insert(0, "Ainda não publicados pelo Ministério (não representam zero): " + month_list(missing) + ".")
        if empty:
            notes.append("Sem doses registradas para moradores em: " + month_list(empty) + ".")
        ctx = {"facts": facts, "dictionaries": dictionaries, "published": published, "missing": missing}
        if any(base.measures[m].get("calculo") in {"pni_cobertura", "pni_nascidos"} for m in spec["medidas"]):
            births, incomplete, updated = sinasc_births(year, municipality, notes, progress)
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
            if not used <= {"mes", "vacina_indicador"}:
                raise ValueError("A cobertura só pode ser agrupada por mês e por vacina do indicador 4, porque o denominador (nascidos vivos) não tem vacina, dose, idade ou sexo.")
            chosen = next((f["valores"] for f in filters if f["campo"] == "vacina_indicador"), [])
            if "vacina_indicador" not in used and len(chosen) != 1:
                raise ValueError("Para a cobertura, agrupe por vacina do indicador 4 ou escolha uma única vacina do indicador.")
            blocked = [f["campo"] for f in filters if f["campo"] not in {"vacina_indicador", "mes"}]
            if blocked:
                raise ValueError("A cobertura do indicador 4 tem vacina, dose e idade fixas e não aceita outros filtros ("
                                 + ", ".join(base.dims[b]["rotulo"].lower() for b in blocked) + "): o denominador, nascidos vivos, não tem essas informações. "
                                 "Para ver esse recorte, peça as doses aplicadas.")
        if "pni_nascidos" in kinds:
            if not used <= {"mes"}:
                raise ValueError("Nascidos vivos só podem ser agrupados por mês.")
            if any(f["campo"] != "mes" for f in filters):
                notes.append("Nascidos vivos não têm vacina, dose, idade ou sexo: os filtros não se aplicam a eles.")

    # ---- medidas especiais -------------------------------------------------
    def _births_for(self, calc, row_code: str, col_code: str) -> int | None:
        births, incomplete = calc.ctx.get("births", {}), calc.ctx.get("incomplete", set())
        if calc.rows_dim == "mes" or calc.cols_dim == "mes":
            month = int(row_code if calc.rows_dim == "mes" else col_code)
            return None if month in incomplete else births.get(month, 0)
        usable = [m for m in calc.months_in_scope if m not in incomplete]
        return sum(births.get(m, 0) for m in usable) if usable else None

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
        if calculation == "pni_nascidos" and calc.rows_dim == "mes" and not calc.cols_dim:
            incomplete = calc.ctx.get("incomplete", set())
            usable = [m for m in calc.months_in_scope if m not in incomplete]
            return sum(calc.ctx["births"].get(m, 0) for m in usable) if usable else None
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

    def load(self, recorte: dict[str, Any], spec: dict[str, Any], base, notes: list[str], progress=None) -> dict[str, Any]:
        if progress: progress(f"Lendo o SINASC {recorte['ano']} do município")
        rows, updated_at = self._cube(recorte, progress)
        wanted = set(recorte["meses"])
        facts = [tuple([int(row[0]), *[str(v) for v in row[1:-1]], int(row[-1])]) for row in rows if int(row[0]) in wanted]
        present = sorted({fact[0] for fact in facts})
        missing = [m for m in recorte["meses"] if m not in present]
        if missing:
            notes.insert(0, "Sem nascidos vivos de mães residentes no arquivo para: " + month_list(missing) + " (mês ainda não publicado ou sem registros).")
        births, incomplete, _updated = sinasc_births(recorte["ano"], recorte["municipio"], [], None)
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
