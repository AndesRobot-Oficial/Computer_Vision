# postura_vision

Paquete de **ROS 2 Humble** que detecta si una persona está **de pie** o **sentada** a partir de una cámara (webcam o Intel RealSense), usando **MediaPipe Pose**. Hace parte del trabajo de Visión Computacional del equipo RoboCup@Home.

---

## ¿Qué es y para qué sirve?

`postura_vision` es un único nodo (`detector_postura`) que abre la cámara por sí mismo, estima el esqueleto de la persona y publica en tópicos de ROS 2:

- La **postura** detectada (`De pie`, `Sentado`, `Indeterminado` o `Sin datos`).
- El **ángulo de la cadera** en grados.
- La **imagen anotada** con el esqueleto y la postura sobre el frame.

Sirve para que el robot sepa en qué postura está la persona con la que interactúa (por ejemplo, saber si un invitado está sentado o de pie antes de acercarse o dirigirle una acción), sin depender de otros nodos publicadores de imagen.

---

## ¿Cómo funciona?

1. **Captura**: el nodo abre la fuente de video según el parámetro `fuente`:
   - `webcam`: cámara del computador con `cv2.VideoCapture`.
   - `realsense`: Intel RealSense con `pyrealsense2` (stream de **color**).
2. **Estimación de pose**: cada frame se pasa por `mediapipe.solutions.pose` y se obtienen los landmarks del cuerpo.
3. **Ángulo de cadera**: con los puntos **hombro → cadera → rodilla** de un mismo lado del cuerpo (`right` o `left`) se calcula el ángulo interno en la cadera (0–180°). Un landmark con visibilidad menor a `visibilidad_minima` se descarta.
4. **Clasificación** con dos umbrales:

   | Condición del ángulo | Postura |
   |---|---|
   | `ángulo >= angulo_de_pie_min` (140°) | `De pie` |
   | `ángulo <= angulo_sentado_max` (130°) | `Sentado` |
   | entre ambos umbrales | `Indeterminado` |
   | no hay persona o puntos poco visibles | `Sin datos` |

5. **Publicación** en los tópicos de salida, a la frecuencia `fps`. Solo se escribe un log cuando la postura cambia.

La lógica de ángulo y clasificación viene de `video_prube.py` (prototipo previo sin ROS).

---

## Herramientas y características

- **ROS 2 Humble** (Ubuntu 22.04), paquete `ament_python`
- **Python 3**
- **MediaPipe** (Pose) para la estimación del esqueleto
- **OpenCV** (`cv2`) para captura, dibujo y ventana
- **cv_bridge** para convertir imágenes OpenCV ↔ `sensor_msgs/Image`
- **NumPy**
- **pyrealsense2** (opcional, solo si se usa la RealSense)
- Parámetros configurables por YAML, línea de comandos o launch
- Soporte de webcam y RealSense desde el mismo nodo

---

## Estructura del paquete

```
postura_vision/
├── config/
│   └── params.yaml              # Parámetros por defecto del nodo
├── launch/
│   └── postura.launch.py        # Lanza el nodo con params.yaml
├── postura_vision/
│   ├── __init__.py
│   └── detector_postura.py      # Nodo principal
├── resource/postura_vision
├── package.xml
├── setup.cfg
└── setup.py
```

---

## Requisitos e instalación

### 1. Dependencias

ROS 2 Humble ya instalado y con el entorno cargado. Luego:

```bash
sudo apt install ros-humble-cv-bridge python3-opencv
pip install --user mediapipe numpy
# Solo si vas a usar la RealSense:
pip install --user pyrealsense2
```

> Si `cv_bridge` falla con un error de NumPy, prueba con `pip install --user "numpy<2"`; el `cv_bridge` de Humble está compilado contra NumPy 1.x.

### 2. Compilar

Clona el paquete dentro de `src` de tu workspace y compila:

```bash
cd ~/ros2_humble
git clone <URL_DEL_REPOSITORIO> src/postura_vision
colcon build --packages-select postura_vision
source install/setup.bash
```

---

## Cómo usarlo

### Con launch (usa `config/params.yaml`)

```bash
ros2 launch postura_vision postura.launch.py
```

Con ventana de visualización (requiere pantalla):

```bash
ros2 launch postura_vision postura.launch.py mostrar_ventana:=true
```

