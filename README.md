# hackathon-2026-panchatantra
BizAcuity Hackathon 2026 - Panchatantra

## Run the backend in Docker

Copy `.env.example` to `.env`, fill in the five password values, and run `docker compose up --build -d --wait`. FastAPI listens on `http://localhost:8000`. Compose starts PostgreSQL 16 with pgvector, applies the Alembic migrations, and starts the API and scheduler. See the [backend deployment instructions](backend/README.md#docker-deployment).

## Product scope and delivery status

- [Product requirements, hackathon scope, workbook mappings, and Rishendra's delivery gates](docs/product-requirements.md)
- [Current backend implementation status and known gaps](docs/backend-progress.md)
- [Local demo walkthrough](docs/demo.md)
- [Native PostgreSQL demo accounts and walkthrough](docs/native-demo.md)
