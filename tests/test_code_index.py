import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from clientops.code_index import analyze_file, search
from clientops.repositories import Lookup, source


class CodeIndexTests(TestCase):
    def test_python(self):
        files = {
            "api/view.py": analyze_file(
                "Python",
                "from . import stock\n@app.route('/items', methods=['GET','POST'])\n"
                "async def restock():\n    return stock.lookup('secret-value')\n",
            ),
            "api/stock.py": analyze_file("Python", "class Warehouse:\n    pass"),
        }
        self.assertNotIn("secret-value", json.dumps(files))
        self.assertEqual(search(files, "POST /items")["results"][0]["hits"][0]["line"], 2)
        self.assertIn("api/stock.py", search(files, ".stock")["results"][0]["hits"][0]["label"])
        self.assertEqual(search(files, "lookup")["results"][0]["hits"][0]["line"], 4)
        self.assertEqual(search(files, "warehouse")["total"], 1)

    def test_typescript(self):
        files = {
            "src/main.ts": analyze_file(
                "TypeScript", "import { read } from './db';\nrouter.get('/items',read);"
            ),
            "src/db.ts": analyze_file("TypeScript", "export const read = async () => 7;"),
        }
        self.assertEqual(search(files, "GET /items")["total"], 1)
        self.assertEqual(search(files, "src/db.ts")["total"], 2)
        self.assertEqual(files["src/db.ts"]["symbols"][0]["name"], "read")

    def test_java(self):
        f = analyze_file(
            "Java",
            'public class Report {\n@GetMapping("/today")\npublic int count() {return 1;}\n}',
        )
        self.assertEqual([s["name"] for s in f["symbols"]], ["Report", "count"])
        self.assertEqual(f["routes"][0]["path"], "/today")

    def test_pagination(self):
        files = {str(i) + ".py": analyze_file("Python", "") for i in range(12)}
        self.assertEqual(len(search(files, "")["results"]), 10)
        self.assertEqual(len(search(files, "", 10)["results"]), 2)

    def test_source_permissions(self):
        for path in ("../secrets", "https://example.org/src", "org/../../file"):
            with self.assertRaises(ValidationError):
                Lookup(repository=path)
        with (
            TemporaryDirectory() as tmp,
            patch("clientops.repositories.SOURCES", Path(tmp)),
            patch("clientops.repositories.github_settings") as github,
        ):
            github.return_value = {
                "repository": "org/project",
                "token": "reader",
                "publisher": "other",
            }
            args = dict(t="north", repo="org/project")
            self.assertEqual(source(None, args), ("https://github.com/org/project.git", "reader"))
            with self.assertRaises(HTTPException):
                source(None, dict(t="north", repo="org/other"))
            Path(tmp, "north.json").write_text(json.dumps({"org/project": tmp}))
            self.assertEqual(source(None, args), (str(Path(tmp).resolve()), None))
            github.return_value = None
            with self.assertRaises(HTTPException):
                source(None, dict(t="org_" + "1" * 32, repo="org/project"))
