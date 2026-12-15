"""Describe and UI API: parsing and the client that fetches them (INT-024, §9.2)."""

from dataloaderpp.connectors.salesforce.schema.client import (
    DescribeClient,
    HttpGet,
    HttpReply,
    HttpSend,
)
from dataloaderpp.connectors.salesforce.schema.parse import (
    MAX_RESPONSE_BYTES,
    parse_global_describe,
    parse_object_describe,
    parse_picklist_values,
    parse_versions,
)

__all__ = [
    "MAX_RESPONSE_BYTES",
    "DescribeClient",
    "HttpGet",
    "HttpReply",
    "HttpSend",
    "parse_global_describe",
    "parse_object_describe",
    "parse_picklist_values",
    "parse_versions",
]
