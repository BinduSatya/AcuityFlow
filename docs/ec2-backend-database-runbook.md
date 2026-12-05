# AcuityFlow EC2 backend and PostgreSQL runbook

Verified on **5 December 2026**. This describes the hackathon deployment that was running when checked. Recheck the live-status commands below after any deployment or EC2 change. Do not put passwords, private keys, session tokens, or `.env` file contents into this document.

## Current status

| Item | Verified state |
| --- | --- |
| AWS | Account `945379027186`, Region `ap-southeast-2`, instance `i-0918e29148aaf4ed7` (`AcuityFlow-backend`) in `ap-southeast-2b` |
| Server | Ubuntu 26.04.1 LTS, `t3.micro` (1 GiB class), public IP `16.176.130.42` |
| Docker | Engine 29.10.1; Compose v5.8.1; Docker and Caddy systemd services active |
| PostgreSQL | PostgreSQL 16.16 with pgvector in the separate `acuityflow-db-1` container; healthy |
| Backend | `acuityflow-api-1` healthy; `acuityflow-worker-1` running; latest migration observed: `0011_github_outbound` |
| HTTPS | Caddy 2.11.9; <https://16-176-130-42.sslip.io/ready> returned HTTP 200 |
| Frontend integration | <https://acuity-flow-hdl3.vercel.app/api/v2/ready> returned Vercel HTTP 404; its API rewrite is not live yet |
| Automatic deployment | [PR #11](https://github.com/BinduSatya/AcuityFlow/pull/11) is open. The workflow is configured but will not run on `main` until that PR is merged. |

The server had about 2.4 GiB free on its root filesystem and about 229 MiB available memory during verification. There is no swap. These numbers will change as images, logs, and data grow.

## How the components connect

```mermaid
flowchart LR
    Browser -->|HTTPS| Vercel[Frontend on Vercel]
    Vercel -->|/api/v2 rewrite over HTTPS| Caddy[Caddy on EC2 :443]
    Caddy -->|127.0.0.1:8000| API[FastAPI container]
    API -->|Docker network: db:5432| DB[(PostgreSQL container)]
    Worker[Worker container] -->|Docker network: db:5432| DB
    API -->|S3 API over HTTPS| S3[(Private S3 bucket)]
    Worker -->|S3 API over HTTPS| S3
    DBeaver[DBeaver on laptop] -->|SSH tunnel :22| SSH[Ubuntu on EC2]
    SSH -->|127.0.0.1:5432| DB
```

The frontend uses `/api/v2` on its **own** Vercel origin. The rewrite in [`frontend/vercel.mjs`](../frontend/vercel.mjs) sends those requests to the backend HTTPS origin. This keeps the session and CSRF cookies on the frontend origin. The browser does not connect to PostgreSQL.

## Where everything is installed

| Component | Location / identity |
| --- | --- |
| EC2 login | `ubuntu@16.176.130.42`, SSH port 22 |
| EC2 SSH key on the original laptop | `C:\Users\amarnadh.bellamkonda\Downloads\acuityflow-ec2-key.pem` |
| Application directory on EC2 | `/home/ubuntu/acuityflow` (owned by `ubuntu`) |
| Compose definition on EC2 | `/home/ubuntu/acuityflow/compose.yaml` |
| Backend source and Dockerfile on EC2 | `/home/ubuntu/acuityflow/backend/` and `backend/Dockerfile` |
| Migration files on EC2 | `/home/ubuntu/acuityflow/backend/migrations/` |
| Docker image | `acuityflow-backend:local`, built from Python 3.12 slim and `backend/requirements.lock` |
| PostgreSQL image | `pgvector/pgvector:pg16`, pinned by digest in [`compose.yaml`](../compose.yaml) |
| Reverse proxy | Caddy installed on the Ubuntu host; active config `/etc/caddy/Caddyfile` |
| Caddy config copy | `/home/ubuntu/acuityflow/Caddyfile` |
| PostgreSQL data | Docker volume `acuityflow_postgres`, mounted at `/var/lib/postgresql/data` in the DB container |
| Additional runtime files | Docker volume `acuityflow_files`, mounted at `/app/data/runtime` in API and worker containers |
| Native uploaded/generated files | Private S3 bucket configured through the backend environment; object metadata/authorization lives in PostgreSQL |

The current Docker volume host paths are `/var/lib/docker/volumes/acuityflow_postgres/_data` and `/var/lib/docker/volumes/acuityflow_files/_data`. **Use PostgreSQL tools and Docker volume management to access them; do not edit database files directly.** The EC2 application directory is a deployment copy, not a Git checkout. Running `git pull` there is not the update procedure.

### Ports and public access

| Port | Listener | Access |
| --- | --- | --- |
| 22 | SSH on EC2 | Publicly reachable; the EC2 security group currently allows `0.0.0.0/0` |
| 80 | Caddy on EC2 | Public; redirects HTTP to HTTPS |
| 443 | Caddy on EC2 | Public HTTPS endpoint |
| 8000 | API container published on `127.0.0.1` of EC2 | Only available on the EC2 host; Caddy proxies to it |
| 5432 | PostgreSQL container published on `127.0.0.1` of EC2 | Only available on the EC2 host; DBeaver uses SSH tunneling |

PostgreSQL is also reachable from the API and worker containers as Docker hostname `db` on port 5432. Ports 5432 and 8000 are not open in the EC2 security group. The existing root EBS volume is 8 GiB, unencrypted, and set to delete on instance termination; the Docker volumes reside on that disk.

## Environment files and credentials

| File / setting | Purpose |
| --- | --- |
| `/home/ubuntu/acuityflow/.env` | Four generated PostgreSQL passwords plus production flags. File mode `0600`, owner `ubuntu`. |
| `/home/ubuntu/acuityflow/backend/.env` | Existing backend settings, including S3/AWS and optional GitHub settings. File mode `0600`, owner `ubuntu`. |
| Repository root [`.env`](../.env) on the original laptop | Local copy of the generated Compose passwords and production flags. Git ignored. |
| Repository `backend/.env` on the original laptop | Source of the backend environment used for this EC2 deployment. Git ignored. |
| `frontend/.env` on the laptop | Local Vite development settings; it is not the deployed Vercel project's environment. |
| Vercel project environment | Set `ACUITY_API_ORIGIN=https://16-176-130-42.sslip.io` in the **frontend** Vercel project, then redeploy. |
| GitHub Actions settings | Repository variable `EC2_HOST`; secrets `EC2_SSH_PRIVATE_KEY` and `EC2_SSH_KNOWN_HOSTS`. The Actions private key is separate from the laptop EC2 key. |

Compose is always invoked here with **both** environment files, in this order:

```bash
sudo docker compose --env-file backend/.env --env-file .env ...
```

The later root `.env` overrides duplicate keys from `backend/.env`. At verification, the effective root flags were `APP_ENV=production`, `LEGACY_API_ENABLED=false`, `COOKIE_SECURE=true`, `CLOCK_MODE=realtime`, `S3_ENABLED=true`, and `FRONTEND_ORIGIN=https://acuity-flow-hdl3.vercel.app`. The four database password variable names are `ACUITY_POSTGRES_PASSWORD`, `ACUITY_MIGRATE_PASSWORD`, `ACUITY_API_PASSWORD`, and `ACUITY_WORKER_PASSWORD`. Do not copy their values into tickets or documentation.

Only variables referenced in [`compose.yaml`](../compose.yaml) are passed into the containers. `backend/.env` remains on the EC2 host; it is not mounted into the image. Adding a variable to `backend/.env` alone will not make it available inside the API or worker unless Compose passes it through. The current Compose mapping passes the selected S3/AWS and GitHub settings shown there. The application receives `DATABASE_URL=postgresql://` plus PostgreSQL connection variables (`PGHOST`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`) from Compose.

The instance has **no EC2 IAM instance profile**. Current S3 access is supplied through AWS credentials in `backend/.env`; a bucket access check from the API container returned HTTP 200. `S3_PROFILE` in that file is not a substitute for container credentials. If you update either environment file on EC2, rerun Compose so affected containers receive the new values. Editing a PostgreSQL password variable after the DB volume has already initialized does **not** change the matching database role password; rotate the role in PostgreSQL as well.

The application Admin login (`admin@example.test`) is separate from the PostgreSQL `acuity_admin` login. Its password is stored as a hash in PostgreSQL. `DEMO_PASSWORD` in an environment file does not automatically reset an existing Admin account.

## Services, database schema, and startup order

[`compose.yaml`](../compose.yaml) defines four services:

1. `db`: PostgreSQL with pgvector. On a **new, empty** `acuityflow_postgres` volume, [`backend/deploy/init-postgres.sh`](../backend/deploy/init-postgres.sh) creates dedicated migration, API, and worker login roles and installs `vector`, `pgcrypto`, and `btree_gist` extensions. Initialization scripts do not rerun for an existing volume.
2. `migrate`: waits for a healthy DB, then runs `alembic upgrade head` using `acuity_migrate`. It exits successfully when done; an `Exited (0)` status is expected.
3. `api`: FastAPI/Uvicorn, using `acuity_api`. Its health check calls `/ready`; it starts after migrations succeed.
4. `worker`: durable scheduled/background jobs, using `acuity_worker`. It starts after the API is healthy.

The database is named `acuityflow`. The initial DDL is [`backend/migrations/versions/0001_mvp.sql`](../backend/migrations/versions/0001_mvp.sql), with later changes in Python Alembic migrations. The business schemas are `people`, `work`, `integration`, `review`, `intelligence`, and `ops`. At verification, `alembic_version` contained `0011_github_outbound`; `vector`, `pgcrypto`, and `btree_gist` were installed. `acuity_admin` is the PostgreSQL administration login created by the image; use it for maintenance and DBeaver. Do not use it as the API or worker login.

## Use the backend application

- Public API health: <https://16-176-130-42.sslip.io/ready>
- Native API prefix: <https://16-176-130-42.sslip.io/api/v2>
- FastAPI OpenAPI UI: <https://16-176-130-42.sslip.io/docs>
- Frontend: <https://acuity-flow-hdl3.vercel.app>

The backend accepts the exact frontend origin set in `FRONTEND_ORIGIN`. Native browser sign-in sets secure session and CSRF cookies; authenticated writes send the CSRF cookie value in `X-CSRF-Token`. A direct login to the backend HTTPS origin was verified with secure cookies and the Vercel origin. The Vercel rewrite itself still returned 404 during verification, so the browser flow through Vercel remains to be completed. See the frontend [deployment instructions](../frontend/README.md).

Caddy serves `16-176-130-42.sslip.io` with an automatically managed trusted TLS certificate and proxies to `127.0.0.1:8000`. The free `sslip.io` hostname embeds the EC2 public IP. If that IP changes, update the Caddy hostname, GitHub `EC2_HOST` variable, and Vercel `ACUITY_API_ORIGIN`, then reload Caddy and redeploy Vercel.

## Connect to EC2 and inspect the stack

From the original Windows laptop:

```powershell
ssh -i C:\Users\amarnadh.bellamkonda\Downloads\acuityflow-ec2-key.pem ubuntu@16.176.130.42
```

On EC2, run commands from the deployment directory:

```bash
cd /home/ubuntu/acuityflow
sudo docker compose --env-file backend/.env --env-file .env ps -a
sudo docker compose --env-file backend/.env --env-file .env logs --no-color --tail 100 api
sudo docker compose --env-file backend/.env --env-file .env logs --no-color --tail 100 worker
sudo docker compose --env-file backend/.env --env-file .env logs --no-color --tail 100 db
curl -fsS http://127.0.0.1:8000/ready
sudo systemctl status caddy --no-pager
```

To inspect the database and migration state:

```bash
sudo docker compose --env-file backend/.env --env-file .env exec db \
  psql -U acuity_admin -d acuityflow
# Inside psql: \dn lists schemas; \dt people.* lists tables; \q exits.

sudo docker compose --env-file backend/.env --env-file .env run --rm --no-deps migrate \
  alembic current
```

The first Admin on a **fresh** database can be created with [`scripts.bootstrap_admin`](../backend/scripts/bootstrap_admin.py). It prompts for a password and refuses to create another first Admin once one exists:

```bash
sudo docker compose --env-file backend/.env --env-file .env run --rm --no-deps migrate \
  python -m scripts.bootstrap_admin --email admin@example.test \
  --employee-no ADMIN-001 --name Admin --operator EC2-deployment
```

## Connect DBeaver from Windows

Create a **PostgreSQL** connection with manual settings:

| DBeaver Main field | Value |
| --- | --- |
| Host | `127.0.0.1` |
| Port | `5432` |
| Database | `acuityflow` |
| Username | `acuity_admin` |
| Password | Value of `ACUITY_POSTGRES_PASSWORD` in the repository root `.env` on the original laptop |

Enable DBeaver's **SSH tunnel** (sometimes under Network → SSH):

| SSH field | Value |
| --- | --- |
| Host | `16.176.130.42` |
| Port | `22` |
| User | `ubuntu` |
| Authentication | Public Key |
| Private key file | `C:\Users\amarnadh.bellamkonda\Downloads\acuityflow-ec2-key.pem` |

Test the SSH tunnel, then test the database connection. DBeaver needs the **private** `.pem` file; it does not ask you to provide a separate public-key file. This SSH tunnel reaches EC2's loopback-only PostgreSQL port. Do not use the application Admin password as the database password.

## Deploy code updates

The intended automatic path is [`.github/workflows/deploy-backend.yml`](../.github/workflows/deploy-backend.yml). At verification, [PR #11](https://github.com/BinduSatya/AcuityFlow/pull/11) had **not** been merged, so pushes to `main` did not yet run it. After merging:

1. Every push to `main` (including a merge commit) starts **Deploy backend to EC2** in GitHub Actions; it also supports manual `workflow_dispatch`.
2. The job checks out that pushed commit, uses the repository's dedicated SSH key and pinned host key, and copies `backend/` plus `compose.yaml` to `/home/ubuntu/acuityflow` with `rsync`.
3. `rsync --delete` removes backend files deleted from the repository. It excludes the server's `backend/.env`, local runtime data, virtual environments, test caches, tests, and Python bytecode. It does not delete the root `.env` or the Caddy configuration.
4. [`backend/deploy/deploy-ec2.sh`](../backend/deploy/deploy-ec2.sh) validates Compose, runs `up --build -d --wait`, applies migrations, waits for healthy services, checks `/ready`, and prints container status. It does **not** run `down -v` or delete database volumes.

The GitHub repository is <https://github.com/BinduSatya/AcuityFlow>. The workflow needs the repository variable `EC2_HOST` and secrets `EC2_SSH_PRIVATE_KEY` and `EC2_SSH_KNOWN_HOSTS`; these were configured and checked. The Actions SSH public key is authorized in `/home/ubuntu/.ssh/authorized_keys` on EC2. The private key exists in GitHub Actions secrets, not in the repository. Only code committed to `main` is deployed; local uncommitted work is not copied by GitHub Actions.

To rebuild/restart the **code already present on EC2** manually:

```bash
cd /home/ubuntu/acuityflow
bash backend/deploy/deploy-ec2.sh
```

Running this script alone does not fetch new GitHub commits. After a successful run, check <https://16-176-130-42.sslip.io/ready> and the GitHub Actions run log. The frontend is deployed separately on Vercel; a backend push does not redeploy the frontend. Changing the Vercel environment variable also requires a Vercel redeploy.

## Data persistence and backups

- `acuityflow_postgres` contains the database. It survives container recreation and `docker compose down` **without** `-v`. `docker compose down -v` deletes Compose volumes, including PostgreSQL data.
- `acuityflow_files` contains local runtime files for the API and worker. Native file routes use the private S3 bucket when S3 is enabled; those S3 objects are **not** included in a PostgreSQL dump.
- The Docker volumes are on the root EBS disk. Because that disk is set to delete on instance termination, Docker volume persistence does not replace an off-instance backup.
- No scheduled database backup or restore test was verified as configured. Set one up before treating this as durable storage.

Example of a **manual** PostgreSQL logical backup on EC2:

```bash
cd /home/ubuntu/acuityflow
mkdir -p /home/ubuntu/acuityflow-backups
sudo docker compose --env-file backend/.env --env-file .env exec -T db \
  pg_dump -U acuity_admin -d acuityflow -Fc \
  > "/home/ubuntu/acuityflow-backups/acuityflow-$(date +%F).dump"
```

Copy backups off EC2 and test a restore into a **separate** database before relying on them. Back up the S3 bucket separately if native files matter. A database dump, EBS snapshot, and S3 object backup cover different data. Do not edit `/var/lib/docker/volumes/...` database files by hand.

## Common checks and problems

| Symptom | Check / action |
| --- | --- |
| Public HTTPS fails | Confirm EC2 IP, `sslip.io` DNS resolution, security-group ports 80/443, `sudo systemctl status caddy`, and `/etc/caddy/Caddyfile`. |
| `/ready` fails on EC2 | Run Compose `ps -a` and `logs --tail 100 api db migrate`; migration must exit 0 before API starts. |
| SSM deployment reports an IPC timeout | Check `/var/log/amazon/ssm/amazon-ssm-agent.log` for the command ID, then check `df -h /` and `sudo docker system df`. On 5 December 2026, command `bd5be4ba-9ae2-4032-841b-b4876a680f97` failed because the root filesystem was full and the SSM worker could not write its result. Removing unused Docker build cache and images restored space without touching containers or database volumes. |
| GitHub `/api/v2/auth/github/start` returns `GitHub credential encryption is not configured` | Confirm `GITHUB_TOKEN_ENCRYPTION_KEY` is a valid Fernet key in EC2 `backend/.env`, confirm `compose.yaml` passes it to the API, then recreate the API container using both environment files. Also pass `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, and the `/api/v2/auth/github/callback` URL. Keep the existing encryption key if users have already linked GitHub accounts. |
| Vercel `/api/v2/ready` returns 404 | Set `ACUITY_API_ORIGIN=https://16-176-130-42.sslip.io` in the **Vercel frontend project** and redeploy; confirm the deployed frontend includes `frontend/vercel.mjs`. |
| DBeaver tunnel fails | Confirm the EC2 IP, SSH user `ubuntu`, key `acuityflow-ec2-key.pem`, and port 22. The GitHub Actions deploy key is not the DBeaver key. |
| DBeaver says authentication failed | Use PostgreSQL user `acuity_admin` and `ACUITY_POSTGRES_PASSWORD` from the root `.env`, not `admin@example.test` or `DEMO_PASSWORD`. |
| New environment value has no effect | Confirm that Compose passes the key to the relevant container, then recreate/restart that service. The host's `backend/.env` is not read directly inside the image. |
| PostgreSQL role password fails after `.env` edit | The DB initialization script only runs for an empty volume. Update the PostgreSQL role password to match; do not delete the volume just to reinitialize it. |
| Disk or memory pressure | Run `df -h /`, `free -h`, `sudo docker system df`, and Compose logs. The current instance is small; capacity may need to be increased if builds or DB growth exhaust it. |
| Workflow cannot SSH after IP change | Update GitHub `EC2_HOST`, the pinned `EC2_SSH_KNOWN_HOSTS` entry, the `sslip.io` hostname in Caddy, and the Vercel API origin. |

## Source files

- [`compose.yaml`](../compose.yaml): service topology, ports, volumes, env pass-through, and startup order.
- [`backend/Dockerfile`](../backend/Dockerfile): API and worker image build.
- [`backend/deploy/init-postgres.sh`](../backend/deploy/init-postgres.sh): first-time DB roles and extensions.
- [`backend/migrations/`](../backend/migrations/): Alembic schema history.
- [`.github/workflows/deploy-backend.yml`](../.github/workflows/deploy-backend.yml) and [`backend/deploy/deploy-ec2.sh`](../backend/deploy/deploy-ec2.sh): automatic EC2 deployment.
- [`frontend/vercel.mjs`](../frontend/vercel.mjs): Vercel rewrite to the public backend HTTPS origin.
- [`backend/README.md`](../backend/README.md): application setup and native API details.