### Ejecutando el nodo directamente

Webcam:

```bash
ros2 run postura_vision detector_postura --ros-args -p fuente:=webcam -p indice_camara:=0 -p mostrar_ventana:=true
```

Intel RealSense:

```bash
ros2 run postura_vision detector_postura --ros-args -p fuente:=realsense -p mostrar_ventana:=true
```

> El `launch` solo expone `mostrar_ventana` como argumento. Para cambiar la fuente a RealSense con el launch, agrega `fuente: realsense` en `config/params.yaml` (y vuelve a compilar), o usa `ros2 run` con `-p fuente:=realsense`.

### Ver los resultados

```bash
ros2 topic echo /postura/estado
ros2 topic echo /postura/angulo_cadera
ros2 run rqt_image_view rqt_image_view   # y elegir /postura/imagen_anotada
```

---

## Interfaz ROS 2

**Nodo:** `detector_postura`

### Tópicos publicados

| Tópico | Tipo | Descripción |
|---|---|---|
| `postura/estado` | `std_msgs/String` | `De pie`, `Sentado`, `Indeterminado` o `Sin datos` |
| `postura/angulo_cadera` | `std_msgs/Float32` | Ángulo hombro-cadera-rodilla en grados (solo se publica si se pudo calcular) |
| `postura/imagen_anotada` | `sensor_msgs/Image` | Frame BGR con esqueleto y postura dibujados (`frame_id: camera_color_optical_frame`) |

El nodo **no se suscribe a ningún tópico**: abre la cámara directamente.

### Parámetros

| Parámetro | Por defecto | Descripción |
|---|---|---|
| `fuente` | `webcam` | `webcam` o `realsense` |
| `indice_camara` | `0` | Índice de `/dev/videoN` (solo webcam) |
| `ancho` | `640` | Ancho de la imagen |
| `alto` | `480` | Alto de la imagen |
| `fps` | `30` | Frecuencia de procesamiento |
| `angulo_de_pie_min` | `140.0` | Ángulo mínimo para considerar **de pie** |
| `angulo_sentado_max` | `130.0` | Ángulo máximo para considerar **sentado** |
| `lado` | `right` | Lado del cuerpo que se mide: `right` o `left` |
| `visibilidad_minima` | `0.5` | Visibilidad mínima de un landmark para usarlo |
| `mostrar_ventana` | `true` (en `params.yaml`: `false`) | Muestra una ventana de OpenCV (solo con pantalla) |
| `publicar_imagen_anotada` | `true` | Publica o no la imagen anotada |

---

## Cómo implementarlo en tu propio sistema

- **Consumir la postura**: suscríbete a `postura/estado` desde tu nodo de comportamiento o máquina de estados.

  ```python
  from std_msgs.msg import String

  self.create_subscription(String, 'postura/estado', self.cb_postura, 10)

  def cb_postura(self, msg):
      if msg.data == 'Sentado':
          ...
  ```

- **Ajustar la detección**: modifica `angulo_de_pie_min` y `angulo_sentado_max` en `config/params.yaml` según la posición de la cámara. Mantén `angulo_sentado_max < angulo_de_pie_min`; la zona intermedia queda como `Indeterminado`.
- **Elegir el lado del cuerpo**: usa `lado: left` o `right` según cuál se vea mejor desde la cámara; la persona debe verse de perfil o semiperfil, con hombro, cadera y rodilla visibles.
- **Remapear tópicos / namespace** al lanzar:

  ```bash
  ros2 run postura_vision detector_postura --ros-args -r postura/estado:=/vision/postura
  ```

---

## Notas y limitaciones

- El ángulo se calcula en **2D** sobre la imagen; la RealSense se usa solo para el stream de color (no se usa profundidad en este nodo).
- La precisión depende del ángulo de la cámara y de que hombro, cadera y rodilla sean visibles.
- Detecta una persona a la vez (la que MediaPipe Pose seleccione).
- Con `mostrar_ventana: true` hace falta entorno gráfico; en el robot déjalo en `false`.
- Si la cámara no abre, el nodo registra un error y termina; revisa `ls /dev/video*` y que ninguna otra aplicación esté usando la cámara.

---

## Autor

Juan — Equipo de Visión Computacional, RoboCup@Home.

## Licencia

Apache License 2.0
