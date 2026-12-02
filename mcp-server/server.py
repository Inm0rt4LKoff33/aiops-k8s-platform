import os
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from neo4j import GraphDatabase, RoutingControl
from neo4j.exceptions import ClientError, ServiceUnavailable
from pydantic import BaseModel, Field

mcp = FastMCP(name="Incidents Infra Observer")

driver = GraphDatabase.driver(
  os.environ.get("NEO4J_URI", "bolt://localhost:7687"), 
  auth=(os.environ.get("NEO4J_USER"), os.environ.get("NEO4J_PASSWORD"))
)
DATABASE = os.environ.get("NEO4J_DATABASE", "neo4j")

class EstadoRecurso(BaseModel):
    tipo: str
    nombre: str
    namespace: str
    eliminado_en: str | None
    propiedades: dict[str, Any]

def _read(query: str, **params: Any) -> list[dict[str, Any]]:
    try:
        records = driver.execute_query(query, params, database_=DATABASE, routing_=RoutingControl.READ).records
    except ServiceUnavailable:
        raise ToolError("No se pudo conectar con Neo4j. ¿Está levantado el contenedor y es correcta NEO4J_URI?")
    except ClientError as e:
        raise ToolError(f"Consulta rechazada por Neo4j: {e.message}")
    return [record.data() for record in records]

def _coerce(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v if isinstance(v, (str, int, float, bool, list, dict, type(None))) else str(v) for k, v in d.items()}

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