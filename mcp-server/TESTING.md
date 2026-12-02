# Pruebas del servidor MCP

Proceso usado para probar `server.py` contra el cluster real, con el protocolo MCP completo (no solo llamando las funciones de Python directamente).

## Por qué HTTP y no stdio para probar

El transporte `stdio` (el que usan los clientes MCP reales como Claude Desktop) **no hereda las variables de entorno del shell** que lo lanza — es un default de seguridad del propio protocolo. Por eso MCP Inspector sobre stdio falla con errores de autenticación si solo exportaste las variables en tu terminal. Para pruebas rápidas desde terminal es más simple levantar el servidor con transporte HTTP en el mismo shell donde ya están las variables, y pegarle con `fastmcp call`. Para un cliente MCP real, la forma correcta es declarar las variables en `fastmcp.json` (`deployment.env`, ver ese archivo), no depender de que el cliente herede el entorno.

## 0. Requisitos previos

```bash
kind get clusters
kubectl get pods -n knowledge-graph
```

Si el pod `neo4j-0` no está `Running` (puede pasar si el contenedor de kind se acaba de levantar), esperar unos segundos y volver a chequear — kubelet tarda en reconciliar.

## 1. Port-forward a Neo4j

```bash
kubectl port-forward -n knowledge-graph svc/neo4j 7687:7687
```

Déjalo corriendo en background o en otra terminal.

## 2. Levantar el servidor MCP por HTTP

Desde `mcp-server/`, con las variables del `.env` del proyecto cargadas en el shell:

```bash
cd mcp-server
set -a; source ../.env; set +a
fastmcp run server.py --transport http --port 8008
```

## 3. Llamar a una tool

```bash
fastmcp call http://127.0.0.1:8008/mcp <nombre_tool> clave=valor --json
```

Ejemplos:

```bash
fastmcp call http://127.0.0.1:8008/mcp obtener_estado_recurso tipo=Deployment nombre=emailservice namespace=online-boutique --json

fastmcp call http://127.0.0.1:8008/mcp incidencias_activas --json
fastmcp call http://127.0.0.1:8008/mcp incidencias_activas namespace=online-boutique tipo_recurso=Pod --json

fastmcp call http://127.0.0.1:8008/mcp causa_probable incidencia_id=<id-real> --json
```

Para inspeccionar solo el resultado (sin el envoltorio de la respuesta MCP):

```bash
fastmcp call http://127.0.0.1:8008/mcp <tool> ... --json | python3 -c "import sys,json; print(json.dumps(json.load(sys.stdin)['structured_content'], indent=2, ensure_ascii=False))"
```

## 4. Encontrar datos reales para cada rama

Antes de probar hay que tener IDs/nombres reales de la base — no inventarlos. Un script corto con el driver de Neo4j alcanza, por ejemplo para `causa_probable`:

```python
from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "<password del .env>"))

with driver.session() as session:
    print("--- incidencia CON CAUSADA_POR ---")
    for row in session.run(
        "MATCH (i:Incidencia)-[c:CAUSADA_POR]->(e:Experimento) RETURN i.id AS id, c.estado AS estado, e.nombre AS exp LIMIT 5"
    ):
        print(dict(row))

    print("--- incidencia SIN CAUSADA_POR ---")
    for row in session.run(
        "MATCH (i:Incidencia) WHERE NOT EXISTS { (i)-[:CAUSADA_POR]->() } RETURN i.id AS id LIMIT 3"
    ):
        print(dict(row))

driver.close()
```

El mismo patrón sirve para cualquier tool nueva: antes de escribir el contrato o de probar, inspeccionar el esquema real con una consulta corta en vez de asumir cómo están los datos.

## 5. Casos a cubrir por tool

Para cada tool, probar al menos:
- El camino feliz con datos reales.
- El caso "vacío" (si el contrato dice que vacío es válido, como en `incidencias_activas`) vs. el caso "no encontrado" (si debe lanzar `ToolError`, como en `obtener_estado_recurso` y `causa_probable`).
- Cada filtro opcional por separado y combinado.
- Un caso límite de los datos reales si existe (p. ej. una incidencia con más de una correlación en `causa_probable`, que fue justamente el caso que destapó el bug del `collect()` combinado).

## 6. Al terminar

```bash
# matar el servidor de pruebas
pkill -f "fastmcp run server.py"
# cortar el port-forward
pkill -f "port-forward -n knowledge-graph svc/neo4j"
```
