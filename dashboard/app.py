import os
from flask import Flask, abort, request, render_template, jsonify
from neo4j import GraphDatabase, RoutingControl
from neo4j.exceptions import ClientError, ServiceUnavailable
from typing import Any


driver = GraphDatabase.driver(os.environ.get("NEO4J_URI"), 
                              auth=(os.environ.get("NEO4J_USER"), os.environ.get("NEO4J_PASSWORD")))
DATABASE = os.environ.get("NEO4J_DATABASE", "neo4j")

web_app = Flask(__name__)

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
    try:
        records = driver.execute_query(query, params, database_=DATABASE, routing_=RoutingControl.READ).records
    except ServiceUnavailable:
      abort(503, description="No se pudo conectar con Neo4j.")
    except ClientError as e:
      abort(502, description=f"Consulta rechazada por Neo4j: {e.message}")
    
    return [record.data() for record in records]

@web_app.route("/", methods=["GET"])
def index():
    incidences = """
        MATCH (i:Incidencia)-[r:AFECTA]->(o)
        WHERE r.hasta IS NULL
        RETURN count(DISTINCT i) AS num_incidencias
    """
    result = _read_query(incidences)
    num_incidencias = result[0]["num_incidencias"] if result else 0
    
    namespace = """
        MATCH (n) WHERE n.namespace IS NOT NULL 
        RETURN DISTINCT n.namespace AS namespace
    """
    namespace_results = _read_query(namespace)
    namespaces = [row["namespace"] for row in namespace_results]

    nombres = """
    MATCH (n) WHERE n.nombre IS NOT NULL RETURN DISTINCT n.nombre AS nombre
    """
    nombres_results = _read_query(nombres)
    nombres = [row["nombre"] for row in nombres_results]


    return render_template("index.html", num_incidencias=num_incidencias, namespaces=namespaces, nombres=nombres)

@web_app.route("/incidencias_activas", methods=["GET"])
def incidencias_activas():
    return render_template("incidencias_activas.html")

@web_app.route("/api/incidencias_activas", methods=["GET"])
def api_incidencias_activas():
    namespace = request.args.get("namespace")
    tipo_recurso = request.args.get("tipo")

    query = f"""
              MATCH (i:Incidencia)-[r:AFECTA]->(o)
              WHERE r.hasta IS NULL
              {"AND o.namespace = $namespace" if namespace else ""}
              {"AND $tipo_recurso IN labels(o)" if tipo_recurso else ""}
              RETURN i.id AS incidencia_id, i.titulo AS titulo, i.severidad AS severidad, i.estado AS estado, i.origen AS origen, i.detectada_en AS detectada_en,
                collect({{
                  sintoma: r.sintoma, 
                  alertname: r.alertname, 
                  desde: r.desde, 
                  tipo: labels(o)[0], 
                  nombre: o.nombre, 
                  namespace: o.namespace
                }}) AS afectados
            """

    result = _read_query(query, namespace=namespace, tipo_recurso=tipo_recurso)

    incidencias = []
    for record in result:
        incidencias.append({
            "id": record["incidencia_id"],
            "titulo": record["titulo"],
            "severidad": record["severidad"],
            "estado": record["estado"],
            "origen": record["origen"],
            "detectada_en": str(record["detectada_en"]),
            "afectados": [
                {
                    "sintoma": obj["sintoma"],
                    "alertname": obj["alertname"],
                    "desde": str(obj["desde"]),
                    "tipo": obj["tipo"],
                    "nombre": obj["nombre"],
                    "namespace": obj["namespace"]
                } for obj in record["afectados"]
            ]
        })
    return jsonify(incidencias)

@web_app.route("/estado_recurso", methods=["GET"])
def estado_recurso():
    namespace = request.args.get("namespace")
    nombre = request.args.get("nombre")
    tipo = request.args.get("tipo")

    if not namespace or not nombre or not tipo:
        return jsonify({"error": "Missing required query parameters"}), 400

    query = f"""
        MATCH (n:{tipo} {{namespace: $namespace, nombre: $nombre}})
        RETURN n
    """
    
    result = _read_query(query, namespace=namespace, nombre=nombre)

    if not result:
      return jsonify({"error": "Resource not found"}), 404

    recurso = result[0]["n"]
    return jsonify({
        "properties": _coerced_values(recurso)
    })

@web_app.route("/topology", methods=["GET"])
def topology():
    return render_template("topology.html")

@web_app.route("/api/topology", methods=["GET"])
def api_topology():
  namespace = request.args.get("namespace")
  nombre = request.args.get("nombre")
  tipo = request.args.get("tipo")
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
    abort(400,f"Tipo de recurso no válido: {tipo}")

  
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
  
  
  result = _read_query(query, nombre=nombre, namespace=namespace)
  if not result:
      abort(404, f"No se encontró el recurso {tipo} {nombre} en el namespace {namespace}.")

  parse_results = _coerced_values(result[0])
  nodes = [{"id": f"{tipo}/{nombre}/{namespace}", "tipo": tipo, "nombre": parse_results["nombre"], "namespace": parse_results["namespace"]}]
  nodes += [{"id": f"{r['tipo']}/{r['nombre']}/{r['namespace']}", "tipo": r["tipo"], "nombre": r["nombre"], "namespace": r["namespace"]} for r in parse_results["recursos_impactados"]]
  edges = []
  for r in parse_results["recursos_impactados"]:  
      edges.append({"source": f"{tipo}/{nombre}/{namespace}",
                    "target": f"{r['tipo']}/{r['nombre']}/{r['namespace']}"})

  return jsonify({"nodes": nodes, "edges": edges})