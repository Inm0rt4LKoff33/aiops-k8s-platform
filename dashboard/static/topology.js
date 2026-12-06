window.addEventListener("DOMContentLoaded", (event) => {
  if (window.location.search) {
    loadTopology(); // Fetch incidencias immediately on page load
    setInterval(loadTopology, 10000);
  }
});

const cv = cytoscape({
  container: document.getElementById("cy"),
  elements: [],
  style: [
    {
      selector: "node",
      style: { "background-color": "#666", label: "data(label)" },
    },
    {
      selector: "edge",
      style: {
        width: 2,
        "line-color": "#ccc",
        "target-arrow-shape": "triangle",
      },
    },
  ],
});


function loadTopology() {
  fetch(`/api/topology` + window.location.search)
    .then((response) => response.json())
    .then((data) => {
      document.getElementById("error-container").innerHTML = ""
      if (data.error) {
        renderError(data.error);
      } else {
        renderTopology(data);
      }
    })
    .catch((error) => console.error("Error fetching topology:", error));
}

function renderTopology(topology) {
  const nodes = topology.nodes.map((node) => ({
    data: { id: node.id, label: `${node.tipo}: ${node.nombre}` },
  }));

  const edges = topology.edges.map((edge) => ({
    data: { source: edge.source, target: edge.target },
  }));

  const nuevosElementos = nodes.concat(edges); // Combina nodos y aristas en un solo array  
  
  cv.elements().remove(); // quita todo lo que había
  cv.add(nuevosElementos); // agrega la lista ya convertida (nodos + aristas)
  cv.layout({ name: "cose" }).run(); // reacomoda visualmente
 
}

function renderError(mensaje) {
  const div = document.getElementById("error-container");
  div.innerHTML = `<p>${mensaje}</p>`;
}