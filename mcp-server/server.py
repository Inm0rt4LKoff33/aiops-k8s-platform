import asyncio
import os
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.lifespan import lifespan

from neo4j import GraphDatabase, RoutingControl
from neo4j.exceptions import ClientError, ServiceUnavailable
from pydantic import BaseModel, Field

@lifespan
async def vigilancia_lifespan(server):
    task = asyncio.create_task(_vigilar_estado_saludable())
    yield {}
    task.cancel()

mcp = FastMCP(name="Incidents Infra Observer", lifespan=vigilancia_lifespan)

driver = GraphDatabase.driver(
  os.environ.get("NEO4J_URI"), 
  auth=(os.environ.get("NEO4J_USER"), os.environ.get("NEO4J_PASSWORD"))
)
DATABASE = os.environ.get("NEO4J_DATABASE", "neo4j")

MAX_ROWS = 100 # Máximo de filas a devolver en las consultas Cypher de lectura

class EstadoRecurso(BaseModel):
    tipo: str
    nombre: str
    namespace: str
    eliminado_en: str | None
    propiedades: dict[str, Any]

class IncidenciaActiva(BaseModel):
    incidencia_id: str
    titulo: str
    severidad: str
    sintoma: str | None
    alertname: str
    desde: str
    tipo: str
    nombre: str
    namespace: str

class EstadoSaludable(BaseModel):
    num_incidencias_activas: int
    severidad_maxima: str | None  # "SEV1" | "SEV3" | "SEV4" | None si no hay ninguna activa
    incidencias: list[IncidenciaActiva]

class SintomaAfectado(BaseModel):
    alertname: str
    sintoma: str | None
    desde: str
    hasta: str | None
    tipo: str
    nombre: str
    namespace: str

class ExperimentoCorrelacionado(BaseModel):
    nombre: str
    kind: str
    accion: str
    namespace: str
    estado_correlacion: str
    iniciado_en: str

class CausaProbable(BaseModel):
    incidencia_id: str
    experimentos: list[ExperimentoCorrelacionado]
    sintomas: list[SintomaAfectado]

class RecursoImpactado(BaseModel):
    tipo: str
    nombre: str
    namespace: str

class RadioImpacto(BaseModel):
    tipo: str | None
    nombre: str
    namespace: str
    recursos_impactados: list[RecursoImpactado]

class GraphSchema(BaseModel):
    labels: list[str]
    tipos_relacion: list[str]

def _read(query: str, **params: Any) -> list[dict[str, Any]]:
    try:
        records = driver.execute_query(query, params, database_=DATABASE, routing_=RoutingControl.READ).records
    except ServiceUnavailable:
        raise ToolError("No se pudo conectar con Neo4j. ¿Está levantado el contenedor y es correcta NEO4J_URI?")
    except ClientError as e:
        raise ToolError(f"Consulta rechazada por Neo4j: {e.message}")
    return [record.data() for record in records]

def _coerce(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _coerce(val) for k, val in v.items()}

    elif isinstance(v, list):
        return [_coerce(item) for item in v]
    
    elif isinstance(v, (str, int, float, bool, type(None))):
        return v
    
    else:
        return str(v)

@mcp.tool(title="Obtener estado de un recurso", description="Devuelve el estado de un recurso en la base de datos de Neo4j.")
def obtener_estado_recurso(
    tipo: Annotated[Literal["Deployment", "Service", "Ingress", "Pod", "ConfigMap"], Field(title="Tipo de recurso", description="El tipo de recurso (Deployment, Service, etc.)")],
    nombre: Annotated[str, Field(title="Nombre del recurso", description="El nombre del recurso")],
    namespace: Annotated[str, Field(title="Namespace", description="El namespace del recurso")],
    incluir_eliminados: Annotated[bool, Field(description="Si es true, incluye recursos ya eliminados del clúster (eliminado_en no nulo).")] = False,
) -> EstadoRecurso:
        
    query = f"""
        MATCH (r:{tipo} {{nombre: $nombre, namespace: $namespace}})
        {"WHERE r.eliminado_en IS NULL" if not incluir_eliminados else ""}
        RETURN r.nombre AS nombre, r.namespace AS namespace, r.eliminado_en AS eliminado_en, properties(r) AS propiedades
    """
    
    results = _read(query, nombre=nombre, namespace=namespace)

    if not results:
      raise ToolError(f"No se encontró el recurso {tipo} {nombre} en el namespace {namespace}.")

    parse_results = _coerce(results[0])
    parse_results["propiedades"] = _coerce(parse_results["propiedades"])

    return EstadoRecurso(tipo=tipo, **parse_results)

