# Overlay prototype

Prototipo experimental para Windows que combina un módulo nativo en C (Win32) con un orquestador en Python.

## Arquitectura

El proyecto se divide en los siguientes componentes:

- **Native (C):** administra la ventana overlay, los atajos globales y la captura de regiones de pantalla.
- **Bridge (Python / ctypes):** comunica Python con la DLL nativa mediante una API C.
- **Orchestrator (Python):** coordina la captura de pantalla, el OCR, el audio, la transcripción y las respuestas del LLM.
- **Debug capture:** convierte los buffers BGRA a RGBA y permite guardar capturas como archivos PNG.

El contrato C se mantiene independiente de Python. El wrapper `ctypes` utiliza UTF-8 para el intercambio de texto.

### Estructura interna del orquestador

El orquestador mantiene `OverlayPipeline` como punto central de coordinación. Para separar responsabilidades, las operaciones específicas se distribuyen en módulos independientes:

| Módulo | Responsabilidad |
|---|---|
| `pipeline.py` | Configuración, estado compartido, coordinación de componentes y ciclo de vida del pipeline. |
| `hotkeys.py` | Registro de atajos globales y gestión de errores de registro. |
| `pipeline_capture.py` | Captura de regiones de pantalla, construcción de frames y ejecución del OCR. |
| `pipeline_audio.py` | Inicio y detención de la captura de audio, recepción de transcripciones y procesamiento de intervenciones mediante el LLM. |
| `pipeline_ocr.py` | Worker independiente que procesa las consultas OCR mediante Gemini y actualiza progresivamente el overlay. |

`OverlayPipeline` conserva el estado compartido y delega las operaciones en los módulos especializados. Se mantienen los métodos de acceso originales para preservar la compatibilidad con los componentes y las pruebas existentes.

Esta separación busca reducir el acoplamiento, facilitar el mantenimiento y permitir que cada área evolucione independientemente, sin alterar el comportamiento funcional del sistema.

### Interacción con el overlay

La ventana overlay admite controles independientes de la captura:

- Movimiento horizontal y vertical.
- Redimensionamiento proporcional.
- Control de opacidad.
- Mostrar y ocultar la ventana.
- Limpieza del texto mostrado.

La región de captura utiliza la posición y las dimensiones actuales del overlay. La geometría compartida está protegida mediante un bloqueo para evitar lecturas inconsistentes durante movimientos y redimensionamientos. La equivalencia de coordenadas bajo distintas configuraciones DPI de Windows todavía requiere validación.

#### Atajos globales

Todos los controles utilizan `Ctrl+Alt` como modificadores:

| Acción | Teclas |
|---|---|
| Mostrar / ocultar | F6 |
| Capturar región | F9 |
| Limpiar texto | F10 |
| Mover | Flechas |
| Aumentar tamaño | Numpad `+` |
| Reducir tamaño | Numpad `-` |
| Aumentar opacidad | Page Up |
| Reducir opacidad | Page Down |

Los códigos de tecla virtual de Win32 se configuran desde `PipelineConfig`. En notebooks, las teclas del teclado numérico pueden requerir el uso de `Fn`.

#### API nativa

La DLL expone las siguientes funciones para controlar la geometría y la transparencia:

- `ov_set_position(int x, int y)`: establece la posición de la ventana.
- `ov_set_size(int width, int height)`: establece sus dimensiones.
- `ov_set_opacity(int alpha)`: establece su opacidad, con valores entre 0 (transparente) y 255 (opaco).

Estas funciones están disponibles desde Python mediante los métodos correspondientes de `OverlayBridge`:

- `set_position(x, y)`
- `set_size(width, height)`
- `set_opacity(alpha)`

El redimensionamiento solicita la invalidación y actualización de la superficie de la ventana para evitar restos visuales de dimensiones anteriores.

## OCR

El pipeline admite motores OCR desacoplados mediante el protocolo `FrameOcrEngine`.

### Contrato de datos

- `CaptureFrame`: contiene coordenadas, dimensiones, buffer BGRA inmutable, cantidad de bytes escritos y timestamp de captura.
- `FrameOcrEngine`: define el método `recognize(frame)`.
- `OcrResult`: devuelve el texto reconocido, tiempo de procesamiento y posible error.

### Motor implementado: Tesseract

Se utiliza Tesseract OCR 5 mediante `pytesseract`.

**Requisitos:**

- Tesseract OCR 5 y el modelo de idioma `eng`.
- Python con `pytesseract` y Pillow.
- En la distribución empaquetada, Tesseract se incluye junto con la aplicación. Si no encuentra esa copia, el programa busca la instalación local en `C:\Program Files\Tesseract-OCR`.

Instalación del wrapper Python:

```powershell
python -m pip install pytesseract
```

Ejecutable configurado actualmente:

`C:\Program Files\Tesseract-OCR\tesseract.exe`

**Configuración inicial:**

