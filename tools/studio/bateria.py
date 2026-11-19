"""Bateria de perguntas do TabulaStudio: mede quantos pedidos o interpretador entende sem ajuste.

Uso (na raiz do projeto):
    python tools/studio/bateria.py                 # roda tudo e mostra os erros
    python tools/studio/bateria.py --base sinan-tuberculose
    python tools/studio/bateria.py --todas         # mostra também as que acertaram

Cada pergunta de `perguntas.json` traz a base, o texto como o usuário escreveria e o que se espera
da especificação. Só as chaves escritas em "espera" são conferidas:
    medidas, linhas, colunas      listas exatas (na ordem)
    filtros                       {campo: [valores]} completo; "*" aceita qualquer valor no campo.
                                  Filtros a mais contam como erro, a não ser com "outros_filtros": true
    transformacao, visual, ordenar, limite
    ano, meses, comparar, incluir_principal   (do recorte)
"ou": [ {...}, {...} ] aceita qualquer uma das respostas (quando há mais de um jeito certo).
A métrica de referência do PDF de viabilidade é acertar pelo menos 80% sem ajuste manual.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))

import studio  # noqa: E402

RECORTE = {"uf": "PA", "municipio": "150140", "municipio_nome": "Belém", "ano": 2025, "meses": list(range(1, 13))}


def _filters(spec: dict) -> dict[str, list]:
    out = {}
    for item in spec.get("filtros") or []:
        if "valores" in item:
            out[item["campo"]] = sorted(map(str, item["valores"]))
        else:
            out[item["campo"]] = [f"{item.get('min')}-{item.get('max')}"]
    return out


def describe(spec: dict) -> str:
    rec = spec.get("recorte") or {}
    parts = [f"medidas={spec.get('medidas')}"]
    if spec.get("linhas"): parts.append(f"linhas={spec['linhas']}")
    if spec.get("colunas"): parts.append(f"colunas={spec['colunas']}")
    if spec.get("filtros"): parts.append("filtros=" + json.dumps(_filters(spec), ensure_ascii=False))
    if spec.get("transformacao"): parts.append(f"transformacao={spec['transformacao']}")
    visual = spec.get("visual") or {}
    parts.append(f"visual={visual.get('tipo')}" + (f" limite={visual['limite']}" if visual.get("limite") else "") + (f" ordenar={visual['ordenar']}" if visual.get("ordenar") else ""))
    if rec.get("ano") != RECORTE["ano"]: parts.append(f"ano={rec.get('ano')}")
    if rec.get("meses") and rec.get("meses") != RECORTE["meses"]: parts.append(f"meses={rec['meses']}")
    if rec.get("comparar"): parts.append(f"comparar={rec['comparar']}" + (" (sem o principal)" if rec.get("incluir_principal") is False else ""))
    return " ".join(parts)


def check(spec: dict, expected: dict) -> list[str]:
    problems = []
    for key in ("medidas", "linhas", "colunas"):
        if key in expected and list(spec.get(key) or []) != expected[key]:
            problems.append(f"{key}: esperado {expected[key]}, veio {spec.get(key) or []}")
    if "filtros" in expected:
        got = _filters(spec)
        for field, values in expected["filtros"].items():
            if field not in got:
                problems.append(f"faltou o filtro {field}")
            elif values != "*" and sorted(map(str, values)) != got[field]:
                problems.append(f"filtro {field}: esperado {sorted(values)}, veio {got[field]}")
        if not expected.get("outros_filtros"):
            extra = sorted(set(got) - set(expected["filtros"]))
            if extra:
                problems.append("filtro a mais: " + ", ".join(f"{f}={got[f]}" for f in extra))
    if "transformacao" in expected and (spec.get("transformacao") or "") != expected["transformacao"]:
        problems.append(f"cálculo: esperado {expected['transformacao'] or 'nenhum'}, veio {spec.get('transformacao') or 'nenhum'}")
    visual = spec.get("visual") or {}
    for key, name in (("visual", "tipo"), ("ordenar", "ordenar"), ("limite", "limite")):
        if key in expected and visual.get(name) != expected[key]:
            problems.append(f"{key}: esperado {expected[key]}, veio {visual.get(name)}")
    rec = spec.get("recorte") or {}
    if "ano" in expected and rec.get("ano") != expected["ano"]:
        problems.append(f"ano: esperado {expected['ano']}, veio {rec.get('ano')}")
    if "meses" in expected and rec.get("meses") != expected["meses"]:
        problems.append(f"meses: esperado {expected['meses']}, veio {rec.get('meses')}")
    if "comparar" in expected:
        got = rec.get("comparar") or []
        want = expected["comparar"]
        if (sorted(got) if isinstance(got, list) else got) != (sorted(want) if isinstance(want, list) else want):
            problems.append(f"comparar: esperado {want}, veio {got}")
    if "incluir_principal" in expected and rec.get("incluir_principal", True) != expected["incluir_principal"]:
        problems.append(f"incluir o município principal: esperado {expected['incluir_principal']}, veio {rec.get('incluir_principal', True)}")
    return problems


def run_case(case: dict) -> tuple[bool, str, list[str]]:
    first_year = studio.get_base(case["base"]).data.get("primeiro_ano") or RECORTE["ano"]
    recorte = dict(RECORTE, ano=max(RECORTE["ano"], first_year), **(case.get("recorte") or {}))
    payload = {"texto": case["texto"], "base": case["base"], "recorte": recorte}
    try:
        result = studio.interpret(payload)
    except ValueError as exc:
        return False, f"(recusado: {exc})", ["o interpretador recusou o pedido"]
    spec = result.get("especificacao") or {}
    if not spec:
        return False, "(sem especificação: " + json.dumps({k: v for k, v in result.items() if k != "especificacao"}, ensure_ascii=False)[:200] + ")", ["o interpretador não montou uma especificação"]
    shared = {k: v for k, v in case["espera"].items() if k != "ou"}
    options = [{**shared, **option} for option in case["espera"].get("ou") or [{}]]
    attempts = [check(spec, option) for option in options]
    best = min(attempts, key=len)
    return not best, describe(spec), best


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arquivo", default=str(Path(__file__).with_name("perguntas.json")))
    parser.add_argument("--base", help="roda só as perguntas de uma base")
    parser.add_argument("--grupo", help="roda só um grupo (ajuste ou controle)")
    parser.add_argument("--todas", action="store_true", help="mostra também as perguntas que acertaram")
    args = parser.parse_args()
    cases = json.loads(Path(args.arquivo).read_text(encoding="utf-8"))["perguntas"]
    if args.base:
        cases = [c for c in cases if c["base"] == args.base]
    if args.grupo:
        cases = [c for c in cases if c.get("grupo", "ajuste") == args.grupo]
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    groups: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    failures = []
    for number, case in enumerate(cases, 1):
        ok, got, problems = run_case(case)
        totals[case["base"]][0] += ok
        totals[case["base"]][1] += 1
        groups[case.get("grupo", "ajuste")][0] += ok
        groups[case.get("grupo", "ajuste")][1] += 1
        if not ok or args.todas:
            print(f"{'OK  ' if ok else 'ERRO'} {number:>3}. [{case['base']}] {case['texto']}")
            print(f"        entendeu: {got}")
            for problem in problems:
                print(f"        · {problem}")
        if not ok:
            failures.append(case)
    hits = sum(t[0] for t in totals.values()); total = sum(t[1] for t in totals.values())
    print("\nAcertos por base")
    for base, (ok, n) in sorted(totals.items()):
        print(f"  {base:<22} {ok:>3}/{n:<3} {100 * ok / n:5.1f}%")
    print(f"  {'TOTAL':<22} {hits:>3}/{total:<3} {100 * hits / max(1, total):5.1f}%   (meta do PDF: 80%)")
    print("\nPor grupo (\"controle\" = perguntas escritas depois dos ajustes: é a medida honesta)")
    for name, (ok, n) in sorted(groups.items()):
        print(f"  {name:<22} {ok:>3}/{n:<3} {100 * ok / n:5.1f}%")
    return 0 if hits == total else 1


if __name__ == "__main__":
    sys.exit(main())