@mcp.tool(title="Obtener incidencias activas", description="Devuelve las incidencias activas en la base de datos de Neo4j.")
def incidencias_activas(
    namespace: Annotated[str | None, Field(title="Namespace", description="El namespace del que se quieren obtener las incidencias activas")] = None,
    tipo_recurso: Annotated[Literal["Deployment", "Service", "Ingress", "Pod", "ConfigMap"] | None, Field(title="Tipo de recurso", description="El tipo de recurso (Deployment, Service, etc.)")] = None,
) -> list[IncidenciaActiva]:
    query = f"""
        MATCH (i:Incidencia)-[r:AFECTA]->(o)
        WHERE r.hasta IS NULL
        {"AND o.namespace = $namespace" if namespace else ""}
        {"AND $tipo_recurso IN labels(o)" if tipo_recurso else ""}
        
        RETURN i.id AS incidencia_id, i.titulo AS titulo, i.severidad AS severidad, 
               r.sintoma AS sintoma, r.alertname AS alertname, r.desde AS desde, 
               labels(o)[0] AS tipo, o.nombre AS nombre, o.namespace AS namespace
    """
    results = _read(query, namespace=namespace, tipo_recurso=tipo_recurso)

    if not results:
        return []
    
    parse_results = [_coerce(result) for result in results]

    return [IncidenciaActiva(**r) for r in parse_results]

@mcp.tool(title="Obtener causa probable de una incidencia", description="Devuelve la causa probable de una incidencia en la base de datos de Neo4j.")
def causa_probable(incidencia_id: str) -> CausaProbable:
    query = """
        MATCH (i:Incidencia {id: $incidencia_id})-[r:AFECTA]->(o)
        WITH i, collect({alertname: r.alertname, sintoma: r.sintoma, desde: r.desde, hasta: r.hasta, tipo: labels(o)[0], nombre: o.nombre, namespace: o.namespace}) AS sintomas
            OPTIONAL MATCH (i)-[c:CAUSADA_POR]->(e:Experimento)
        WITH i, sintomas, c, e
            ORDER BY e.iniciado_en DESC
        RETURN i.id AS incidencia_id, sintomas,
        [x IN collect({nombre: e.nombre, kind: e.kind, accion: e.accion, namespace: e.namespace, estado_correlacion: c.estado, iniciado_en: e.iniciado_en}) WHERE x.nombre IS NOT NULL] AS experimentos
    """

    results = _read(query, incidencia_id=incidencia_id)

    if not results:
        raise ToolError(f"No se encontró la incidencia {incidencia_id}.")

    parse_results = _coerce(results[0])
    parse_results["sintomas"] = [_coerce(sintoma) for sintoma in parse_results["sintomas"]]
    parse_results["experimentos"] = [_coerce(experimento) for experimento in parse_results["experimentos"]]
    return CausaProbable(**parse_results)

@mcp.tool(title="Obtener radio de impacto de un recurso", description="Devuelve los recursos que, según la topología del grafo, se verían impactados si el recurso dado fallara.")
def radio_impacto(
    tipo: Annotated[Literal["Pod", "Deployment"], Field(title="Tipo de recurso", description="El tipo de recurso de origen (Pod o Deployment)")],
    nombre: Annotated[str, Field(title="Nombre del recurso", description="El nombre del recurso de origen")],
    namespace: Annotated[str, Field(title="Namespace", description="El namespace del recurso de origen")],
) -> RadioImpacto:

    if tipo == "Pod":
        query_clause = """
        MATCH (p:Pod {nombre: $nombre, namespace: $namespace})
        """
        variable="p"
    elif tipo == "Deployment":
        query_clause = """
        MATCH (d:Deployment {nombre: $nombre, namespace: $namespace})
        OPTIONAL MATCH (d)-[:GESTIONA]->(p:Pod)
        """
        variable="d"
    else:
        raise ToolError(f"Tipo de recurso no válido: {tipo}")


    query = f"""
        {query_clause}
        OPTIONAL MATCH (p)<-[:SELECCIONA]-(s:Service)
        OPTIONAL MATCH (s)<-[:ENRUTA_A]-(g:Ingress)
        OPTIONAL MATCH (s)<-[:DEPENDE_DE {{critica: true}}]-(dep:Deployment)
        RETURN {variable}.nombre AS nombre, {variable}.namespace AS namespace, 
            [x IN collect(DISTINCT {{tipo: 'Service', nombre: s.nombre, namespace: s.namespace}}) +
                  collect(DISTINCT {{tipo: 'Ingress', nombre: g.nombre, namespace: g.namespace}}) +
                  collect(DISTINCT {{tipo: 'Deployment', nombre: dep.nombre, namespace: dep.namespace}})
            WHERE x.nombre IS NOT NULL] AS recursos_impactados"""

    results = _read(query, nombre=nombre, namespace=namespace)

    if not results:
        raise ToolError(f"No se encontró el recurso {tipo} {nombre} en el namespace {namespace}.")

    if not results[0]["recursos_impactados"]:
        return RadioImpacto(tipo=tipo, nombre=nombre, namespace=namespace, recursos_impactados=[])
      
    parse_results = _coerce(results[0])
    parse_results["recursos_impactados"] = [_coerce(recurso) for recurso in parse_results["recursos_impactados"]]
    return RadioImpacto(tipo=tipo, **parse_results)

