"""Provision local query permissions and a separate ignored query credential."""
from pathlib import Path
import secrets
import subprocess

from config import ENV_FILE

root = Path(__file__).resolve().parents[1]
command = [
    "docker", "compose", "--env-file", str(ENV_FILE), "exec", "-T", "postgres",
    "psql", "-U", "postgres", "-d", "acuityflow", "-v", "ON_ERROR_STOP=1",
]
subprocess.run(command, input=(root / "docker/postgres/03-query-security.sql").read_text(), text=True, cwd=root, check=True)
password = secrets.token_hex(32)
subprocess.run(command, input=f"ALTER ROLE acuityflow_query PASSWORD '{password}';", text=True, cwd=root, check=True, stdout=subprocess.DEVNULL)
lines = [
    line for line in ENV_FILE.read_text().splitlines()
    if not line.startswith("ANALYTICS_QUERY_DATABASE_URL=")
]
lines.append(f"ANALYTICS_QUERY_DATABASE_URL=postgresql://acuityflow_query:{password}@127.0.0.1:15432/acuityflow")
ENV_FILE.write_text("\n".join(lines) + "\n")
print("Restricted query role configured; credential stored in the ignored chatbot env file.")
