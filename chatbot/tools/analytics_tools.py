"""Six Strands tools; identity is captured from a trusted backend session."""
import json
from strands import tool
from services.analytics.catalog_service import search_catalog, catalog_relationships, catalog_metric
from services.analytics.schema_cache import inspect_table
from services.analytics.sql_validator import validate_sql as check_sql
from services.analytics.query_executor import execute_readonly_query as run_sql


def build_analytics_tools(*, actor_id: str, organisation_id: str, evidence: list | None = None):
    calls = 0
    def output(call, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls > 12:
            return json.dumps({"error": "Tool budget exhausted; ask the user to narrow the request."})
        try:
            result = call(*args, **kwargs)
            if call is run_sql and evidence is not None:
                evidence.append({"id": f"query-{len(evidence)+1}", "sql": args[0], **result})
            return json.dumps(result, default=str)
        except (ValueError, RuntimeError) as exc:
            return json.dumps({"error": str(exc)[:250], "hint": "Revise the SQL within the approved subset or explain the limitation."})

    @tool
    def search_data_catalog(query: str) -> str:
        """Find relevant business domains and tables for a question."""
        return output(search_catalog, query)

    @tool
    def inspect_table_schema(table: str) -> str:
        """Inspect cached PostgreSQL metadata for a schema-qualified approved table."""
        return output(inspect_table, table)

    @tool
    def get_table_relationships(table: str) -> str:
        """Find cataloged relationship cardinality and joins for a qualified table."""
        return output(catalog_relationships, table)

    @tool
    def get_metric_definition(metric_id: str) -> str:
        """Get calculation rules, including explicit unavailable metric definitions."""
        return output(catalog_metric, metric_id)

    @tool
    def validate_sql(sql: str) -> str:
        """Validate a single PostgreSQL SELECT against the approved query subset."""
        return output(check_sql, sql)

    @tool
    def execute_readonly_query(sql: str) -> str:
        """Revalidate and execute a bounded SELECT in the server-authorized user scope."""
        return output(run_sql, sql, actor_id=actor_id, organisation_id=organisation_id)

    return [search_data_catalog, inspect_table_schema, get_table_relationships,
            get_metric_definition, validate_sql, execute_readonly_query]
