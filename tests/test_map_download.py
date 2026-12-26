import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from map_download import CatalogParser, download_map, update_map


class MapDownloadTest(unittest.TestCase):
    def test_catalog_accepts_only_official_standard_maps(self):
        parser = CatalogParser()
        parser.feed('''<a href="/download?standard=yes&amp;file=Andorra_europe_2.obf.zip">Andorra</a>
        <a href="https://elsewhere.invalid/download?standard=yes&amp;file=Germany_europe_2.obf.zip">Germany</a>
        <a href="/download?road=yes&amp;file=Road_2.obf.zip">Roads</a>''')
        self.assertEqual(list(parser.entries), ["Andorra_europe_2.obf.zip"])

    def test_download_extracts_only_to_target_path(self):
        memory = io.BytesIO()
        with zipfile.ZipFile(memory, "w") as archive:
            archive.writestr("../outside.obf", b"sample map")
        memory.seek(0)
        memory.headers = {"Content-Length": str(len(memory.getvalue()))}
        with tempfile.TemporaryDirectory() as folder, patch("map_download.get", return_value=memory), \
                patch("map_download.map_info", return_value={"date": "2026-11-01"}):
            result = download_map("Andorra_europe_2.obf.zip", folder)
            self.assertEqual(Path(result["path"]), Path(folder) / "Andorra_europe.obf")
            self.assertEqual(list(Path(folder).iterdir()), [Path(result["path"])])
            self.assertEqual(Path(result["path"]).read_bytes(), b"sample map")

    def test_catalog_reads_data_date_from_table(self):
        parser = CatalogParser()
        parser.feed(
            '<tr><td><a href="/download?standard=yes&amp;file=Andorra_europe_2.obf.zip">'
            'Andorra</a></td><td>01.11.2026</td><td>5.0</td></tr>'
        )
        self.assertEqual(parser.entries["Andorra_europe_2.obf.zip"]["date"], "2026-11-01")

    def test_update_replaces_only_with_a_valid_current_map(self):
        filename = "Andorra_europe_2.obf.zip"
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "Andorra_europe.obf"
            target.write_bytes(b"old map")
            for date, updated in (("2026-10-01", False), ("2026-12-01", True)):
                with self.subTest(date=date):
                    memory = io.BytesIO()
                    with zipfile.ZipFile(memory, "w") as archive:
                        archive.writestr("Andorra_europe.obf", b"new map")
                    memory.seek(0)
                    memory.headers = {}
                    with patch("map_download.get", return_value=memory), patch(
                            "map_download.map_info",
                            side_effect=[{"date": date}, {"date": "2026-11-01"}]):
                        result = update_map(str(target), filename)
                    self.assertEqual("path" in result, updated)
                    self.assertEqual(target.read_bytes(), b"new map" if updated else b"old map")

    def test_download_catalog_groups_countries_and_finds_installed_maps(self):
        from map_download import download_catalog

        records = [{"filename": name, "title": name, "date": "2026-11-01"}
                   for name in ("Germany_rheinland-pfalz_europe_2.obf.zip",
                                "France_grand-est_europe_2.obf.zip",
                                "Germany_baden-wuerttemberg_karlsruhe_europe_2.obf.zip")]
        installed = Path("/maps/Germany_baden-wuerttemberg_karlsruhe_europe_2.obf")
        with patch("map_download.read_catalog", return_value={"entries": records}), \
                patch("map_download.map_paths", return_value=[installed]) as paths, \
                patch("map_download.map_info", return_value={"date": "2026-11-01"}):
            cards = download_catalog(str(installed))["entries"]
        paths.assert_called_once_with(str(installed))
        self.assertEqual([card["country"] for card in cards], ["Deutschland", "Deutschland", "Frankreich"])
        self.assertEqual(cards[0]["label"], "baden wuerttemberg · karlsruhe")
        self.assertEqual(cards[0]["installed_path"], str(installed))
        self.assertEqual(cards[0]["update_status"], "current")
        self.assertEqual(cards[1]["installed_path"], "")

    def test_map_dates_distinguish_outdated_and_unknown(self):
        from map_download import date_status

        self.assertEqual(date_status("2026-10-01", "2026-11-01"), "outdated")
        self.assertEqual(date_status("2026-12-01", "2026-11-01"), "newer")
        self.assertEqual(date_status("", "2026-11-01"), "")
