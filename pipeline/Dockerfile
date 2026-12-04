# Imagen de los colectores de telemetría + el orquestador que los supervisa.
# Build desde la raíz del repo (necesita pyproject.toml/uv.lock compartidos):
#   docker build -f pipeline/Dockerfile -t aiops-colectores:local .
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen

COPY knowledge-graph/telemetry/ ./knowledge-graph/telemetry/
COPY pipeline/ ./pipeline/

CMD ["uv", "run", "python", "pipeline/orchestrator.py"]
