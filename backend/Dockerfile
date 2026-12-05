FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.lock .
RUN apt-get update \
    && apt-get install --no-install-recommends -y libraqm0 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.lock \
    && groupadd --gid 10001 acuity \
    && useradd --uid 10001 --gid acuity --no-create-home acuity \
    && install -d -o acuity -g acuity /app/data/runtime

COPY app app
COPY scripts scripts
COPY data/seed data/seed
COPY alembic.ini .
COPY migrations migrations

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
