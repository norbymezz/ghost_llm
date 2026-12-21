# ghost_llm - WinOverlay Bridge (C + Python)

Prototipo experimental en Windows que combina un módulo nativo en **C** (Win32) y un orquestador en **Python**. Actualmente implementa una ventana flotante (*overlay*), atajos globales y captura de regiones de pantalla, con transferencia de imágenes BGRA hacia Python y exportación de diagnóstico a PNG.

El proyecto incorpora dos flujos experimentales de procesamiento con Google Gemini. El flujo de audio captura sonido desde el micrófono o mediante loopback del dispositivo de salida, lo transcribe con Gemini STT y envía la transcripción a Gemini LLM junto con un contexto de sistema. El flujo de captura de pantalla ejecuta OCR local mediante Tesseract y envía el texto reconocido a Gemini LLM para generar una respuesta progresiva en el overlay.

> **Nota de alcance:** este repositorio es un laboratorio técnico orientado a arquitectura, latencia, concurrencia y pruebas locales. No constituye una solución lista para producción ni garantiza ocultamiento frente a todos los métodos de captura o inspección del sistema.

---

## Descarga

[**Descargar GhostLLM 1.0.1 para Windows**](https://norbymezz.github.io/ghost_llm/#instalacion)

**Verificación de integridad (SHA-256):**

```text
8ED25224ADAC0C686F1C6A0548BFA9E287911A459B08695B38E957316E59BAA7
```

## Interfaz

### Configuración

![GhostLLM configuration screen](docs/images/settings.png)

### Overlay

![GhostLLM overlay](docs/images/overlay.png)

El overlay permite configurar el comportamiento de los clics mediante la opción **Click-through overlay**, disponible en la ventana de configuración:

- **Activada:** los clics atraviesan el overlay y llegan a las ventanas que están detrás.
- **Desactivada:** el overlay recibe los clics normalmente.
- La opción está desactivada por defecto y su preferencia se conserva entre ejecuciones.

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
  - `pipeline_ocr.py`: procesamiento de consultas OCR mediante Gemini y actualización progresiva del overlay.
  - `pipeline_audio.py`: captura de audio, transcripción y procesamiento de respuestas LLM.

```text
[Hotkeys / Win32 Loop (C)]
            │
            ▼
    [Event Queue (Python)]
            │
      ┌─────┴──────────┐
      ▼                ▼
[Capture Worker]  [Audio Pipeline]
      │                │
      ▼                ▼
[Screen Capture]  [Audio Capture]
      │                │
      ▼                ▼
[BGRA Buffer]    [Gemini Live STT]
      │                │
      ▼                ▼
[Python Callback] [Transcription]
      │                │
      ▼                ▼
[Local Tesseract] [LLM Processing]
      │                │
      ▼                │
[OCR Queue]            │
      │                │
      ▼                │
[OCR Worker]           │
      │                │
      └───────┬────────┘
              ▼
       [Gemini LLM]
              │
              ▼
     [Progressive Response]
              │
              ▼
       [Overlay Render (C)]

[BGRA → RGBA / PNG (diagnóstico)]
```

---

## Estado actual

### Implementado y verificado

- Ventana overlay nativa mediante Win32.
- Exclusión del overlay de métodos de captura compatibles con `WDA_EXCLUDEFROMCAPTURE`.
- Atajos globales para mostrar/ocultar, capturar y limpiar.
- Captura de regiones de pantalla mediante Win32 GDI.
- Sincronización de la región de captura con la posición y dimensiones actuales del overlay, con pruebas de movimiento y redimensionamiento.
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

### Implementado, con integración pendiente de pruebas

- Envío automático del texto OCR a Gemini mediante una cola y un worker independiente.
- Actualización progresiva en el overlay de las respuestas generadas a partir del OCR.

### Pendiente de desarrollo

- Validar la correspondencia entre coordenadas de captura y coordenadas del overlay bajo distintas escalas DPI y configuraciones de monitores.
- Evaluar la fidelidad del OCR y la reconstrucción de la estructura espacial del texto, especialmente sobre código fuente.
- Evaluar el rendimiento y el comportamiento del pipeline bajo carga.

## Integración experimental con Agent Coordination Lab

GhostLLM incorpora un cliente inicial para comunicarse con el servicio HTTP local de [Agent Coordination Lab](https://github.com/norbymezz/agent-coordination-lab). En esta integración, GhostLLM actúa como interfaz de escritorio y voz; la interpretación de operaciones, planificación, aprobación, autorización, ejecución y verificación corresponden al backend.

La integración es experimental y parcial. Su objetivo inmediato es probar el flujo local para la operación inicial `create_slide_from_text`, no ofrecer control general de aplicaciones.

### Configuración

- URL base configurable desde la ventana de configuración. Valor predeterminado: `http://127.0.0.1:8780`.
- Token de autenticación del backend, enviado como bearer token.
- El token de coordinación se almacena cifrado mediante Windows DPAPI en `%LOCALAPPDATA%\GhostLLM\coordination_token.dpapi`.
- La sesión de interacción y las aprobaciones no se persisten actualmente; el controlador mantiene su estado en memoria.

El contrato HTTP y el comportamiento del servidor se documentan en [`docs/local-http-api.md`](https://github.com/norbymezz/agent-coordination-lab/blob/feat/sequential-executor-e3/docs/local-http-api.md).

### Diagnóstico de la integración

El log persistente se guarda en:

```text
%LOCALAPPDATA%\\GhostLLM\\logs\\ghost_llm.log
```

Los eventos de coordinación incluyen marca temporal con precisión de milisegundos e identificador `interaction_id`. Permiten correlacionar la intervención procesada, la intención reconocida, las solicitudes HTTP, sus respuestas y el estado resultante.

Se registran los cuerpos JSON enviados y las respuestas recibidas para facilitar el diagnóstico. El token Bearer no se registra; los textos dictados y las rutas incluidas en ellos sí pueden aparecer en el archivo local.

### Flujo implementado

- Activación del modo operativo mediante la frase exacta `manejador de office puedes venir`.
- Desactivación mediante la frase exacta `office manager tomatelas`. Volver al modo conversación no cancela una ejecución ya iniciada.
- Creación de sesión y envío de instrucciones al backend.
- Respuesta a solicitudes de parámetros faltantes.
- Presentación del estado de la solicitud y de la necesidad de aprobación.
- Aprobación explícita del plan, separada del inicio de ejecución; también existe una operación secuencial de aprobar e iniciar.
- Envío de decisiones explícitas sobre consentimientos pendientes.
- Solicitud de cancelación y consulta posterior del estado.

El resolver de voz reconoce un conjunto limitado de expresiones en infinitivo, como `aprobar el plan`, `aprobar y ejecutar`, `ejecutar` y `cancelar`. Las respuestas afirmativas aisladas no se interpretan como aprobación del plan ni como consentimiento. La autorización genérica se admite únicamente cuando existe un solo consentimiento pendiente.

### Limitaciones actuales

- No hay consulta periódica autónoma (*polling*) durante la ejecución. La actualización del estado es bajo demanda.
- No hay recuperación de sesión, solicitud o aprobación después de reiniciar GhostLLM.
- La presentación de consentimientos es parcial; todavía no expone de forma completa y estructurada todos los datos de alcance, persistencia y reversibilidad.
- No se implementaron todavía las formas imperativas acordadas para voz (`aprobá el plan`, `ejecutalo`) ni el rechazo explícito de un plan pendiente.
- No existe un mecanismo para seleccionar por ordinal un consentimiento cuando hay varios pendientes; una autorización genérica ambigua se rechaza.
- El cliente distingue errores HTTP, de conexión y de protocolo, pero todavía no implementa recuperación automática ante respuestas ambiguas ni reintentos seguros.
- Las pruebas del cliente HTTP utilizan un servidor simulado y las del controlador utilizan clientes falsos. No equivalen a una prueba integral contra una instancia real de Agent Coordination Lab.

Estas limitaciones son trabajo pendiente de la integración y no deben interpretarse como capacidades verificadas.
## Hitos

- Implementación inicial del overlay y su comunicación C/Python.
- Incorporación de captura de pantalla y diagnósticos PNG.
- Commit de referencia: `f8c482f` — `Add screen capture pipeline and PNG diagnostics`.
- Integración funcional del pipeline de audio: captura desde micrófono o loopback del sistema, transcripción con Gemini STT, procesamiento con Gemini LLM y respuesta en el overlay.


## Compilación y distribución

La aplicación se distribuye para Windows mediante PyInstaller (`onedir`) e Inno Setup 7.

### Requisitos

Para generar la distribución (`-SkipInstaller`):

- Python y las dependencias del proyecto.
- Visual Studio 2022 Build Tools, con compilador C++ y Windows SDK.
- CMake, incluido en Visual Studio o disponible en el `PATH`.
- Tesseract OCR instalado localmente.

Además, para generar el instalador:

- Inno Setup 7.
- Archivo instalador redistribuible de Microsoft Visual C++ (`vc_redist.x64.exe`).

### Preparación del entorno

Con el entorno virtual activado, instalar las dependencias de desarrollo:

```powershell
python -m pip install -r requirements-dev.txt
```

`requirements.txt` contiene las dependencias de ejecución. `requirements-dev.txt` agrega las herramientas de pruebas y empaquetado, incluyendo pytest y PyInstaller.

### Generación de la distribución

Desde la raíz del repositorio:

```powershell
.\build-installer.ps1 -SkipInstaller
```

Este comando compila la DLL nativa y genera la distribución PyInstaller en `dist/GhostLLM/`, sin ejecutar Inno Setup ni requerir Inno Setup o el redistribuible de Visual C++.

Para generar también el instalador:

```powershell
.\build-installer.ps1
```

El resultado es:

```text
installer/GhostLLM-Setup.exe
```

**Importante:** la generación completa reemplaza el instalador existente.

### Pruebas

Desde la raíz del repositorio:

```powershell
python -m pytest -q
```

### Archivos principales

- `overlay-prototype/native/build.ps1`: compila la DLL nativa.
- `GhostLLM.spec`: configura el empaquetado de Python, la DLL y Tesseract OCR.
- `GhostLLM.iss`: configura el instalador y sus accesos directos.
- `build-installer.ps1`: coordina el proceso completo de construcción y empaquetado.
- `dist/GhostLLM/`: distribución generada.
- `installer/GhostLLM-Setup.exe`: instalador generado.

Si las herramientas o dependencias están instaladas en ubicaciones no detectadas automáticamente, pueden configurarse mediante las variables de entorno `GHOSTLLM_TESSERACT_DIR`, `GHOSTLLM_VCREDIST` e `INNO_SETUP_COMPILER`.
