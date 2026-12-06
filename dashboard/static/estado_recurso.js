window.addEventListener("DOMContentLoaded", (event) => {
  if (window.location.search) {
    fetchEstadoRecurso();
    setInterval(fetchEstadoRecurso, 10000);
  }
});

function fetchEstadoRecurso() {
  fetch(`/api/estado_recurso` + window.location.search)
    .then((response) => response.json())
    .then((data) => {
      document.getElementById("error-container").innerHTML = ""
      if (data.error) {
        renderError(data.error);
      } else {
        renderEstadoRecurso(data);
      }
    })
    .catch((error) =>
      console.error("Error fetching estado del recurso:", error),
    );
}

function renderEstadoRecurso(data) {
  const div = document.getElementById("estado-container");
  div.innerHTML = ""; // Clear previous content
  const estadoDiv = document.createElement("ul");

  estadoDiv.innerHTML = Object.entries(data.properties)
    .map(([key, value]) => `<li>${key}: ${value}</li>`)
    .join("");
  div.appendChild(estadoDiv);
}

function renderError(mensaje) {
  const div = document.getElementById("error-container");
  div.innerHTML = `<p>${mensaje}</p>`;
}
