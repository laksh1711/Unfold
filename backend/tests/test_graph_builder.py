from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.analyzers.graph_builder import build_analysis
from app.analyzers.scanner import scan_repository


def analyze(sources: dict[str, str]) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name, content in sources.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        scanned = scan_repository(root)
        return build_analysis(scanned["files"], scanned["tree"], root)


class OddFileTests(unittest.TestCase):
    def test_a_file_the_parser_cannot_handle_does_not_fail_the_analysis(self) -> None:
        with self.assertLogs("app.analyzers.graph_builder", level="ERROR"):
            analysis = analyze(
                {
                    "huge.py": "total = " + " + ".join(["1"] * 5000),
                    "a.py": "import b\n",
                    "b.py": "value = 1\n",
                }
            )

        files = {file["path"]: file for file in analysis["files"]}
        self.assertIn("could not be analyzed", files["huge.py"]["parse_error"])
        self.assertIsNone(files["a.py"]["parse_error"])
        self.assertEqual(files["a.py"]["internal_dependencies"], ["b.py"])

    def test_unexpected_package_json_shapes_do_not_fail_the_analysis(self) -> None:
        for content in ("[]", '"text"', "null", '{"scripts": ["build"]}', "[" * 100_000):
            with self.subTest(content=content[:30]):
                analysis = analyze({"package.json": content, "a.py": "value = 1\n"})
                self.assertEqual(len(analysis["files"]), 2)


class OverviewGroupingTests(unittest.TestCase):
    def test_root_level_files_are_separate_from_a_folder_named_root(self) -> None:
        analysis = analyze({
            "main.py": "import root.helper\nimport other.util\n",
            "root/helper.py": "import main\n",
            "other/util.py": "value = 1\n",
        })
        overview = analysis["overview"]
        ids = {file["path"]: file["id"] for file in analysis["files"]}
        folders = {node["data"]["path"]: node for node in overview["nodes"]}
        self.assertEqual(set(folders), {"/", "root", "other"})
        self.assertEqual(len({node["id"] for node in folders.values()}), 3)
        self.assertEqual(folders["/"]["data"]["name"], "Root")
        self.assertEqual(folders["root"]["data"]["name"], "root")
        self.assertEqual(folders["/"]["data"]["fileIds"], [ids["main.py"]])
        self.assertEqual(folders["root"]["data"]["fileIds"], [ids["root/helper.py"]])
        self.assertEqual(folders["other"]["data"]["fileIds"], [ids["other/util.py"]])
        self.assertEqual(set(overview["groups"]), {"/", "root", "other"})
        connections = {(edge["source"], edge["target"]) for edge in overview["edges"]}
        self.assertEqual(connections, {
            (folders["/"]["id"], folders["root"]["id"]),
            (folders["root"]["id"], folders["/"]["id"]),
            (folders["/"]["id"], folders["other"]["id"]),
        })
        self.assertEqual(overview["stats"]["nodeCount"], 3)
        self.assertEqual(overview["stats"]["edgeCount"], 3)

    def test_folder_named_root_keeps_its_path_without_top_level_files(self) -> None:
        overview = analyze({"root/helper.py": "value = 1\n"})["overview"]
        self.assertEqual(len(overview["nodes"]), 1)
        node = overview["nodes"][0]["data"]
        self.assertEqual(node["name"], "root")
        self.assertEqual(node["path"], "root")
        self.assertEqual(set(overview["groups"]), {"root"})

    def test_top_level_files_still_form_one_root_group(self) -> None:
        overview = analyze({"a.py": "import b\n", "b.py": "value = 1\n"})["overview"]
        self.assertEqual(len(overview["nodes"]), 1)
        node = overview["nodes"][0]["data"]
        self.assertEqual(node["name"], "Root")
        self.assertEqual(node["path"], "/")
        self.assertEqual(len(node["fileIds"]), 2)
        self.assertEqual(overview["edges"], [])


if __name__ == "__main__":
    unittest.main()
