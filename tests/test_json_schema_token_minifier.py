import contextlib
import copy
import io
import json
import unittest
from json_schema_token_minifier import JsonSchemaMinifier, SchemaMinifierError
from json_schema_token_minifier.cli import main


class TestJsonSchemaTokenMinifier(unittest.TestCase):
    def test_strips_examples_extensions_and_tautological_descriptions(self):
        raw = {
            "type": "object",
            "x-vendor": "abc",
            "properties": {
                "user_id": {
                    "type": "string",
                    "title": "user_id",
                    "description": "The user id",
                    "examples": ["u_123"],
                    "pattern": "^u_[0-9]+$",
                }
            },
            "required": ["user_id"],
        }
        snapshot = copy.deepcopy(raw)
        res = JsonSchemaMinifier().minify(raw)
        self.assertEqual(raw, snapshot)
        prop = res.schema["properties"]["user_id"]
        self.assertNotIn("examples", prop)
        self.assertNotIn("title", prop)
        self.assertNotIn("description", prop)
        self.assertEqual(prop["pattern"], "^u_[0-9]+$")
        self.assertNotIn("x-vendor", res.schema)

    def test_hoists_repeated_subschemas_into_defs(self):
        addr = {
            "type": "object",
            "properties": {
                "city": {"type": "string", "minLength": 1},
                "postal": {"type": "string", "pattern": "^[0-9]{5}$"},
            },
            "required": ["city", "postal"],
        }
        schema = {
            "type": "object",
            "properties": {"home": copy.deepcopy(addr), "work": copy.deepcopy(addr)},
        }
        res = JsonSchemaMinifier().minify(schema)
        self.assertEqual(res.hoisted_defs_count, 1)
        self.assertIn("$defs", res.schema)
        self.assertEqual(res.schema["properties"]["home"]["$ref"], "#/$defs/D0")
        self.assertEqual(res.schema["properties"]["work"]["$ref"], "#/$defs/D0")
        self.assertGreater(res.savings_pct, 10.0)

    def test_truncates_long_descriptions_cleanly(self):
        schema = {
            "type": "object",
            "properties": {
                "note": {
                    "type": "string",
                    "description": "First concise sentence. " + ("Extra verbose filler words " * 8),
                }
            },
        }
        res = JsonSchemaMinifier(max_desc_chars=40).minify(schema)
        self.assertEqual(res.schema["properties"]["note"]["description"], "First concise sentence.")

    def test_invalid_inputs_raise_error(self):
        with self.assertRaises(SchemaMinifierError):
            JsonSchemaMinifier(max_desc_chars=4)
        with self.assertRaises(SchemaMinifierError):
            JsonSchemaMinifier().minify(["not-a-dict"])  # type: ignore[arg-type]

    def test_cli_demo_execution(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertGreater(out["stats"]["savings_pct"], 25.0)
        self.assertLess(out["stats"]["minified_tokens"], out["stats"]["original_tokens"])


if __name__ == "__main__":
    unittest.main()
