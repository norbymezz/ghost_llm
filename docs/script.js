// Registro local del clic de descarga: no representa una descarga completada.
// La analítica de visitas y descargas efectivas se conectará en una etapa posterior.
document.querySelectorAll("[data-download-link]").forEach((link) => {
  link.addEventListener("click", () => {
    console.info("GhostLLM: clic en el enlace de descarga");
  });
});