@mcp.tool(title="Obtener esquema del grafo", description="Devuelve las etiquetas de nodo y los tipos de relación existentes en el grafo de conocimiento.")
def get_graph_schema() -> GraphSchema:
    query = """
        CALL db.labels() YIELD label
        WITH collect(label) AS labels
        CALL db.relationshipTypes() YIELD relationshipType
        RETURN labels, collect(relationshipType) AS tipos_relacion
"""
    results = _read(query)

    parse_results = _coerce(results[0])
    return GraphSchema(**parse_results)

@mcp.tool(title="Ejecutar consulta Cypher de solo lectura", description="Ejecuta una consulta Cypher de solo lectura arbitraria contra el grafo. Debe incluir su propio LIMIT; el resultado además se trunca a 100 filas como salvaguarda.")
def run_cypher_read(
    query: Annotated[str, Field(title="Consulta Cypher", description="Consulta Cypher de solo lectura. Puede referenciar parámetros con $nombre.")],
    params: Annotated[dict[str, Any] | None, Field(title="Parámetros", description="Parámetros de la consulta, si la usa.")] = None,
) -> list[dict[str, Any]]:
   
    results = _read(query, **(params or {}))
    parse_results = _coerce(results[:MAX_ROWS])  # Truncar a MAX_ROWS como salvaguarda
    return parse_results

@mcp.resource(
    uri="data://estado_saludable",
    name="Estado saludable de la infraestructura",
    description="Resumen agregado: número de incidencias activas, severidad máxima, y el detalle de cada una.",
    mime_type="application/json",
)
def estado_saludable() -> dict[str, Any]:
    query = f"""
            MATCH (i:Incidencia)-[r:AFECTA]->(o)
            WHERE r.hasta IS NULL
            RETURN i.id AS incidencia_id, i.titulo AS titulo, i.severidad AS severidad, 
                   r.sintoma AS sintoma, r.alertname AS alertname, r.desde AS desde, 
                   labels(o)[0] AS tipo, o.nombre AS nombre, o.namespace AS namespace
        """
    results = _read(query)
    if not results:
        return EstadoSaludable(num_incidencias_activas=0, severidad_maxima=None, incidencias=[]).model_dump()
    
    parse_results = [_coerce(result) for result in results]

    incidencias_activas = [IncidenciaActiva(**r) for r in parse_results]
    severidades = [inc.severidad for inc in incidencias_activas]

    severidad_maxima = None
    if severidades:
        severidad_maxima = max(severidades, key=lambda x: ("SEV4", "SEV3", "SEV1").index(x))

    return EstadoSaludable(num_incidencias_activas=len(incidencias_activas), 
                           severidad_maxima=severidad_maxima, 
                           incidencias=incidencias_activas).model_dump()


# --- 3. Vigilancia en segundo plano + notificación push ------
# ADVERTENCIA (ver investigación previa): la documentación de FastMCP dice que
# mcp.notify_resource_updated(uri) solo llega a clientes con un "listen stream"
# abierto — asociado al protocolo MCP más nuevo y, probablemente, al transporte
# streamable-http. Con stdio (que es como Claude Desktop se conecta hoy) NO está
# confirmado que la notificación llegue. Esto hay que probarlo en vivo una vez
# escrito; si no llega, es un hallazgo real y honesto que documentar en el TFM,
# no un bug a perseguir indefinidamente.
#
# TODO (tú decides, verifica en https://gofastmcp.com/servers/context y
# https://gofastmcp.com/servers/resources cuál es el hook correcto): FastMCP se
# lanza aquí vía `fastmcp run` + fastmcp.json, sin un mcp.run() explícito en este
# archivo, así que no hay un punto obvio de "startup" donde arrancar una tarea
# en segundo plano. Dos caminos a investigar:
#   (a) FastMCP(..., lifespan=...) — un lifespan de ASGI/Starlette que arranque
#       la tarea al iniciar el servidor (si FastMCP lo soporta para este modo).
#   (b) Un asyncio.create_task(...) disparado perezosamente la primera vez que
#       se invoca cualquier tool/resource (más feo, pero no depende de un hook
#       de arranque que quizás no exista en este modo de lanzamiento).

_ultimo_estado: tuple[int, str | None] | None = None

async def _vigilar_estado_saludable(intervalo_seg: int = 10) -> None:
    global _ultimo_estado
    while True:
        await asyncio.sleep(intervalo_seg)
        try:
            actual_model = estado_saludable()
            actual = (actual_model["num_incidencias_activas"], actual_model["severidad_maxima"])
        except Exception:
            continue

        if actual != _ultimo_estado:
            _ultimo_estado = actual
            await mcp.notify_resource_updated("data://estado_saludable")