# RoboCup Vision: identificación de personas (ROS 2 Humble)

Paquete `robocup_id_vision`: detecta personas, las sigue, reconoce su rostro y les asigna un ID persistente a partir del nombre que llega desde otro nodo (el micrófono, o un simulador).

> **Estado:** probado en ROS 2 Humble con imágenes fijas en lugar de cámara. **Falta validarlo con cámaras y personas reales** (webcam y RealSense).

## 1. Qué hace

1. Detecta personas (YOLO11n en ONNX) y les asigna un `track_id` temporal.
2. Detecta el rostro de cada persona (YuNet) y calcula un vector de 128 valores (SFace int8).
3. Compara ese vector con los registrados (similitud coseno) y muestra el nombre y el ID.
4. Cuando llega un nombre por `/vision/nombre`, toma varias muestras del rostro de la persona sin registrar y le asigna un ID nuevo. La memoria se guarda en disco y se recuerda al reiniciar.
5. Muestra en una ventana en vivo lo que ve la cámara, a quién reconoce y el progreso del registro.

## 2. Nodos

| Ejecutable | Función |
|---|---|
| `id_webcam` | Identificación con una cámara normal (V4L2, `cv2.VideoCapture`). |
| `id_realsense` | Igual, con Intel RealSense. Además publica distancia y posición 3D de cada persona. |
| `nombre_simulado` | Simula el micrófono: escribes una frase y publica el nombre extraído. |

Solo un programa puede abrir una cámara a la vez: lanza `id_webcam` **o** `id_realsense`.

### Estructura del código

| Archivo | Contenido |
|---|---|
| `nucleo.py` | Lógica sin ROS: detector, rastreador por IoU, rostros, memoria y registro. |
| `nodo_base.py` | Nodo común: tópicos, ventana, registro e identidades. |
| `id_webcam_node.py` / `id_realsense_node.py` | Solo abren la cámara y leen cuadros. |
| `nombre_simulado_node.py` | Micrófono simulado. |

## 3. Instalación

Requisitos: ROS 2 Humble, **OpenCV >= 4.8** y **numpy < 2**. El OpenCV de apt en Humble es 4.5.4 y no sirve.

```bash
python3 -c "import cv2, numpy; print(cv2.__version__, numpy.__version__)"

# solo si cv2 es menor que 4.8 (usa la versión con interfaz gráfica, no la -headless):
pip install --user "opencv-contrib-python<4.11" "numpy<2"

# solo para el nodo RealSense:
pip install --user pyrealsense2

cd ~/ros2_humble
source /opt/ros/humble/setup.bash
colcon build --packages-select robocup_id_vision
source install/setup.bash
```

Los modelos (~20 MB) vienen dentro del paquete (`models/`); no se descargan nada al ejecutar.

## 4. Uso

Terminal 1 (uno de los dos):

```bash
ros2 launch robocup_id_vision webcam.launch.py
ros2 launch robocup_id_vision realsense.launch.py
```

Terminal 2 (con el mismo `source install/setup.bash`):

```bash
ros2 run robocup_id_vision nombre_simulado
> me llamo Ana
```

Frases aceptadas: `me llamo Ana`, `mi nombre es Ana`, `soy Ana`, `hola, yo soy Ana` o solo `Ana`.

Otra cámara: `ros2 run robocup_id_vision id_webcam --ros-args -p indice_camara:=2`

### 4.1. Ventana en vivo

| Color | Significado |
|---|---|
| Verde | Persona reconocida: `nombre \| ID n` |
| Naranja | `Desconocido` |
| Amarillo | `Registrando <nombre> n/5` |

El recuadro fino es el rostro detectado. Arriba se ve a quién recuerda el sistema y abajo el resultado del último registro. Con RealSense se agrega la distancia en metros.

Sin ventana (competencia, menos memoria): `ventana:=false`. Si no hay pantalla, el nodo lo detecta y sigue sin ventana.

### 4.2. Comprobar que recuerda

1. Regístrate con `nombre_simulado`.
2. Cierra el nodo con `Ctrl+C` y vuélvelo a lanzar.
3. Debes salir en verde con el mismo nombre e ID, sin decir tu nombre otra vez.