- Motor LSTM (`--oem 1`).
- Segmentación de página PSM 6.
- Preservación de espacios entre palabras.
- Diccionarios léxicos desactivados.
- Timeout de reconocimiento: 5 segundos.

El tiempo informado incluye conversión de imagen y reconocimiento.

### Motor de prueba

`StubOcrEngine` permite simular latencia, errores periódicos y resultados vacíos sin depender de Tesseract.

### Limitaciones conocidas

El OCR reconoce texto, pero no garantiza reconstruir fielmente:

- Sangrías y espacios consecutivos.
- Posiciones originales de los caracteres.
- Estructura exacta del código fuente.

La reconstrucción de la estructura espacial del texto y la evaluación sistemática de fidelidad del OCR, especialmente sobre código fuente, siguen pendientes.

## Integración LLM: Google Gemini

Se implementó una integración experimental con Google Gemini mediante el SDK oficial `google-genai`.

La clase `GeminiClient` permite enviar consultas y recibir respuestas. También ofrece generación progresiva mediante `generate_stream`, utilizada por el pipeline principal para actualizar el overlay a medida que llegan los fragmentos de texto.

#### Timeout de inicio del stream

`generate_stream` establece un timeout de **10 segundos para recibir el primer fragmento** de Gemini.

- Si el primer fragmento llega dentro de ese plazo, el stream continúa normalmente. Este límite no se aplica a los fragmentos siguientes ni a la duración total de la respuesta.
- Si no llega ningún fragmento en 10 segundos, se interrumpe la espera y se genera un `TimeoutError`. El overlay informa el problema y solicita volver a capturar o enviar la consulta.
- No se realizan reintentos automáticos.

**Limitación técnica:** el timeout no cancela inmediatamente la operación de red del SDK. La generación se ejecuta en un hilo productor independiente (*daemon thread*). Si el SDK permanece bloqueado, ese hilo puede seguir activo hasta que la llamada retorne o se interrumpa por sus propios mecanismos de timeout. El resultado tardío se descarta.

La autenticación requiere una clave de Google AI Studio, ingresada por el usuario en la ventana inicial de configuración.

### Flujo OCR → Gemini

Al realizar una captura de pantalla, el sistema ejecuta el reconocimiento OCR local mediante Tesseract. Si obtiene texto y existe un cliente Gemini disponible, envía el resultado a una cola de procesamiento.

Un worker independiente consume esa cola, consulta a Gemini y actualiza progresivamente el overlay a medida que recibe los fragmentos de respuesta. Así, el flujo de captura OCR puede continuar sin esperar a que termine la generación de Gemini.

Este mecanismo es independiente del flujo de audio: el OCR parte de una captura de pantalla, mientras que el flujo de audio parte de una transcripción de voz.

## Pipeline de audio: STT + LLM

El pipeline permite capturar audio desde el micrófono o desde el audio del sistema, transcribirlo en tiempo real mediante Google Gemini Live y enviar las intervenciones reconocidas a Gemini LLM.

La captura de audio produce bloques PCM de 16 kHz. Estos bloques se transmiten a una sesión persistente de Gemini Live, evitando crear una conexión nueva para cada fragmento.

### Flujo de procesamiento

```text
[Micrófono / Loopback del sistema]
              |
              v
       [AudioCapture]
       PCM 16 kHz
              |
              v
       [Gemini Live STT]
          |         |
          v         v
       Parcial     Final
          |         |
          v         v
      [Overlay]  [Cola de intervenciones]
                        |
                        v
                  [LLM Worker]
                        |
                        v
                  [GeminiClient]
                  generate_stream
                        |
                        v
                 [OverlayBridge]
                        |
                        v
                 [Win32 Overlay]
```

Las transcripciones parciales actualizan el overlay durante la captura. Las transcripciones finales se incorporan a una cola de intervenciones para su procesamiento.

El worker del LLM consume las intervenciones y genera respuestas progresivamente. Los fragmentos recibidos se acumulan y se muestran en el overlay mediante el estado `RESPONSE`.

### Componentes

- **Entradas de audio:** micrófono local o loopback del dispositivo de salida predeterminado, seleccionables desde la ventana de configuración.
- **Captura:** `MicrophoneCapture` y `SystemAudioCapture`.
- **STT:** `GeminiLiveSpeechToTextClient`.
- **LLM:** `GeminiClient`.
- **Procesamiento:** workers independientes para captura, transcripción y generación de respuestas.
- **Salida:** transcripción y respuesta textual en el overlay.
- **Atajo:** `Ctrl+Alt+F7` para iniciar y detener la captura.

La captura de audio del sistema se implementa mediante loopback del dispositivo de salida predeterminado, sin depender de la aplicación que reproduce el audio. Puede capturar audio proveniente de aplicaciones como Google Meet, Microsoft Teams, Zoom u otras.

### Modelos configurados

**STT — Gemini Live**

Modelo utilizado:

- `gemini-3.5-transcribe-live`

