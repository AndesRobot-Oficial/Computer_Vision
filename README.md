# Computer_Vision

Repositorio del equipo de Visión Computacional para RoboCup@Home. Aquí se desarrollan los módulos de percepción del robot: detección de personas, reconocimiento de identidad, estimación de postura, gestos y detección de objetos.

> **Estado general:** los módulos de **reconocimiento de personas** y **estimación de postura** ya están integrados con **ROS 2 Humble** y fueron probados. El dataset de objetos sigue en reorganización, y la detección de gestos y de la bolsa aún no se han iniciado.

---

## 1. Objetivo del equipo

Al finalizar el proyecto, Visión debe ofrecer al resto del sistema las siguientes interfaces ROS 2.

### Interfaces

| Interfaz | Tipo | Dirección | Descripción | Estado |
|---|---|---|---|---|
| `/vision/nombre` | Tópico | Suscribe | Nombre oído por el micrófono (`std_msgs/String`) | ✅ Implementado |
| `/vision/persons` | Tópico | Publica | Personas detectadas, su posición e identidad (JSON dentro de `String`) | ✅ Implementado |
| `/vision/faces` | Tópico | Publica | Identidad de los rostros reconocidos (JSON dentro de `String`) | ✅ Implementado |
| `/vision/registro` | Tópico | Publica | Resultado de cada registro de persona nueva | ✅ Implementado |
| `/vision/imagen_anotada` | Tópico | Publica | Imagen con las detecciones dibujadas (solo si hay suscriptores) | ✅ Implementado |
| `postura/estado` | Tópico | Publica | Postura: `De pie`, `Sentado`, `Indeterminado` o `Sin datos` | ✅ Implementado |
| `postura/angulo_cadera` | Tópico | Publica | Ángulo hombro-cadera-rodilla en grados | ✅ Implementado |
| `postura/imagen_anotada` | Tópico | Publica | Imagen con el esqueleto y la postura | ✅ Implementado |
| `/vision/gestures` | Tópico | Publica | Gestos detectados: saludo, señalar, etc. | ⏳ Pendiente |
| `/vision/identify_person` | Servicio | Ofrece | ¿Quién es esta persona? |  ✅ Implementado  |
| `/vision/describe_person` | Servicio | Ofrece | Describir un atributo visual: ropa, color |  ✅ Implementado  |
| `/vision/detect_bag` | Servicio | Ofrece | Ubicar la bolsa para la entrega |  ✅ Implementado  |

> Los tópicos de postura no llevan el prefijo `/vision`. Se pueden remapear al lanzar, por ejemplo `-r postura/estado:=/vision/postura`.

### Nodos

| Nodo | Paquete | Función | Estado |
|---|---|---|---|
| `id_webcam` | `robocup_id_vision` | Detección, seguimiento y reconocimiento facial con cámara normal | ✅ Funcional |
| `id_realsense` | `robocup_id_vision` | Lo mismo con Intel RealSense, más distancia y posición 3D | ✅ Funcional |
| `nombre_simulado` | `robocup_id_vision` | Simula el micrófono enviando nombres a `/vision/nombre` | ✅ Funcional |
| `detector_postura` | `postura_vision` | Clasificación de postura (de pie / sentado) | ✅ Funcional |
| `gesture_node` | — | Detección de gestos | ✅ Funcional |
| `object_detector_node` | — | Detección de objetos con el modelo del dataset | ✅ Funcional |

> Los nodos previstos `person_detector_node` y `face_recognition_node` se unificaron en `id_webcam` / `id_realsense`.

---

## 2. Estado actual de los módulos

| Módulo | Estado | ROS 2 Humble | Documentación |
|---|---|---|---|
| Dataset de objetos | Mejorado, en reorganización; aún sin reentrenar | No aplica | [README del dataset](Dataset/README.md) |
| Código del dataset con RealSense y garra (`code_dataset/`) | `detect.py` funciona; `gripper_controller.py` sin probar | Scripts de Python, sin nodo | [README del dataset](Dataset/README.md) |
| Reconocimiento de personas (`robocup_id_vision`) | Funcional, con memoria persistente | ✅ Integrado y probado | [README del módulo](ID_Detection/README.md) |
| Estimación de postura (`postura_vision`) | Funcional | ✅ Integrado y probado | [README del módulo](Pose_Estimated/README.md) |

---

## 3. Avances por módulo

### 3.1. Dataset de objetos

Se mejoró de forma importante la calidad de las anotaciones y se está alineando con el **Rulebook RoboCup@Home 2027** (borrador).

- La clase genérica `cutlery` se dividió en `spoon`, `fork` y `knife`, porque la prueba de *Pick and Place* exige distinguir cada cubierto.
- Se corrigieron cajas, se agregaron las que faltaban y se retiraron utensilios que no son cubiertos (espátulas, cucharones, etc.).
- Se desarrolló **RoboCup Annotator**, una herramienta local en Python para corregir anotaciones COCO JSON de forma rápida, con filtros de revisada, modificada, sospechosa y excluida.
- Resultado en Roboflow: de 668 anotaciones en `cutlery` se pasó a 851 anotaciones de cubiertos separadas por clase (`spoon` 185, `fork` 371, `knife` 289 y 6 por reasignar).
- Línea base actual: `corregido1_yolo11n` (YOLO11n, 640×640), con mAP50 de 0.841 en el modelo completo. Aún no se reentrena con las clases nuevas.