### 4.3. Borrar la memoria

Con el nodo apagado:

```bash
rm ~/.ros/robocup_id/personas.json
```

Para quitar solo a una persona, edita el JSON y borra su entrada dentro de `"personas"`. El contador `siguiente_id` no retrocede, así que un ID borrado no se reutiliza.

Para probar sin tocar la memoria real:

```bash
ros2 run robocup_id_vision id_webcam --ros-args -p archivo_memoria:=/tmp/prueba.json
```

## 5. Tópicos

| Tópico | Tipo | Dirección | Contenido |
|---|---|---|---|
| `/vision/nombre` | `std_msgs/String` | Entrada | Nombre oído por el micrófono. |
| `/vision/persons` | `std_msgs/String` (JSON) | Salida | Por persona: `track_id`, `box`, `center_px`, `confidence`, `camiseta`, `person_id`, `nombre`. Con RealSense: `distancia_m` y `posicion_3d_m`. |
| `/vision/faces` | `std_msgs/String` (JSON) | Salida | Rostros visibles y su identidad. |
| `/vision/registro` | `std_msgs/String` (JSON) | Salida | Resultado de cada registro: `ok`, `person_id`, `nombre`, `mensaje`. |
| `/vision/imagen_anotada` | `sensor_msgs/Image` | Salida | Solo se genera si hay suscriptores. |

El nodo de micrófono real solo tiene que publicar un `std_msgs/String` en `/vision/nombre`.

## 6. Cómo se asigna el ID

- Al llegar un nombre, el nodo toma **5 muestras** del rostro (mínimo 3, plazo de 10 s).
- Si hay varias personas sin registrar, elige a la más cercana (RealSense) o a la del rostro más grande (webcam).
- Si el rostro ya está registrado con **el mismo nombre**, agrega muestras (hasta 20 por persona).
- Si el rostro ya está registrado con **otro nombre**, no lo renombra: rechaza el registro y lo informa en `/vision/registro`.
- Un mismo ID no se asigna a dos personas en el mismo cuadro.
- Una identidad solo se olvida tras 10 cuadros seguidos sin reconocer el rostro, no por un solo cuadro malo.

## 7. Parámetros (`config/params.yaml`)

| Parámetro | Por defecto | Descripción |
|---|---|---|
| `ancho`, `alto` | 640, 480 | Resolución de la cámara. |
| `frecuencia` | 5.0 | Cuadros procesados por segundo. |
| `confianza` | 0.4 | Umbral de detección de personas. |
| `umbral_rostro` | 0.363 | Similitud coseno mínima para reconocer. Subir = más estricto. |
| `hilos` | 2 | Hilos de OpenCV. |
| `mostrar_ventana` | true | Ventana en vivo (también `ventana:=false` en el launch). |
| `archivo_memoria` | `~/.ros/robocup_id/personas.json` | Dónde se guardan nombres y vectores. |
| `indice_camara` | 0 | Solo `id_webcam`. |
| `fps_camara` | 15 | Solo `id_realsense`. |

El umbral `0.363` es el del ejemplo oficial de OpenCV para SFace. El prototipo usaba `0.45`; el valor adecuado debe validarse con personas, iluminación y distancias reales.

## 8. Menos memoria

El prototipo original (PyTorch + Ultralytics) usaba ~1056 MB en mi prueba. El nodo webcam nuevo, con ROS 2, usó ~215 MB (el de RealSense, probado con un módulo falso, ~284 MB). Las cifras pueden variar en tu equipo. El ahorro viene de:

- Quitar PyTorch y Ultralytics: todo corre con `cv2.dnn`.
- YOLO11n exportado a ONNX con entrada de 320 px.
- SFace en versión int8 (~10 MB en vez de ~39 MB), con casi los mismos puntajes en una prueba pequeña.
- Seguimiento por solapamiento (IoU) en lugar de ByteTrack.
- Imagen anotada solo si alguien la suscribe o hay ventana.

Para ahorrar aún más: `ventana:=false`, `hilos: 1`, o bajar `frecuencia` (esto último ahorra CPU más que RAM).

