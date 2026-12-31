import csv
import io
import json
import random
import sqlite3
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from joinbudget import InputError, analyze
from joinbudget.cli import main

ROOT = Path(__file__).resolve().parents[1]


class Cases(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a, self.b = (Path(temp.name) / name for name in ("left", "right"))
        self.write("id,n\nx,1\nx,2\ny,3\n", "id\nx\nx\nz\n")

    def write(self, a, b):
        self.a.write_text(a, encoding="utf8")
        self.b.write_text(b, encoding="utf8")

    def report(self, **options):
        return analyze(self.a, self.b, keys=["id"], **options)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main([str(self.a), str(self.b), "--key", "id", *args])
            except SystemExit as exit:
                code = exit.code
        return code, out.getvalue(), err.getvalue()

    def test_equal_totals_hide_loss(self):
        report = self.report(amount="n")
        self.assertEqual(
            report["cents"],
            dict(input=600, unmatched=300, repeated=300, inner=600, left=900),
        )
        self.assertEqual(report["many_to_many_keys"], 1)
        self.assertEqual(report["largest_key_pairs"], 4)

    def test_threshold_inclusive(self):
        self.assertEqual(
            self.run_cli("--max-rows", "5", "--max-unmatched-left", "1")[0], 0
        )
        self.assertEqual(self.run_cli("--join", "full", "--max-rows", "5")[0], 1)

    def test_machine_output(self):
        code, out, err = self.run_cli(
            "--unique", "both", "--max-unmatched-left", "0", "--json"
        )
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(len(json.loads(out)["violations"]), 3)
        self.assertNotIn("cents", json.loads(out))

    def test_errors(self):
        self.assertEqual(self.run_cli("--max-rows", "-1")[0], 2)
        self.a.write_bytes(b"id\n\xff")
        self.assertEqual(self.run_cli()[0], 2)
        self.a.unlink()
        self.assertEqual(self.run_cli()[0], 2)

    def test_never_print_cells(self):
        self.write("id,n\nSECRET,0.01\n", "id\nSECRET\n")
        self.assertNotIn("SECRET", str(self.run_cli("--amount", "n")))
        self.a.write_text("id,n\nSECRET,PRIVATE\n")
        code, out, err = self.run_cli("--amount", "n")
        self.assertEqual((code, out), (2, ""))
        self.assertNotIn("PRIVATE", err)

    def test_bad_csv(self):
        for data in (
            "",
            "id,id\nx,y",
            "id,\nx,y",
            "other\nx",
            "id\nx,y",
            "id\n\n",
            'id\n"broken',
        ):
            with self.subTest(data=data), self.assertRaises(InputError):
                self.a.write_text(data)
                self.report()

    def test_keys(self):
        for keys, right in [
            ([], None),
            (["id", "id"], None),
            ("id", None),
            (["id"], ["id", "n"]),
            (["id"], []),
        ]:
            with self.assertRaises(InputError):
                analyze(self.a, self.b, keys=keys, right_keys=right)

    def test_money(self):
        for raw in (
            "",
            "0.001",
            " 1",
            "NaN",
            "1e4",
            "1.",
            "+2",
            "$5",
            "1_2",
            "９",
            "9999999999999999999",
        ):
            self.a.write_text(f"id,n\nx,{raw}\n")
            with self.assertRaises(InputError):
                self.report(amount="n")
        self.a.write_text("id,n\nx,999999999999999999.99\ny,-0.1\n")
        self.assertEqual(self.report(amount="n")["cents"]["input"], 10**20 - 11)

    def test_composite_bom_quotes(self):
        self.write(
            '\ufeffid;loc\n01;"a;\nb"\n1;x\n1;\n', 'key;site\n01;"a;\nb"\n01;x\n1;\n'
        )
        options = dict(keys=["id", "loc"], right_keys=["key", "site"], delimiter=";")
        r = analyze(self.a, self.b, **options)
        self.assertEqual(r["rows"], dict(inner=1, left=3, right=3, full=5))
        with self.assertRaises(InputError):
            analyze(self.a, self.b, **options, blanks="error")

    def test_massive_product(self):
        self.write("id\n" + "a\n" * 50000, "id\n" + "a\n" * 50000)
        self.assertEqual(self.report()["rows"]["full"], 2500000000)

    def test_matched_composite_keys(self):
        self.write(
            "id,area\na,N\na,N\na,S\na,S\nb,N\nc,\nd,S\n",
            "id,area\na,N\na,N\na,N\na,S\na,S\nb,N\nc,\ne,S\n",
        )
        # Two repeated keys and a singleton produce 6 + 4 + 1 pairs.
        code, out, err = self.run_cli("--key", "area", "--json")
        self.assertEqual((code, err), (0, ""))
        report = json.loads(out)
        self.assertEqual(report["matched_keys"], 3)
        self.assertEqual(report["many_to_many_keys"], 2)
        self.assertEqual(report["rows"]["inner"], 11)

    def test_disjoint_keys(self):
        self.write("id\na\n", "id\nb\n")
        self.assertEqual(self.report()["matched_keys"], 0)

    def test_no_rows(self):
        self.write("id,n\n", "id\n")
        self.assertEqual(self.report()["matched_keys"], 0)
        self.assertEqual(self.report(amount="n")["cents"]["left"], 0)
        self.assertEqual(self.run_cli("--max-rows", "0", "--unique", "both")[0], 0)

    def test_readme(self):
        self.a = ROOT / "examples/orders.csv"
        self.b = ROOT / "examples/suppliers.csv"
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(
                main(
                    [
                        str(self.a),
                        str(self.b),
                        "--key",
                        "supplier",
                        "--right-key",
                        "vendor",
                        "--amount",
                        "amount",
                    ]
                ),
                0,
            )
        self.assertIn(out.getvalue(), (ROOT / "README.md").read_text(encoding="utf8"))

    def test_regional_join_example(self):
        readme = (ROOT / "README.md").read_text(encoding="utf8")
        paths = ["examples/regional_orders.csv", "examples/regional_suppliers.csv"]
        inputs = [str(ROOT / path) for path in paths]
        for extra, rows, total, repeated in [
            ([], 4, 20000, 10000),
            (["--key", "region"], 2, 10000, 0),
        ]:
            with self.subTest(extra=extra), redirect_stdout(io.StringIO()) as out:
                options = ["--key", "supplier", *extra, "--amount", "amount"]
                self.assertEqual(main([*inputs, *options]), 0)
                report = out.getvalue()
                self.assertIn(f"rows: inner={rows}  left={rows}", report)
                self.assertIn(
                    f"cents: input=10000  unmatched=0  repeated={repeated}  left={total}  inner={total}",
                    report,
                )
                command = " ".join(["python", "-m", "joinbudget", *paths, *options])
                self.assertIn(f"{command}\n```\n\n```text\n{report}```", readme)

    def test_database_oracle(self):
        rng = random.Random(2026)
        for trial in range(150):
            with self.subTest(trial=trial), closing(sqlite3.connect(":memory:")) as db:
                for table, path in [("a", self.a), ("b", self.b)]:
                    rows = [
                        (
                            rng.choice([None, "A", "a", "1", "01", " "]),
                            rng.randrange(-50, 60),
                        )
                        for _ in range(rng.randrange(15))
                    ]
                    db.execute(f"CREATE TABLE {table}(id TEXT, n INTEGER)")
                    db.executemany(f"INSERT INTO {table} VALUES (?,?)", rows)
                    with path.open("w", newline="") as stream:
                        csv.writer(stream).writerows([("id", "n"), *rows])
                report = self.report(amount="n")
                distinct = db.execute(
                    "SELECT count(DISTINCT id) FROM a JOIN b USING(id)"
                ).fetchone()[0]
                self.assertEqual(report["matched_keys"], distinct)
                for kind in ("inner", "left"):
                    count, total = db.execute(
                        f"SELECT count(*),coalesce(sum(a.n),0) FROM a {kind} JOIN b USING(id)"
                    ).fetchone()
                    self.assertEqual(report["rows"][kind], count)
                    self.assertEqual(report["cents"][kind], total * 100)
                right = db.execute(
                    "SELECT count(*) FROM b LEFT JOIN a USING(id)"
                ).fetchone()[0]
                missing = db.execute(
                    "SELECT count(*) FROM b WHERE NOT EXISTS(SELECT 1 FROM a WHERE a.id=b.id)"
                ).fetchone()[0]
                self.assertEqual(report["rows"]["right"], right)
                self.assertEqual(
                    report["rows"]["full"], report["rows"]["left"] + missing
                )
