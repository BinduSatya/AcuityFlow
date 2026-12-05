"""Check the application's Agent 3A connection without exposing credentials."""
from services.analytics.schema_discovery import discover_schema, list_domains


inventory = discover_schema()
tables = inventory["tables"]
print({
    "database": inventory["database"],
    "role": inventory["database_role"],
    "read_only": inventory["transaction_read_only"],
    "approved_schemas": inventory["approved_schemas"],
    "table_count": inventory["table_count"],
    "missing_schemas": inventory["missing_schemas"],
    "views": sum(table["table_type"] == "VIEW" for table in tables),
    "table_comments": sum(bool(table["comment"]) for table in tables),
    "column_comments": sum(bool(column["comment"]) for table in tables for column in table["columns"]),
    "constraint_types": sorted({constraint["type"] for table in tables for constraint in table["constraints"]}),
})
print({"domains": list_domains(), "delivery_table_count": discover_schema(domain="delivery")["table_count"]})
