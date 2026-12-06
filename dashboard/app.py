from flask import Flask, request, render_template, jsonify
from neo4j.exceptions import ClientError, ServiceUnavailable, Neo4jError
from helper import _read_query, _coerced_values, get_all_deployments, get_all_namespaces, get_all_nombres, get_active_incidents, get_all_pods

web_app = Flask(__name__)

@web_app.route("/", methods=["GET"])
def index():
    num_incidencias = get_active_incidents()
    deployments = get_all_deployments()
    pods = get_all_pods()

    return render_template("index.html", num_incidencias=num_incidencias, deployments=deployments, pods=pods)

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
    namespaces = get_all_namespaces()
    nombres = get_all_nombres()
    return render_template("estado_recurso.html", nombres=nombres, namespaces=namespaces)

@web_app.route("/api/estado_recurso", methods=["GET"])
def api_estado_recurso():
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

    namespaces = get_all_namespaces()
    nombres = get_all_nombres()

    return render_template("topology.html", namespaces=namespaces, nombres=nombres)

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
    return jsonify({"error" : f"Tipo de recurso no válido: {tipo}"})

  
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
     return jsonify({"error": f"No se encontró el recurso {tipo} {nombre} en el namespace {namespace}."})

  parse_results = _coerced_values(result[0])
  nodes = [{"id": f"{tipo}/{nombre}/{namespace}", "tipo": tipo, "nombre": parse_results["nombre"], "namespace": parse_results["namespace"]}]
  nodes += [{"id": f"{r['tipo']}/{r['nombre']}/{r['namespace']}", "tipo": r["tipo"], "nombre": r["nombre"], "namespace": r["namespace"]} for r in parse_results["recursos_impactados"]]
  edges = []
  for r in parse_results["recursos_impactados"]:  
      edges.append({"source": f"{tipo}/{nombre}/{namespace}",
                    "target": f"{r['tipo']}/{r['nombre']}/{r['namespace']}"})

  return jsonify({"nodes": nodes, "edges": edges})

@web_app.errorhandler(ClientError)
def client_error_handler(e):
   return jsonify(error="bad_request", code=400, detail=e.message), 400

@web_app.errorhandler(ServiceUnavailable)
def service_unavailable_handler(e):
   web_app.logger.error(f"Neo4j inalcanzable: {e}")
   return jsonify(error="service_unavailable"), 503

@web_app.errorhandler(Neo4jError)
def handle_neo4j_error(e):
    return jsonify(error="database_error", code=500, detail=e.message), 500