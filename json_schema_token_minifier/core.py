"""Core JSON Schema prose stripper, description compactor, and $defs hoister."""
import copy
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple


_WORD_RE = re.compile(r"\w+|[^\w\s]")
_WS_RE = re.compile(r"\s+")
_STRIP_KEYS_DEFAULT = frozenset({"examples", "example", "$comment"})


class SchemaMinifierError(ValueError):
    """Raised when schema input or minifier configuration is invalid."""


@dataclass(frozen=True)
class MinificationResult:
    """Minified JSON schema alongside character and token reduction statistics."""
    schema: Dict[str, Any]
    original_chars: int
    minified_chars: int
    original_tokens: int
    minified_tokens: int
    savings_pct: float
    hoisted_defs_count: int


def _count_tokens(obj: Any) -> int:
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    return len(_WORD_RE.findall(text))


def _is_tautological(prop_name: str, desc: str) -> bool:
    norm_prop = set(re.findall(r"[a-z0-9]+", prop_name.lower().replace("_", " ")))
    norm_desc = [
        w for w in re.findall(r"[a-z0-9]+", desc.lower())
        if w not in {"the", "a", "an", "of", "for", "user", "item", "value", "field", "id"} or w in norm_prop
    ]
    if not norm_prop or not norm_desc:
        return False
    return set(norm_desc).issubset(norm_prop)


class JsonSchemaMinifier:
    """Compresses verbose OpenAPI/MCP JSON Schemas while preserving validation constraints."""

    def __init__(
        self,
        max_desc_chars: int = 80,
        min_hoist_count: int = 2,
        min_hoist_chars: int = 45,
        strip_extensions: bool = True,
        drop_tautological_desc: bool = True,
    ) -> None:
        if max_desc_chars < 10:
            raise SchemaMinifierError("max_desc_chars must be >= 10")
        if min_hoist_count < 2:
            raise SchemaMinifierError("min_hoist_count must be >= 2")
        if min_hoist_chars < 10:
            raise SchemaMinifierError("min_hoist_chars must be >= 10")
        self.max_desc_chars = max_desc_chars
        self.min_hoist_count = min_hoist_count
        self.min_hoist_chars = min_hoist_chars
        self.strip_extensions = strip_extensions
        self.drop_tautological_desc = drop_tautological_desc

    def _shorten_desc(self, text: str) -> str:
        collapsed = _WS_RE.sub(" ", text).strip()
        if len(collapsed) <= self.max_desc_chars:
            return collapsed
        # Prefer first sentence if it fits
        dot = collapsed.find(". ")
        if 0 < dot + 1 <= self.max_desc_chars:
            return collapsed[: dot + 1]
        cut = collapsed[: self.max_desc_chars - 3].rstrip()
        return cut + "..."

    def _clean_node(self, node: Any, prop_name: Optional[str] = None) -> Any:
        if isinstance(node, list):
            return [self._clean_node(x) for x in node]
        if not isinstance(node, dict):
            return node

        cleaned: Dict[str, Any] = {}
        for k, v in node.items():
            if k in _STRIP_KEYS_DEFAULT:
                continue
            if self.strip_extensions and k.startswith("x-"):
                continue
            if k == "title" and prop_name and isinstance(v, str):
                if v.strip().lower().replace(" ", "_") == prop_name.lower():
                    continue
            if k == "description" and isinstance(v, str):
                short = self._shorten_desc(v)
                if not short:
                    continue
                if self.drop_tautological_desc and prop_name and _is_tautological(prop_name, short):
                    continue
                cleaned[k] = short
                continue
            if k == "properties" and isinstance(v, dict):
                cleaned[k] = {pk: self._clean_node(pv, prop_name=pk) for pk, pv in v.items()}
                continue
            if k in ("$defs", "definitions") and isinstance(v, dict):
                cleaned[k] = {dk: self._clean_node(dv) for dk, dv in v.items()}
                continue
            cleaned[k] = self._clean_node(v)
        return cleaned

    def _hoist_shared_defs(self, root: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        counts: Dict[str, int] = {}
        canon_to_obj: Dict[str, Dict[str, Any]] = {}

        def collect(node: Any, in_defs: bool = False) -> None:
            if isinstance(node, list):
                for item in node:
                    collect(item, in_defs=in_defs)
                return
            if not isinstance(node, dict):
                return
            # Eligible subschema: non-trivial object/enum/combinator without existing $ref
            if not in_defs and "$ref" not in node and (
                "properties" in node or "enum" in node or "anyOf" in node or "oneOf" in node
            ):
                canon = json.dumps(node, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                if len(canon) >= self.min_hoist_chars:
                    digest = hashlib.sha1(canon.encode("utf-8")).hexdigest()[:12]
                    counts[digest] = counts.get(digest, 0) + 1
                    canon_to_obj[digest] = node
            for k, v in node.items():
                collect(v, in_defs=(in_defs or k in ("$defs", "definitions")))

        collect(root)
        hoist_digests = [d for d, c in counts.items() if c >= self.min_hoist_count]
        if not hoist_digests:
            return root, 0

        existing_defs: Dict[str, Any] = dict(root.get("$defs", {}))
        used_names: Set[str] = set(existing_defs.keys())
        digest_to_name: Dict[str, str] = {}

        # Sort deterministically by count desc then digest
        hoist_digests.sort(key=lambda d: (-counts[d], d))
        idx = 0
        for d in hoist_digests:
            while f"D{idx}" in used_names:
                idx += 1
            name = f"D{idx}"
            used_names.add(name)
            digest_to_name[d] = name
            existing_defs[name] = copy.deepcopy(canon_to_obj[d])

        def replace(node: Any, is_defs_section: bool = False) -> Any:
            if isinstance(node, list):
                return [replace(x, is_defs_section=is_defs_section) for x in node]
            if not isinstance(node, dict):
                return node
            if not is_defs_section and "$ref" not in node and (
                "properties" in node or "enum" in node or "anyOf" in node or "oneOf" in node
            ):
                canon = json.dumps(node, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                digest = hashlib.sha1(canon.encode("utf-8")).hexdigest()[:12]
                if digest in digest_to_name:
                    return {"$ref": f"#/$defs/{digest_to_name[digest]}"}
            out: Dict[str, Any] = {}
            for k, v in node.items():
                out[k] = replace(v, is_defs_section=(is_defs_section or k in ("$defs", "definitions")))
            return out

        replaced = replace(root)
        replaced["$defs"] = existing_defs
        return replaced, len(digest_to_name)

    def minify(self, schema: Dict[str, Any]) -> MinificationResult:
        """Compress schema and report character and token savings."""
        if not isinstance(schema, dict):
            raise SchemaMinifierError("Schema must be a JSON object (dict)")

        orig_chars = len(json.dumps(schema, ensure_ascii=False))
        orig_tokens = _count_tokens(schema)

        cleaned = self._clean_node(copy.deepcopy(schema))
        hoisted, hoisted_count = self._hoist_shared_defs(cleaned)

        min_chars = len(json.dumps(hoisted, separators=(",", ":"), ensure_ascii=False))
        min_tokens = _count_tokens(hoisted)
        savings = ((orig_tokens - min_tokens) / orig_tokens * 100.0) if orig_tokens > 0 else 0.0

        return MinificationResult(
            schema=hoisted,
            original_chars=orig_chars,
            minified_chars=min_chars,
            original_tokens=orig_tokens,
            minified_tokens=min_tokens,
            savings_pct=savings,
            hoisted_defs_count=hoisted_count,
        )
