# AIOps Kubernetes Platform

TFM — Máster Universitario en Análisis y Visualización de Datos Masivos (UNIR).
Plataforma de análisis, visualización y diagnóstico predictivo de incidentes en
infraestructura Kubernetes mediante un Knowledge Graph (Neo4j) y un servidor MCP.

## Arquitectura

```
API de Kubernetes + Prometheus/Alertmanager + Chaos Mesh
        ↓
Colectores en tiempo real (watch sobre la API de Kubernetes y webhooks de Alertmanager)
        ↓
Knowledge Graph en Neo4j (topología + causalidad: Experimento/Incidencia correlacionados)
        ↓
    ├── Correlación de causa raíz (consultas Cypher: ventana temporal + topología)
    ├── Servidor MCP → agente de IA (diagnóstico conversacional)
    └── Dashboard web interactivo (visualización del grafo + incidencias)

Todo desplegado sobre Kubernetes
```

El pipeline de ingesta por lotes (PySpark) y la detección de anomalías por aprendizaje
automático contemplados originalmente se sustituyeron por colectores en tiempo real
y reglas de alerta deterministas sobre Prometheus — suficientes para validar el
método de correlación sin la complejidad de entrenar modelos no supervisados sobre
un entorno sintético con pocos datos históricos (ver TFM, capítulo de conclusiones).

## Estructura del repositorio

- `infra/` — configuración del clúster, aplicación de referencia, pila de observabilidad, chaos engineering, y los manifiestos de despliegue propios (`infra/k8s/`: namespace, RBAC, Deployments de colectores y servidor MCP)
- `knowledge-graph/` — esquema del grafo (`schema.md`) y los colectores de telemetría en tiempo real (`telemetry/`: topología, incidencias, experimentos de caos)
- `pipeline/` — orquestador que levanta, supervisa y reinicia los procesos de recolección (`Dockerfile` incluido)
- `pruebas/` — manifiestos de experimentos de Chaos Mesh usados en la campaña de validación
- `mcp-server/` — servidor MCP que expone el grafo a un agente de IA (ver estado abajo)
- `dashboard/` — app Flask con página de inicio (resumen + navegación mediante formularios GET con autocompletado) y 3 vistas (incidencias activas, estado de un recurso, topología/radio de impacto) que reutilizan la lógica Cypher del servidor MCP, con actualización automática cada 10s (ver `dashboard/TESTING.md`)
- `analysis/` — directorio reservado, sin contenido todavía (ver Estado actual)

## Entorno de datos

No se dispone de acceso a infraestructura real de una empresa, así que los datos
se generan desplegando [Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo)
(aplicación de referencia de microservicios de Google, con interdependencias
realistas) sobre un clúster Kubernetes local (`kind`), instrumentado con una
pila de observabilidad equivalente a producción, y sometido a fallos
controlados mediante chaos engineering para generar incidentes con causa raíz
conocida (ground truth).

## Estado actual

- [x] Clúster Kubernetes local (`kind`) desplegado
- [x] Online Boutique desplegado y generando tráfico sintético realista
- [x] Pila de observabilidad (Prometheus, Alertmanager)
- [x] Inyección de fallos con Chaos Mesh — validado en vivo con tres tipos de falla (pod-kill, pod-failure, saturación de CPU)
- [x] Colectores de topología en tiempo real (reemplazan el pipeline PySpark original)
- [x] Knowledge Graph (Neo4j): topología + causalidad (`Experimento`/`Incidencia`) + correlación automática por ventana temporal y topología
- [x] Servidor MCP — 6 herramientas implementadas y probadas contra el clúster real (`obtener_estado_recurso`, `incidencias_activas`, `causa_probable`, `radio_impacto`, `get_graph_schema`, `run_cypher_read`), ver `mcp-server/TESTING.md`
- [x] Dashboard de visualización — página de inicio con navegación por formularios (autocompletado de namespaces/nombres) y 3 vistas (incidencias activas, estado de un recurso, topología) probadas en vivo contra el clúster real, con experimentos reales de Chaos Mesh (pod-failure, pod-kill), ver `dashboard/TESTING.md`
- [x] Seguimiento del proyecto — [GitHub Projects](https://github.com/users/Inm0rt4LKoff33/projects/2), con 7 milestones y 24 issues reconstruidos retroactivamente a partir del historial de commits y ramas (las fechas de cierre reflejan la fecha de esa reconstrucción, no la fecha real de cada tarea; ver TFM, sección 3.3)
