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

## 7. Probar notificaciones push de un resource (`notify_resource_updated`)

Esto prueba el mecanismo completo: el resource `data://estado_saludable`, la tarea de fondo que vigila cambios de estado (`_vigilar_estado_saludable`, arrancada por el `lifespan` del server), y la notificación `notify_resource_updated` llegando a un cliente MCP suscrito — no solo la función de Python aislada.

### Nota sobre la versión del protocolo MCP

La revisión de protocolo que negocia este server (`2026-07-28`) **eliminó el método antiguo `resources/subscribe`**. El mecanismo vigente es un stream que abre el propio cliente con `Client.listen(resource_subscriptions=[...])` (ver `fastmcp/client/client.py`). Si se prueba con un cliente o una guía que todavía use `session.subscribe_resource(uri)`, falla con `MCPDeprecationWarning` y después `MCPError: Method not found` — no es un bug del server, es la API vieja contra un server nuevo.

### 7.1 Por HTTP

Con el server ya corriendo por HTTP (pasos 1 y 2 de arriba), en otra terminal:

```python
# listen_notifications.py
import asyncio
import sys
from fastmcp import Client


async def main(url: str, seconds: float):
    async with Client(url) as client:
        async with client.listen(resource_subscriptions=["data://estado_saludable"]) as subscription:
            print(f"Suscrito (listen stream) a data://estado_saludable. Escuchando {seconds}s...", flush=True)

            async def consume():
                async for event in subscription:
                    print(f">>> EVENTO RECIBIDO: {event}", flush=True)

            task = asyncio.create_task(consume())
            await asyncio.sleep(seconds)
            task.cancel()
        print("Fin de la escucha.", flush=True)


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8008/mcp"
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 30
    asyncio.run(main(url, seconds))
```

```bash
python3 listen_notifications.py http://127.0.0.1:8008/mcp 60
```

Mientras escucha, provocar un cambio de estado real en la base (ver 7.3) y esperar al siguiente ciclo de `_vigilar_estado_saludable` (por defecto cada 10s). Debe imprimirse:

```
>>> EVENTO RECIBIDO: ResourceUpdated(uri='data://estado_saludable')
```

### 7.2 Por stdio (el transporte que usa Claude Desktop)

Importa probarlo también por stdio porque es el transporte real de un cliente MCP como Claude Desktop, y no por HTTP. A diferencia del caso HTTP, acá no hay un server ya corriendo al que conectarse: el propio script lanza el server como subproceso, igual que lo haría un host MCP real. Como un subproceso de stdio no hereda las variables del `.env` automáticamente, hay que cargarlas a mano y pasarlas al `env` del transporte:

```python
# listen_notifications_stdio.py
import asyncio
import os
import sys

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


def load_env(path: str) -> dict[str, str]:
    env = dict(os.environ)
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


async def main(seconds: float):
    env = load_env("../.env")
    transport = StdioTransport(
        command="uv",
        args=["run", "--project", "..", "fastmcp", "run", "server.py"],
        env=env,
        cwd=".",
    )
    async with Client(transport) as client:
        print(f"Conectado por stdio. Protocolo negociado: {client.session.protocol_version}", flush=True)
        async with client.listen(resource_subscriptions=["data://estado_saludable"]) as subscription:
            print(f"Suscrito (listen stream) a data://estado_saludable. Escuchando {seconds}s...", flush=True)

            async def consume():
                async for event in subscription:
                    print(f">>> EVENTO RECIBIDO: {event}", flush=True)

            task = asyncio.create_task(consume())
            await asyncio.sleep(seconds)
            task.cancel()
        print("Fin de la escucha.", flush=True)


if __name__ == "__main__":
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    asyncio.run(main(seconds))
```

```bash
python3 listen_notifications_stdio.py 90
```

Como el `lifespan` arranca `_vigilar_estado_saludable` al conectar, si ya hay una incidencia activa en ese momento se recibe una notificación automática en el primer ciclo, sin necesidad de provocar ningún cambio — eso ya confirma que la notificación llega por stdio.

### 7.3 Simular un cambio de estado

No inventar un nodo de incidencia nuevo: alcanza con tomar una `AFECTA` ya resuelta y anular su `hasta` para que vuelva a contar como activa, y luego restaurar el valor original. Antes de mutar, verificar que el `MATCH` devuelve exactamente una fila.

```python
from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "<password del .env>"))

with driver.session() as session:
    rows = list(session.run(
        "MATCH (i:Incidencia {id: $id})-[r:AFECTA]->(o {nombre: $nombre}) RETURN r.hasta AS hasta",
        id="<id-real>", nombre="<nombre-real>",
    ))
    if len(rows) != 1:
        raise SystemExit(f"Esperaba 1 fila, encontré {len(rows)} — no mutar")
    hasta_original = rows[0]["hasta"]

    # anular hasta (vuelve a estar "activa")
    summary = session.run(
        "MATCH (i:Incidencia {id: $id})-[r:AFECTA]->(o {nombre: $nombre}) SET r.hasta = NULL",
        id="<id-real>", nombre="<nombre-real>",
    ).consume()
    print("Propiedades modificadas:", summary.counters.properties_set)

    # ... esperar la notificación ...

    # restaurar
    session.run(
        "MATCH (i:Incidencia {id: $id})-[r:AFECTA]->(o {nombre: $nombre}) SET r.hasta = $hasta",
        id="<id-real>", nombre="<nombre-real>", hasta=hasta_original,
    ).consume()

driver.close()
```

### 7.4 Advertencia honesta sobre el alcance de esta prueba

Esto confirma que el mecanismo del protocolo funciona de punta a punta con un `fastmcp.Client`, tanto por HTTP como por stdio. **No** confirma que Claude Desktop en particular abra un stream `listen` para este resource — eso no se puede probar desde este entorno porque Claude Desktop no expone ese detalle de implementación.

## 8. Al terminar

```bash
# matar el servidor de pruebas
pkill -f "fastmcp run server.py"
# cortar el port-forward
pkill -f "port-forward -n knowledge-graph svc/neo4j"
```