## 9. Cambios respecto al prototipo

El prototipo (`demo.py`, `person_detector_node.py`, `face_recognition_node.py`) corría en Windows y Ubuntu sin ROS. Al migrarlo se corrigió:

- **Descarga de modelos:** la URL `raw.githubusercontent.com` de OpenCV Zoo entrega un puntero de Git LFS (~130 bytes) y el programa fallaba en una instalación limpia. Ahora los modelos van incluidos en el paquete.
- **Cámara:** se quitó `cv2.CAP_DSHOW` (solo Windows).
- **IDs duplicados:** una persona ya no recibe un ID nuevo por un cuadro malo al registrarse.
- **Nombres:** un nombre pendiente ya no se asigna a otra persona, ni sobrescribe a alguien registrado.
- **Rostro vecino:** cada rostro se asigna a una sola persona (antes, con cajas solapadas, se podía tomar el del vecino).
- **Datos:** un solo JSON con escritura atómica, en vez de `face_data/id_N/*.npy` y `nombres.json`; el nombre llega por un tópico en lugar de `nombre_stt.json`.

Los registros del prototipo **no se reutilizan**: hay que registrar los rostros de nuevo.

## 10. Limitaciones conocidas

- **Sin validación física:** no se ha probado con webcam ni RealSense reales. El nodo RealSense se probó solo con un módulo `pyrealsense2` simulado.
- **YOLO a 320 px:** puede perder personas lejanas o pequeñas.
- **Seguimiento simple:** los `track_id` no son identidades permanentes y pueden cambiar si dos personas se cruzan. La identidad la da el rostro.
- **Reconocimiento facial:** SFace puede confundir o no reconocer personas por iluminación, pose, distancia u oclusiones. El umbral debe validarse.
- **Color de camiseta:** heurística HSV sobre una región del torso; con colores sólidos, blanco en sombra salió `gris`, rosado `morada` y café `naranja`.
- **Una cámara a la vez:** este nodo abre la cámara directamente (igual que `postura_vision`), así que no pueden correr juntos sobre la misma cámara.
- **Interfaces pendientes:** los servicios `/vision/identify_person` y `/vision/describe_person` no están implementados, y los tópicos usan JSON dentro de `String` en lugar de mensajes propios.
- **Ventana:** necesita OpenCV con interfaz gráfica; se ve a la frecuencia de procesamiento (5 cuadros por segundo por defecto).

## 11. Privacidad de los datos

Los vectores faciales son **datos biométricos sensibles**. Se guardan en `~/.ros/robocup_id/personas.json` (permisos 600), fuera del repositorio. No los subas a GitHub y registra solo a personas que den su consentimiento.

Además, en el repositorio hay archivos versionados que el `.gitignore` ya excluye: `detecciones.json`, `personas_memoria.json` y `yolo11n.pt`. Se sacan del control de versiones con:

```bash
git rm --cached ID_detection/detecciones.json ID_detection/personas_memoria.json ID_detection/yolo11n.pt
```

## 12. Licencias de los modelos

- YOLO11n (Ultralytics): AGPL-3.0, exportado a ONNX.
- YuNet y SFace: OpenCV Zoo.

## 13. Próximos pasos

- [ ] Probar `id_webcam` y `id_realsense` con cámaras y personas reales.
- [ ] Medir falsos positivos y falsos negativos con distintos umbrales, iluminaciones y distancias.
- [ ] Conectar el nodo de micrófono real a `/vision/nombre`.
- [ ] Implementar los servicios `/vision/identify_person` y `/vision/describe_person`.
- [ ] Reemplazar los JSON en `String` por mensajes propios.
- [ ] Compartir la cámara con `postura_vision` (suscribirse a un tópico de imagen en lugar de abrirla).
- [ ] Mejorar el seguimiento cuando dos personas se cruzan.
- [ ] Sacar del repositorio los archivos de datos y el modelo `.pt`.

---

**Estado del proyecto:** paquete ROS 2 Humble con detección, reconocimiento facial, registro por nombre y memoria persistente, de bajo consumo de memoria. Falta la validación con hardware real.
