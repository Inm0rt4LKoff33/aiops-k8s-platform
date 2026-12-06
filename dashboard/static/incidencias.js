window.addEventListener("DOMContentLoaded", (event) => {
  fetchIncidencias(); // Fetch incidencias immediately on page load
  setInterval(fetchIncidencias, 10000);
});

function fetchIncidencias() {
  fetch(`/api/incidencias_activas` + window.location.search)
    .then((response) => response.json())
    .then((data) => {
      document.getElementById("error-container").innerHTML = "";
      if (data.error) {
        renderError(data.error);
      } else {
        renderIncidencias(data);
      }
    })
    .catch((error) => console.error("Error fetching incidencias:", error));
}

function renderIncidencias(incidencias) {
  const div = document.getElementById("incidencias-container");
  div.innerHTML = ""; // Clear previous content
  if (!incidencias.length) {
    div.innerHTML = "No se encontraron incidencias activas";
  } else {
    incidencias.forEach((incidencia) => {
      const incidenciaDiv = document.createElement("div");
      incidenciaDiv.innerHTML = `
      <div>
        <h3>Incidencia ID: ${incidencia.id}</h3>
        <p>Titulo: ${incidencia.titulo}</p>
        <p>Severidad: ${incidencia.severidad}</p>
        <p>Estado: ${incidencia.estado}</p>
        <p>Origen: ${incidencia.origen}</p>
        <p>Detectada en: ${incidencia.detectada_en}</p>
        <h4>Afectados:</h4>
        <ul>
          ${incidencia.afectados
            .map(
              (afectado) => `
            <li>${afectado.tipo} - ${afectado.nombre} (Namespace: ${afectado.namespace})</li>
          `,
            )
            .join("")}
        </ul>
      </div>
    `;
      incidenciaDiv.dataset.severidad = incidencia.severidad;
      div.appendChild(incidenciaDiv);
    });
  }
}

function renderError(mensaje) {
  const div = document.getElementById("error-container");
  div.innerHTML = `<p>${mensaje}</p>`;
}
