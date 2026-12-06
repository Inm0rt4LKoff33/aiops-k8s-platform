import os

from flask import jsonify
from neo4j import GraphDatabase, RoutingControl
from typing import Any

driver = GraphDatabase.driver(os.environ.get("NEO4J_URI"), 
                              auth=(os.environ.get("NEO4J_USER"), os.environ.get("NEO4J_PASSWORD")))
DATABASE = os.environ.get("NEO4J_DATABASE", "neo4j")

def _coerced_values(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _coerced_values(val) for k, val in v.items()}

    elif isinstance(v, list):
        return [_coerced_values(item) for item in v]
    
    elif isinstance(v, (str, int, float, bool, type(None))):
        return v
    
    else:
        return str(v)

def _read_query(query: str, **params: Any) -> list[dict[str, Any]]:
    
    records = driver.execute_query(query, params, database_=DATABASE, routing_=RoutingControl.READ).records
    
    return [record.data() for record in records]


def get_all_deployments():
   query = """
    MATCH (d:Deployment)
    WHERE d.eliminado_en IS NULL
    WITH d, EXISTS {
      (d)<-[r:AFECTA]-(:Incidencia) WHERE r.hasta IS NULL
    } AS tiene_incidencia_abierta
    RETURN
      count(d) AS total,
      sum(CASE WHEN tiene_incidencia_abierta THEN 0 ELSE 1 END) AS sanos,
      sum(CASE WHEN tiene_incidencia_abierta THEN 1 ELSE 0 END) AS con_incidencia
    """

   results = _read_query(query=query)
   
   return results

def get_all_namespaces():
    namespace = """
      MATCH (n) WHERE n.namespace IS NOT NULL 
      RETURN DISTINCT n.namespace AS namespace
    """
    namespace_results = _read_query(namespace)
    namespaces = [row["namespace"] for row in namespace_results]

    return namespaces

def get_all_nombres():
  nombres = """
    MATCH (n) WHERE n.nombre IS NOT NULL RETURN DISTINCT n.nombre AS nombre
  """
  nombres_results = _read_query(nombres)
  nombres = [row["nombre"] for row in nombres_results]

  return nombres

def get_active_incidents():
  incidences = """
    MATCH (i:Incidencia)-[r:AFECTA]->(o)
    WHERE r.hasta IS NULL
    RETURN count(DISTINCT i) AS num_incidencias
  """
  result = _read_query(incidences)
  num_incidencias = result[0]["num_incidencias"] if result else 0

  return num_incidencias

def get_all_pods():
  query = """MATCH (p:Pod)
    WHERE p.eliminado_en IS NULL
    RETURN count(p) AS pods_disponibles
  """
  pods = _read_query(query=query)
   
  return pods
    