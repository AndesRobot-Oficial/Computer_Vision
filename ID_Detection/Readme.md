# RoboCup Vision: identificación de personas (ROS 2 Humble)

Paquete `robocup_id_vision`: detecta personas, las sigue, reconoce su rostro y les asigna un ID persistente a partir del nombre que llega desde otro nodo (el micrófono, o un simulador).

> **Estado:** funcional. Probado en ROS 2 Humble: detecta personas, reconoce rostros, asigna el ID a partir del nombre recibido y lo recuerda al reiniciar.

## 1. Qué hace

1. Detecta personas (YOLO11n en ONNX) y les asigna un `track_id` temporal.
2. Detecta el rostro de cada persona (YuNet) y calcula un vector de 128 valores (SFace int8).
3. Compara ese vector con los registrados (similitud coseno) y muestra el nombre y el ID.
4. Cuando llega un nombre por `/vision/nombre`, toma varias muestras del rostro de la persona sin registrar y le asigna un ID nuevo. La memoria se guarda en disco y se recuerda al reiniciar.
5. Muestra en una ventana en vivo lo que ve la cámara, a quién reconoce y el progreso del registro.

## 2. Los tres nodos

El paquete tiene tres ejecutables. Los dos primeros son alternativos (según la cámara) y el tercero simula el micrófono.

| Ejecutable | Para qué sirve | Cámara |
|---|---|---|
| `id_webcam` | Identifica personas con una cámara normal | Webcam USB o integrada |
| `id_realsense` | Lo mismo, y además da distancia y posición 3D | Intel RealSense |
| `nombre_simulado` | Simula el nodo del micrófono enviando nombres | Ninguna |

Solo un programa puede abrir una cámara a la vez: lanza `id_webcam` **o** `id_realsense`, no ambos.

### 2.1. `id_webcam`: identificación con cámara normal

**Para qué sirve:** detectar a las personas frente a la cámara, reconocer a las ya registradas y registrar a las nuevas cuando llega un nombre.

**Cómo funciona**, en cada cuadro (5 por segundo por defecto):

1. Lee una imagen de la cámara.
2. YOLO11n detecta a las personas y un rastreador por solapamiento les da un `track_id` temporal.
3. Calcula el color aproximado de la camiseta de cada persona.
4. YuNet busca los rostros y SFace genera el vector de cada uno. Cada rostro se asigna a una sola persona.
5. Compara cada vector con la memoria. Si supera el umbral, la persona queda identificada con su nombre e ID.
6. Si hay un registro en curso (llegó un nombre), suma una muestra del rostro sin registrar.
7. Publica los resultados, dibuja la ventana y, al terminar un registro, guarda la memoria en disco.

**Cómo usarlo:**

```bash
ros2 launch robocup_id_vision webcam.launch.py
ros2 launch robocup_id_vision webcam.launch.py ventana:=false     # sin ventana
ros2 run robocup_id_vision id_webcam --ros-args -p indice_camara:=2   # otra cámara
```

Parámetros propios: `indice_camara` (0 por defecto, es `/dev/video0`). Los demás están en la sección 7.

### 2.2. `id_realsense`: identificación con Intel RealSense

**Para qué sirve:** hace lo mismo que `id_webcam` y además mide a qué distancia está cada persona y dónde se encuentra en el espacio, útil para que el robot se dirija hacia ella.

**Cómo funciona:** igual que `id_webcam`, pero lee imagen de color y de profundidad alineadas. Para cada persona toma la mediana de la profundidad en la zona del torso y calcula:

- `distancia_m`: distancia a la cámara en metros.
- `posicion_3d_m`: posición `[x, y, z]` en metros en el marco óptico de la cámara.

Si hay varias personas sin registrar cuando llega un nombre, se registra a la **más cercana**. Si la profundidad no es válida en esa zona, ambos campos salen como `null`.

**Cómo usarlo:**

```bash
pip install --user pyrealsense2      # una sola vez
ros2 launch robocup_id_vision realsense.launch.py
```

Parámetro propio: `fps_camara` (15 por defecto).

### 2.3. `nombre_simulado`: micrófono simulado

**Para qué sirve:** reemplaza al nodo de micrófono mientras no está conectado. Es el que le dice al nodo de identificación cómo se llama la persona que tiene delante.

**Cómo funciona:** lee frases del teclado, extrae el nombre y lo publica en `/vision/nombre`. Reconoce `me llamo Ana`, `mi nombre es Ana`, `soy Ana`, `hola, yo soy Ana` o solo `Ana`. Avisa si ningún nodo de identificación está escuchando.

**Cómo usarlo:**

```bash
ros2 run robocup_id_vision nombre_simulado
> me llamo Ana
Publicado: Ana
```

Con la persona frente a la cámara, el nodo de identificación empieza a juntar muestras y, al terminar, publica el resultado en `/vision/registro`.

**Para conectar el micrófono real:** basta con que su nodo publique un `std_msgs/String` con el nombre en `/vision/nombre`. No hay que cambiar nada en el nodo de identificación.

### 2.4. Cómo se conectan

```
micrófono (o nombre_simulado) --/vision/nombre--> id_webcam / id_realsense
                                                       |
            /vision/persons  /vision/faces  /vision/registro  /vision/imagen_anotada
```

### 2.5. Estructura del código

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

- [ ] Medir falsos positivos y falsos negativos con distintos umbrales, iluminaciones y distancias.
- [ ] Conectar el nodo de micrófono real a `/vision/nombre`.
- [ ] Implementar los servicios `/vision/identify_person` y `/vision/describe_person`.
- [ ] Reemplazar los JSON en `String` por mensajes propios.
- [ ] Compartir la cámara con `postura_vision` (suscribirse a un tópico de imagen en lugar de abrirla).
- [ ] Mejorar el seguimiento cuando dos personas se cruzan.
- [ ] Sacar del repositorio los archivos de datos y el modelo `.pt`.

---

**Estado del proyecto:** funcional. Paquete ROS 2 Humble con detección, reconocimiento facial, registro por nombre y memoria persistente, de bajo consumo de memoria.
