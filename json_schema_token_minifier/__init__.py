"""JSON Schema Token Minifier: compress OpenAPI/MCP schemas and hoist shared $defs."""
from .core import (
    JsonSchemaMinifier,
    MinificationResult,
    SchemaMinifierError,
)

__version__ = "0.1.0"
__all__ = [
    "JsonSchemaMinifier",
    "MinificationResult",
    "SchemaMinifierError",
    "__version__",
]
