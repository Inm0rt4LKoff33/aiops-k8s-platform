# Imagen del servidor MCP.
# Build desde la raíz del repo (necesita pyproject.toml/uv.lock compartidos):
#   docker build -f mcp-server/Dockerfile -t aiops-mcp-server:local .
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen

COPY mcp-server/ ./mcp-server/

EXPOSE 8008

# --host 0.0.0.0 es obligatorio: por defecto fastmcp solo escucha en 127.0.0.1,
# que dentro de un contenedor lo deja inalcanzable desde cualquier Service.
CMD ["uv", "run", "fastmcp", "run", "mcp-server/server.py", "--transport", "http", "--host", "0.0.0.0", "--port", "8008"]
