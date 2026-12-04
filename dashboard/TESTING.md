# Pruebas del dashboard

Proceso usado para probar `app.py` en un navegador real, contra el cluster real.

## 1. Requisitos previos

```bash
kind get clusters
kubectl get pods -n knowledge-graph
```

Si `neo4j-0` no está `Running` (puede pasar si el contenedor de `kind` se acaba de
reiniciar), esperar unos segundos y volver a chequear.

## 2. Port-forward a Neo4j

```bash
kubectl port-forward -n knowledge-graph svc/neo4j 7687:7687
```

Déjalo corriendo en otra terminal.

## 3. Levantar el servidor Flask

Desde `dashboard/`, con las variables del `.env` del proyecto (`pyproject.toml`/`uv.lock`
están en la raíz del repo, por eso `--project ..`):

```bash
cd dashboard
set -a; source ../.env; set +a
uv run --project .. flask --app app:web_app run --port 5050
```

## 4. Abrir cada vista en el navegador

- `http://127.0.0.1:5050/incidencias_activas`
- `http://127.0.0.1:5050/topology?tipo=Deployment&nombre=adservice&namespace=online-boutique`
- Los endpoints `/api/...` se pueden probar aparte con `curl` para ver el JSON crudo
  antes de abrir la vista HTML:
  ```bash
  curl -s http://127.0.0.1:5050/api/incidencias_activas | python3 -m json.tool
  ```

**Nota — `tipo=Pod` vs `tipo=Deployment` en `/topology`**: un nombre como `adservice`
solo existe en el grafo como `Deployment` (y como `Service`); el `Pod` real que gestiona
ese Deployment tiene un nombre distinto, con el sufijo que genera Kubernetes
(p. ej. `adservice-<hash>-<hash>`), así que `tipo=Pod&nombre=adservice` no encuentra
nada y la API responde `404`. Para probar la vista con el nombre "limpio" de un
servicio, usar siempre `tipo=Deployment`; `tipo=Pod` solo sirve con el nombre exacto
de un Pod, que hay que consultar antes (por ejemplo con `estado_recurso` o una
consulta Cypher directa).

## 5. Probar el camino feliz sin esperar una incidencia real

Como normalmente no hay ninguna incidencia activa en el grafo, para ver la vista con
datos hay que simular una temporalmente — igual que se hizo para probar las tools del
MCP. **Importante**: identificar la relación `AFECTA` a tocar por su `desde` exacto,
no solo por `incidencia + nombre` del recurso — una misma incidencia puede tener más
de una relación `AFECTA` hacia el mismo recurso (en fechas distintas), y un `MATCH` que
no incluya `desde` puede tocar más de una sin querer, tanto al poner `hasta = null`
como al restaurarlo después (ver la nota de datos reales más abajo).

```python
from neo4j import GraphDatabase
d = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "<password del .env>"))

with d.session() as s:
    # 1. Elegir una relación resuelta real, guardando su desde y hasta originales
    row = s.run("""
        MATCH (i:Incidencia)-[r:AFECTA]->(o)
        WHERE r.hasta IS NOT NULL
        RETURN i.id AS id, o.nombre AS nombre, r.desde AS desde, r.hasta AS hasta
        LIMIT 1
    """).single()
    print(dict(row))  # guardar id/nombre/desde/hasta antes de tocar nada

    # 2. Ponerla en null, identificándola por desde (no solo incidencia+nombre)
    s.run("""
        MATCH (i:Incidencia {id: $id})-[r:AFECTA]->(o {nombre: $nombre})
        WHERE r.desde = $desde
        SET r.hasta = null
    """, id=row["id"], nombre=row["nombre"], desde=row["desde"])

    # 3. Probar la vista en el navegador

    # 4. Restaurar, otra vez identificando por desde
    s.run("""
        MATCH (i:Incidencia {id: $id})-[r:AFECTA]->(o {nombre: $nombre})
        WHERE r.desde = $desde
        SET r.hasta = $hasta
    """, id=row["id"], nombre=row["nombre"], desde=row["desde"], hasta=row["hasta"])

d.close()
```

## 6. Al terminar

```bash
# matar el servidor Flask de pruebas
pkill -f "flask --app app:web_app"
# cortar el port-forward
pkill -f "port-forward -n knowledge-graph svc/neo4j"
```