**Código con RealSense y garra (`code_dataset/`)**, por Juan Avendaño:

- `detect.py`: usa solo la RealSense y el modelo entrenado para detectar objetos y entregar su distancia en los 3 ejes (X, Y, Z). Funciona.
- `gripper_controller.py`: une `detect.py` con el control de la garra. **Aún no está probado y no debe usarse con el robot hasta validarlo.**
- `models/`: modelo de prueba para ejecutar el código; se reemplazará al reentrenar.

Detalles completos, criterios de anotación y pendientes en el **[README del dataset](Dataset/README.md)**.

### 3.2. Reconocimiento de personas (`robocup_id_vision`)

Paquete de ROS 2 Humble que detecta personas, las sigue, reconoce su rostro y les asigna un **ID persistente** a partir del nombre que llega por `/vision/nombre` (micrófono o simulador).

- **Detección:** YOLO11n en ONNX (320 px) con un rastreador por solapamiento (IoU) que da `track_id` temporales.
- **Color de la camiseta:** estimado con una heurística HSV sobre una región del torso.
- **Reconocimiento facial:** YuNet detecta el rostro y SFace (int8) genera vectores de 128 valores, comparados por similitud coseno (umbral `0.363`).
- **Registro:** al llegar un nombre, toma 5 muestras del rostro y asigna un ID nuevo. La memoria se guarda en disco y se recuerda al reiniciar.
- **RealSense:** `id_realsense` agrega la distancia en metros y la posición 3D de cada persona.
- **Consumo:** unos 215 MB con la webcam, frente a ~1056 MB del prototipo original.

Limitaciones conocidas: los `track_id` no son identidades permanentes (la identidad la da el rostro), YOLO a 320 px puede perder personas lejanas, y el umbral facial aún debe validarse con distintas iluminaciones y distancias.

Instalación, uso y detalles en el **[README del módulo](ID_Detection/README.md)**.

### 3.3. Estimación de postura (`postura_vision`)

Paquete de ROS 2 Humble con el nodo `detector_postura`, que determina si una persona está **de pie o sentada** con webcam o Intel RealSense.

- **Tecnología:** MediaPipe Pose.
- **Método:** se calcula el ángulo hombro → cadera → rodilla de un lado del cuerpo. Con `140°` o más es `De pie`, con `130°` o menos es `Sentado`, y entre ambos umbrales es `Indeterminado`. Los umbrales se ajustan en `config/params.yaml`.
- **Fuente de video:** el nodo abre la cámara por sí mismo, con el parámetro `fuente` (`webcam` o `realsense`).

Limitaciones conocidas: el ángulo se calcula en 2D (la RealSense solo aporta el color, no la profundidad), la persona debe verse de perfil o semiperfil con hombro, cadera y rodilla visibles, y solo detecta una persona a la vez.

Instalación, uso y parámetros en el **[README del módulo](Pose_Estimated/README.md)**.

---

## 4. Hoja de ruta

**Completado**

- [x] Escribir el README de estimación de postura.
- [x] Convertir el reconocimiento de personas y la estimación de postura en nodos `rclpy`.
- [x] Publicar los tópicos de personas, rostros, registro e imagen anotada.
- [x] Publicar los tópicos de postura.
- [x] Pasar el reconocimiento de personas a ejecución sin PyTorch ni Ultralytics (ONNX + `cv2.dnn`).
- [x] Agregar memoria persistente de identidades.


---

## 5. Estructura del repositorio

```text
Computer_Vision/
├── Dataset/          # Dataset, RoboCup Annotator y code_dataset/ (RealSense + garra)
├── ID_Detection/     # Paquete robocup_id_vision: personas, rostros e ID persistente
├── Pose_Estimated/   # Paquete postura_vision: clasificación de postura (de pie / sentado)
└── README.md
```

---

## 6. Privacidad de datos

Los vectores faciales y las fotografías de personas son **datos biométricos sensibles**. No deben subirse a este repositorio, y solo se debe registrar a personas que den su consentimiento.

- La memoria de identidades se guarda **fuera del repositorio**, en `~/.ros/robocup_id/personas.json` (permisos 600).
- El `.gitignore` ya excluye `detecciones.json`, `personas_memoria.json` y `yolo11n.pt`, pero esos archivos siguen versionados. Para sacarlos del control de versiones:

```bash
git rm --cached ID_Detection/detecciones.json ID_Detection/personas_memoria.json ID_Detection/yolo11n.pt
```

---

## 7. Licencias

- YOLO11n (Ultralytics): AGPL-3.0, usado en formato ONNX.
- YuNet y SFace: OpenCV Zoo.
- `postura_vision`: Apache License 2.0.

---

## 8. Equipo

Equipo de Visión Computacional, RoboCup@Home: Alejandra Pencue, Juan Diego, Valentina, Piero Vilcapoma, Torres, Angelica, Manuel y Juan Avendaño.
