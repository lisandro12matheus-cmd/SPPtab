"""Regressão do painel de arboviroses, sem rede nem fichas reais.

Na raiz: python -m unittest discover -s tools/studio -p test_sinan_arbo.py
"""
import csv
import io
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
import studio
import studio_sources as sources


TOWN = "150140"
FIELDS = ("NU_ANO", "ID_MUNICIP", "ID_MN_RESI", "DT_SIN_PRI", "SEM_PRI",
          "NU_IDADE_N", "CS_SEXO", "CS_RACA", "CLASSI_FIN", "EVOLUCAO", "TPAUTOCTO")


class TestDate(date):
    @classmethod
    def today(cls):
        return cls(2027, 1, 5)


class SinanArboTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {
            2025: [(2025, "2025-12-31", "202553")],
            2026: [(2026, "2026-01-01", "202553"), (2026, "2026-06-07", "202623"),
                   (2026, "2026-12-27", "202652")],
            2027: [(2027, "2026-12-31", "202652"), (2027, "2027-01-01", "202652"),
                   (2027, "2027-01-02", "202652"), (2027, "2027-01-03", "202701"),
                   # Uma ficha repetida no export de outro ano não deve contar duas vezes.
                   (2026, "2026-12-27", "202652")],
        }
        overrides = [
            patch.object(sources, "date", TestDate),
            patch.object(sources, "STUDIO_CACHE", self.root / "cache"),
            patch.object(sources.tb, "_sinan_dengue_archive", side_effect=self.archive),
            patch.object(studio, "_municipalities", return_value=[{"code": TOWN, "name": "Belém"}]),
            patch.object(studio, "time", SimpleNamespace(time=time.time, localtime=lambda: SimpleNamespace(tm_year=2027))),
        ]
        for override in overrides:
            self.addCleanup(override.stop)
            mock = override.start()
            if override.attribute == "_sinan_dengue_archive":
                self.download = mock

    def archive(self, year, report_id, progress):
        if year not in self.files:
            raise ValueError("O arquivo anual ainda não está disponível.")
        path = self.root / f"{report_id}-{year}.zip"
        data = io.StringIO(newline="")
        writer = csv.writer(data)
        writer.writerow(FIELDS)
        for notified, onset, week in self.files[year]:
            writer.writerow((notified, TOWN, TOWN, onset, week, "4032", "M", "4", "1", "1", "1"))
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("fixture.csv", data.getvalue())
        return path, "2027-01-05"

    def chart(self, year, months, dimension, filters=()):
        return studio.run({"especificacao": {
            "base": "sinan-arboviroses", "recorte": {
                "uf": "PA", "municipio": TOWN, "municipio_nome": "Belém", "ano": year, "meses": months,
            }, "linhas": [dimension], "colunas": [], "medidas": ["notificacoes"], "filtros": list(filters),
        }})

    def test_curva_epidemiologica_dos_tres_agravos(self):
        result = self.chart(2026, [12], "semana")
        self.assertEqual({c["linha"]: c["valores"]["notificacoes"] for c in result["celulas"]}, {"52": 12})
        self.assertTrue(any("ano epidemiológico (2026)" in n for n in result["notas"]))
        result = self.chart(2027, [1], "semana")
        self.assertEqual({c["linha"]: c["valores"]["notificacoes"] for c in result["celulas"]}, {"1": 3})

    def test_meses_civis_e_notificacao_tardia(self):
        dec = self.chart(2026, [12], "mes")
        jan = self.chart(2027, [1], "mes")
        regular = self.chart(2026, [6], "mes")
        self.assertEqual(dec["celulas"][0]["valores"]["notificacoes"], 6)
        self.assertEqual(jan["celulas"][0]["valores"]["notificacoes"], 9)
        self.assertEqual(regular["celulas"][0]["valores"]["notificacoes"], 3)
        # Já no filtro semanal, 01/01/2026 faz parte de 2025.
        weekly = self.chart(2026, [1], "semana")
        self.assertEqual(weekly["celulas"], [])
        filtered = self.chart(2026, [12], "agravo", [{"campo": "semana", "valores": ["52"]}])
        self.assertEqual(sorted(c["valores"]["notificacoes"] for c in filtered["celulas"]), [4, 4, 4])

    def test_se_01_que_comeca_em_dezembro(self):
        with patch.object(sources, "date", type("Date2021", (date,), {"today": classmethod(lambda cls: cls(2021, 1, 5))})):
            self.files.update({2019: [(2019, "2019-12-29", "202001")], 2020: [(2020, "2020-01-01", "202001")], 2021: []})
            result = self.chart(2020, [1], "semana")
        self.assertEqual({c["linha"]: c["valores"]["notificacoes"] for c in result["celulas"]}, {"1": 6})

    def test_arquivo_adjacente_indisponivel_e_cache(self):
        del self.files[2027]
        legacy = self.root / "cache" / "sinan" / "2026-1-f1"
        legacy.mkdir(parents=True)
        (legacy / "pronto.json").write_text("{}")
        first = self.chart(2026, [12], "semana")
        count = self.download.call_count
        again = self.chart(2026, [12], "semana")
        self.assertEqual(self.download.call_count, count)
        self.assertEqual(first["celulas"], again["celulas"])
        self.assertEqual(first["celulas"][0]["valores"]["notificacoes"], 3)
        self.assertTrue(any("não consultados" in n and "2027" in n for n in first["notas"]))
        self.assertTrue((legacy / "pronto.json").exists())
        self.assertFalse(list(self.root.glob("*.zip")))

    def test_semana_invalida_preserva_categoria_sem_semana(self):
        self.assertEqual(sources._sinan_arbo_week(date(2027, 1, 2), "nan"), (2026, "0"))
        self.assertEqual(sources._sinan_arbo_week(date(2027, 1, 3), "202754"), (2027, "0"))
        self.assertEqual(sources._sinan_arbo_week(date(2027, 1, 2), "202652.0"), (2026, "52"))


if __name__ == "__main__":
    unittest.main()
