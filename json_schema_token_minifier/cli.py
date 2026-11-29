"""CLI for JSON Schema Token Minifier."""
import argparse
import json
import sys
from typing import Any, Dict, List, Optional
from .core import JsonSchemaMinifier


_DEMO_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "x-internal-owner": "platform-team",
    "properties": {
        "primary_address": {
            "type": "object",
            "title": "primary_address",
            "description": "The primary mailing address used for invoicing and physical correspondence across regions.",
            "properties": {
                "street": {"type": "string", "description": "The street.", "examples": ["123 Main St"]},
                "country": {"type": "string", "minLength": 2, "maxLength": 2},
            },
            "required": ["street", "country"],
        },
        "backup_address": {
            "type": "object",
            "title": "backup_address",
            "description": "Backup address.",
            "properties": {
                "street": {"type": "string", "description": "Street", "examples": ["456 Oak Ave"]},
                "country": {"type": "string", "minLength": 2, "maxLength": 2},
            },
            "required": ["street", "country"],
        },
    },
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Minify OpenAPI/MCP JSON Schemas for LLM context")
    parser.add_argument("--input", help="Path to JSON Schema file")
    parser.add_argument("--max-desc-chars", type=int, default=80, help="Max description length")
    parser.add_argument("--min-hoist", type=int, default=2, help="Min repeats to hoist into $defs")
    args = parser.parse_args(argv)

    if args.input:
        with open(args.input, "r", encoding="utf-8") as fh:
            schema = json.load(fh)
    else:
        schema = _DEMO_SCHEMA

    minifier = JsonSchemaMinifier(
        max_desc_chars=args.max_desc_chars,
        min_hoist_count=args.min_hoist,
    )
    res = minifier.minify(schema)
    print(json.dumps({
        "stats": {
            "original_tokens": res.original_tokens,
            "minified_tokens": res.minified_tokens,
            "savings_pct": round(res.savings_pct, 2),
            "hoisted_defs_count": res.hoisted_defs_count,
        },
        "schema": res.schema,
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
