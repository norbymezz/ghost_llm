# ghost_llm - WinOverlay Bridge (C + Python)

Prototipo experimental en Windows que combina un módulo nativo en **C** (Win32) y un orquestador en **Python**. Actualmente implementa una ventana flotante (*overlay*), atajos globales y captura de regiones de pantalla, con transferencia de imágenes BGRA hacia Python y exportación de diagnóstico a PNG.

El proyecto incorpora una integración funcional experimental con Google Gemini. El pipeline permite capturar audio desde el micrófono o mediante loopback del dispositivo de salida predeterminado, transcribirlo con Gemini STT, enviar la transcripción a Gemini LLM junto con un contexto de sistema y mostrar la respuesta generada en el overlay.

> **Nota de alcance:** este repositorio es un laboratorio técnico orientado a arquitectura, latencia, concurrencia y pruebas locales. No constituye una solución lista para producción ni garantiza ocultamiento frente a todos los métodos de captura o inspección del sistema.

---

## Descarga

[**Descargar GhostLLM 1.0.0 para Windows**](https://drive.google.com/file/d/1GEoWAcl9BKLJ5yDMTHz5qCcf-W-awR-_/view?usp=drive_link)

**Verificación de integridad (SHA-256):**

```text
99C61281E75CE4E89502409F1C0F645B0444167D8E83025592AD6E5D54D68D53
```

## Interfaz

### Configuración

![GhostLLM configuration screen](docs/images/settings.png)

### Overlay

![GhostLLM overlay](docs/images/overlay.png)

## Atajos de teclado

Todos los atajos utilizan `Ctrl+Alt`, salvo la combinación de salida.

| Combinación | Acción |
|---|---|
| `Ctrl+Alt+F6` | Mostrar / ocultar overlay |
| `Ctrl+Alt+F7` | Iniciar / finalizar grabación y transcripción |
| `Ctrl+Alt+F9` | Capturar región de pantalla |
| `Ctrl+Alt+F10` | Limpiar contenido |
| `Ctrl+Alt+↑ ↓ ← →` | Mover ventana |
| `Ctrl+Alt+NumPad + / -` | Aumentar / reducir tamaño |
| `Ctrl+Alt+PgUp / PgDn` | Aumentar / reducir opacidad |
| `Ctrl+Alt+Shift+F11` | Salir de la aplicación |

## Arquitectura general

La solución separa la interacción directa con el sistema operativo de la lógica de orquestación y procesamiento:

- **Módulo nativo (`overlay-prototype/native/`) en C:** gestiona la ventana (`HWND`), aplica `SetWindowDisplayAffinity` con `WDA_EXCLUDEFROMCAPTURE`, mantiene el *message loop* de Win32, registra *hotkeys* globales, captura regiones de pantalla mediante Win32 GDI y renderiza texto/estado de forma segura entre hilos.
- **Orquestador (`overlay-prototype/orchestrator/`) en Python:** conecta con la DLL vía `ctypes`, despacha eventos desde una cola *thread-safe* y coordina el ciclo de captura y actualización del overlay. Su implementación está distribuida en módulos especializados:
  - `pipeline.py`: configuración, estado compartido y coordinación general.
  - `hotkeys.py`: registro de atajos globales.
  - `pipeline_capture.py`: captura de pantalla y procesamiento OCR.
  - `pipeline_audio.py`: captura de audio, transcripción y procesamiento de respuestas LLM.

```text
[Hotkeys / Win32 Loop (C)]
             │
             ▼
     [Event Queue (Python)]
             │
             ▼
      [Capture Worker]
             │
             ▼
 [Screen Capture (C / Win32 GDI)]
             │
       [BGRA Buffer]
             │
             ▼
       [Python Callback]
             │
             ▼
 [BGRA → RGBA / PNG (diagnóstico)]

[Python Orchestrator] ──(texto / estado)──► [Overlay Render (C)]
```

---

## Estado actual

### Implementado y verificado

- Ventana overlay nativa mediante Win32.
- Exclusión del overlay de métodos de captura compatibles con `WDA_EXCLUDEFROMCAPTURE`.
- Atajos globales para mostrar/ocultar, capturar y limpiar.
- Captura de regiones de pantalla mediante Win32 GDI.
- Transferencia de imágenes BGRA desde C hacia Python mediante `ctypes`.
- Conversión BGRA/RGBA y exportación de capturas de diagnóstico a PNG.
- Pipeline de eventos y captura con worker independiente.
- Actualización del texto y estado del overlay.
- Cierre controlado del pipeline y espera del worker.
- Captura de audio desde el micrófono o mediante loopback del dispositivo de salida predeterminado.
- Selección de la fuente de audio y configuración de Gemini desde la ventana inicial.
- Ingreso y validación de la API key de Google Gemini desde la ventana de configuración.
- Integración de Tesseract OCR, con detección automática de la versión incluida en la distribución y alternativa de instalación local.
- Transcripción de audio con Google Gemini STT.
- Integración del flujo STT → LLM en `OverlayPipeline`.
- Envío de la transcripción a Gemini LLM con contexto de sistema.
- Ejecución del procesamiento en un worker y visualización de la respuesta en el overlay.

### Pendiente de desarrollo

- Evaluar y mejorar el procesamiento de imágenes capturadas.
- Definir el formato de resultados y su comunicación hacia el overlay.
- Evaluar rendimiento y comportamiento bajo carga.

## Hitos

- Implementación inicial del overlay y su comunicación C/Python.
- Incorporación de captura de pantalla y diagnósticos PNG.
- Commit de referencia: `f8c482f` — `Add screen capture pipeline and PNG diagnostics`.
- Integración funcional del pipeline de audio: captura desde micrófono o loopback del sistema, transcripción con Gemini STT, procesamiento con Gemini LLM y respuesta en el overlay.

## Compilación y distribución

La aplicación se distribuye como ejecutable de Windows mediante PyInstaller (`onedir`) y un instalador generado con Inno Setup.

- `GhostLLM.spec`: define el empaquetado de Python, la DLL nativa y los archivos de Tesseract OCR.
- `GhostLLM.iss`: define el instalador, los accesos directos y la instalación del runtime de Microsoft Visual C++.
- `dist/GhostLLM/`: contiene los archivos de la aplicación empaquetada.
- `installer/GhostLLM-Setup.exe`: instalador generado.

La compilación requiere Python con las dependencias del proyecto, CMake y MSVC para la DLL nativa, Tesseract OCR instalado localmente y Inno Setup 7 para generar el instalador.
