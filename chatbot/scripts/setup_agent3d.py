"""Provision local query permissions and a separate ignored query credential."""
from pathlib import Path
import secrets
import subprocess

root = Path(__file__).resolve().parents[1]
command = ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "acuityflow", "-v", "ON_ERROR_STOP=1"]
subprocess.run(command, input=(root / "docker/postgres/03-query-security.sql").read_text(), text=True, cwd=root, check=True)
password = secrets.token_hex(32)
subprocess.run(command, input=f"ALTER ROLE acuityflow_query PASSWORD '{password}';", text=True, cwd=root, check=True, stdout=subprocess.DEVNULL)
path = root / ".env"
lines = [line for line in path.read_text().splitlines() if not line.startswith("ANALYTICS_QUERY_DATABASE_URL=")]
lines.append(f"ANALYTICS_QUERY_DATABASE_URL=postgresql://acuityflow_query:{password}@127.0.0.1:15432/acuityflow")
path.write_text("\n".join(lines) + "\n")
print("Restricted query role configured; credential stored only in ignored .env.")