La sesión recibe audio PCM a 16 kHz y proporciona transcripciones parciales y finales.

**LLM — Gemini**

Modelo utilizado y probado:

- `gemini-3.5-flash-lite`

Otros modelos ensayados:

- `gemini-3.8-flash`: respondió `503 UNAVAILABLE` por alta demanda.
- `gemini-flash-latest`: respondió `503 UNAVAILABLE` por alta demanda.

Estos errores corresponden a disponibilidad del servicio, no necesariamente a fallos de la integración local. El modelo activo puede cambiarse al inicializar `GeminiClient`.

### Dependencias y configuración

La integración utiliza el SDK oficial `google-genai`.

Instalación:

```powershell
python -m pip install google-genai
```

La autenticación requiere una clave de Google AI Studio, ingresada por el usuario en la ventana inicial de configuración. La clave se utiliza para inicializar los clientes Gemini STT y LLM.

No se debe incluir la clave en el código fuente ni en el repositorio.

### Prueba manual de Gemini

Desde la raíz del repositorio:

```powershell
python .\overlay-prototype\tests\manual_gemini_overlay.py
```

El script permite probar manualmente la integración con Gemini desde la consola y visualizar los resultados en el overlay. Permite realizar consultas sucesivas sin reiniciar la aplicación.

Esta prueba manual es independiente del flujo principal de audio.

## Estado actual

Implementado y probado:

- Creación y control de la ventana overlay.
- Exclusión de la ventana overlay de las capturas compatibles con `WDA_EXCLUDEFROMCAPTURE`.
- Atajos globales para mostrar/ocultar, capturar, limpiar, mover, redimensionar y ajustar la opacidad.
- API nativa para modificar posición, dimensiones y opacidad de la ventana.
- Integración de las funciones de control mediante `ctypes` en `OverlayBridge`.
- Movimiento del overlay mediante las flechas del teclado.
- Redimensionamiento mediante las teclas de suma y resta del teclado numérico.
- Control de opacidad mediante Page Up y Page Down.
- Límites mínimos de dimensiones y opacidad para evitar que la ventana desaparezca.
- Repintado de la superficie de la ventana después del redimensionamiento.
- Captura de regiones de pantalla mediante Win32 GDI.
- Transferencia de imágenes BGRA desde C hacia Python.
- Conversión BGRA/RGBA y exportación de diagnóstico a PNG.
- Orquestación de la captura mediante un worker y actualización del estado del overlay.
- Contrato de datos para el intercambio entre captura y OCR.
- Integración de Tesseract OCR 5 mediante Python.
- Motor OCR configurable y stub para pruebas.
- Visualización de resultados OCR en el overlay.
- Uso de la geometría actual del overlay para la captura, con pruebas de movimiento y redimensionamiento.
- Integración experimental de Google Gemini mediante `GeminiClient`.
- Envío de prompts desde la consola y visualización de respuestas en el overlay.
- Captura de audio desde el micrófono o mediante loopback del dispositivo de salida predeterminado.
- Selección de la fuente de audio y configuración de Gemini desde la ventana inicial.
- Ingreso y validación de la API key de Google Gemini.
- Transcripción de audio en tiempo real mediante una sesión persistente de Gemini Live.
- Visualización de transcripciones parciales y procesamiento de transcripciones finales.
- Integración del flujo STT → LLM en `OverlayPipeline`, con workers y respuestas progresivas mediante `generate_stream`.

### Implementado, con integración pendiente de pruebas

- Envío automático del texto OCR a Gemini mediante una cola y un worker independiente.
- Actualización progresiva en el overlay de las respuestas generadas a partir del OCR.

La región de captura utiliza la geometría actual del overlay. La sincronización de posición y dimensiones está implementada y protegida mediante un bloqueo para evitar lecturas inconsistentes durante movimientos y redimensionamientos.

La fidelidad del reconocimiento OCR sobre código fuente todavía requiere evaluación.

## Construcción

Desde el directorio `overlay-prototype/`, ejecutar en PowerShell:

```powershell
.\native\build.ps1
```

Requiere CMake y un compilador C compatible con Windows.

## Empaquetado e instalación

El procedimiento completo de preparación, compilación y generación del instalador está documentado en el [README principal](../README.md), en la sección de compilación y distribución.

## Ejecución

Desde la raíz del repositorio:

```powershell
python .\overlay-prototype\orchestrator\run_pipeline.py
```

Los archivos PNG de diagnóstico se guardan en `debug_captures/`.

## Pendiente

### Interfaz del overlay y captura

- Permitir ajustar la región de captura de manera independiente cuando sea necesario.
- Validar la correspondencia entre coordenadas de captura y coordenadas del overlay bajo distintas escalas DPI y configuraciones de monitores.

### OCR

- Evaluar fidelidad sobre código fuente.
- Mejorar la reconstrucción de espacios, sangrías y saltos de línea.
- Medir latencia y rendimiento bajo carga.
