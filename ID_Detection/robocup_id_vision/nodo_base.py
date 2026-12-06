"""Parte común de los dos nodos de identificación."""
import array
import json
import os
import unicodedata
from pathlib import Path

import cv2
import rclpy
from ament_index_python.packages import get_package_share_directory
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_msgs.msg import String

from .nucleo import (DetectorPersonas, Memoria, Rastreador, Registro, Rostros,
                     color_camiseta)

FALLOS_PARA_OLVIDAR = 10
SEGUNDOS_AVISO = 6.0
VENTANA = 'Identificacion RoboCup'
VERDE, NARANJA, AMARILLO = (0, 200, 0), (0, 140, 255), (0, 255, 255)


def sin_tildes(texto):
    """cv2.putText no dibuja tildes ni ñ."""
    plano = unicodedata.normalize('NFKD', texto)
    return plano.encode('ascii', 'ignore').decode()


def escribir(frame, texto, x, y, color):
    """Texto con fondo negro para que se lea sobre cualquier imagen."""
    texto = sin_tildes(texto)
    (ancho, alto), base = cv2.getTextSize(texto, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    x = max(0, min(x, frame.shape[1] - ancho - 4))
    y = max(alto + 4, min(y, frame.shape[0] - base - 2))
    cv2.rectangle(frame, (x, y - alto - 4), (x + ancho + 4, y + base), (0, 0, 0), -1)
    cv2.putText(frame, texto, (x + 2, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                color, 1, cv2.LINE_AA)


class NodoIdentificacion(Node):
    """Las subclases solo abren la cámara, leen cuadros y la cierran."""

    def __init__(self, nombre_nodo):
        super().__init__(nombre_nodo)
        version = tuple(int(v) for v in cv2.__version__.split('.')[:2])
        if version < (4, 8):
            raise RuntimeError(
                f'OpenCV {cv2.__version__} es muy viejo; se necesita >= 4.8 '
                '(ver README del paquete).')

        modelos = Path(get_package_share_directory('robocup_id_vision')) / 'models'
        self.ancho = self.declare_parameter('ancho', 640).value
        self.alto = self.declare_parameter('alto', 480).value
        frecuencia = self.declare_parameter('frecuencia', 5.0).value
        confianza = self.declare_parameter('confianza', 0.4).value
        umbral = self.declare_parameter('umbral_rostro', 0.363).value
        hilos = self.declare_parameter('hilos', 2).value
        ruta = self.declare_parameter(
            'archivo_memoria', '~/.ros/robocup_id/personas.json').value
        self.mostrar = self.declare_parameter('mostrar_ventana', True).value
        if self.mostrar and not (os.environ.get('DISPLAY')
                                 or os.environ.get('WAYLAND_DISPLAY')):
            self.get_logger().warn('No hay pantalla: sigo sin ventana')
            self.mostrar = False
        self.aviso = None           # (texto, color, hasta cuándo)

        cv2.setNumThreads(hilos)
        self.detector = DetectorPersonas(modelos / 'yolo11n.onnx', confianza)
        self.rostros = Rostros(
            modelos / 'face_detection_yunet_2023mar.onnx',
            modelos / 'face_recognition_sface_2021dec_int8.onnx')
        self.memoria = Memoria(ruta, umbral)
        self.rastreador = Rastreador()
        self.identidades = {}       # track_id -> id de persona
        self.fallos = {}
        self.registro = None

        self.pub_personas = self.create_publisher(String, '/vision/persons', 10)
        self.pub_rostros = self.create_publisher(String, '/vision/faces', 10)
        self.pub_registro = self.create_publisher(String, '/vision/registro', 10)
        self.pub_imagen = self.create_publisher(Image, '/vision/imagen_anotada', 1)
        self.create_subscription(String, '/vision/nombre', self.al_recibir_nombre, 10)

        self.abrir_camara()
        self.create_timer(1.0 / frecuencia, self.procesar)
        recordadas = ', '.join(
            f'ID {i}: {p["nombre"]}' for i, p in self.memoria.personas.items())
        self.get_logger().info(f'Listo. Recuerdo a: {recordadas or "nadie aun"}')

    # --- A implementar en cada nodo ---

    def abrir_camara(self):
        raise NotImplementedError

    def leer(self):
        """Devuelve (frame_bgr, extra) o (None, None)."""
        raise NotImplementedError

    def completar(self, persona, extra):
        """Agrega datos propios del sensor (p. ej. profundidad)."""

    def cerrar_camara(self):
        raise NotImplementedError

    # --- Común ---

    def ahora(self):
        return self.get_clock().now().nanoseconds / 1e9

    def al_recibir_nombre(self, msg):
        nombre = ' '.join(msg.data.split())[:40]
        if not nombre:
            return
        self.registro = Registro(nombre, self.ahora())
        self.get_logger().info(f'Nombre recibido: {nombre}. Mira a la cámara.')

    def procesar(self):
        frame, extra = self.leer()
        if frame is None:
            self.get_logger().warn('No llegó imagen de la cámara',
                                   throttle_duration_sec=5.0)
            self.revisar_registro({}, [])
            return

        personas = self.rastreador.actualizar(self.detector.detectar(frame))
        for p in personas:
            x1, y1, x2, y2 = p['box']
            p['center_px'] = [(x1 + x2) // 2, (y1 + y2) // 2]
            p['camiseta'] = color_camiseta(frame, p['box'])
            self.completar(p, extra)

        caras = self.rostros.por_persona(frame, personas)
        vectores = {t: c[0] for t, c in caras.items()}
        self.actualizar_identidades(vectores)
        areas = {t: c[1] for t, c in caras.items()}
        self.revisar_registro(vectores, personas, areas)

        for p in personas:
            p['person_id'] = self.identidades.get(p['track_id'])
            p['nombre'] = self.memoria.nombre(p['person_id'])

        self.publicar(personas, vectores)
        self.dibujar(frame, personas, caras)

    def actualizar_identidades(self, vectores):
        reconocidos = self.memoria.reconocer(vectores)
        for track in vectores:
            if track in reconocidos:
                pid = reconocidos[track]
                for otro, valor in list(self.identidades.items()):
                    if valor == pid and otro != track:
                        del self.identidades[otro]
                self.identidades[track] = pid
                self.fallos[track] = 0
            else:
                # Un cuadro malo no borra la identidad; varios seguidos sí
                self.fallos[track] = self.fallos.get(track, 0) + 1
                if self.fallos[track] >= FALLOS_PARA_OLVIDAR:
                    self.identidades.pop(track, None)
        for tabla in (self.identidades, self.fallos):
            for track in list(tabla):
                if track not in self.rastreador.pistas:
                    del tabla[track]

    def prioridad(self, persona, area):
        """Quién se registra si hay varios: por defecto, el rostro más grande."""
        return area

    def revisar_registro(self, vectores, personas, areas=None):
        if self.registro is None:
            return
        por_track = {p['track_id']: p for p in personas}
        resultado = self.registro.alimentar(
            self.ahora(), vectores, self.identidades, self.memoria,
            lambda t: self.prioridad(por_track[t], areas[t]))
        if resultado is None:
            return
        ok, pid, mensaje = resultado
        if ok:
            self.identidades[self.registro.track] = pid
            self.fallos[self.registro.track] = 0
        estado = {'ok': ok, 'person_id': pid,
                  'nombre': self.registro.nombre, 'mensaje': mensaje}
        texto = json.dumps(estado, ensure_ascii=False)
        self.pub_registro.publish(String(data=texto))
        self.get_logger().info(f'Registro: {texto}')
        if ok:
            aviso = (f'Guardado: {self.registro.nombre} es ID {pid} ({mensaje})', VERDE)
        else:
            aviso = (f'No se registro a {self.registro.nombre}: {mensaje}', NARANJA)
        self.aviso = (*aviso, self.ahora() + SEGUNDOS_AVISO)
        self.registro = None

    def publicar(self, personas, vectores):
        self.pub_personas.publish(
            String(data=json.dumps(personas, ensure_ascii=False)))
        caras = [{'track_id': p['track_id'], 'person_id': p['person_id'],
                  'nombre': p['nombre']}
                 for p in personas if p['track_id'] in vectores]
        self.pub_rostros.publish(
            String(data=json.dumps(caras, ensure_ascii=False)))

    def dibujar_estado(self, frame):
        """Arriba: a quién recuerda. Abajo: qué está pasando con el registro."""
        recordadas = ', '.join(
            f'{i}:{p["nombre"]}' for i, p in list(self.memoria.personas.items())[-5:])
        escribir(frame, f'Memoria ({len(self.memoria.personas)}): '
                 f'{recordadas or "vacia"}', 4, 18, (255, 255, 255))
        abajo = frame.shape[0] - 8
        if self.registro is not None:
            texto = (f'Registrando a {self.registro.nombre}: mira a la camara'
                     if self.registro.track is not None else
                     f'{self.registro.nombre}: busco un rostro sin registrar')
            escribir(frame, texto, 4, abajo, AMARILLO)
        elif self.aviso is not None and self.ahora() < self.aviso[2]:
            escribir(frame, self.aviso[0], 4, abajo, self.aviso[1])
        else:
            escribir(frame, 'Esperando un nombre...', 4, abajo, (200, 200, 200))

    def dibujar(self, frame, personas, caras):
        # Solo se gasta memoria en la imagen si alguien la está mirando
        suscrito = self.pub_imagen.get_subscription_count() > 0
        if not (suscrito or self.mostrar):
            return
        for p in personas:
            track, pid = p['track_id'], p['person_id']
            x1, y1, x2, y2 = p['box']
            color = VERDE if pid else NARANJA
            etiqueta = f"{p['nombre']} | ID {pid}" if pid else 'Desconocido'
            if self.registro is not None and self.registro.track == track:
                color = AMARILLO
                etiqueta = (f'Registrando {self.registro.nombre} '
                            f'{len(self.registro.muestras)}/{self.registro.objetivo}')
            if p.get('distancia_m'):
                etiqueta += f" | {p['distancia_m']:.1f} m"
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            if track in caras:
                x, y, w, h = caras[track][2]
                cv2.rectangle(frame, (x, y), (x + w, y + h), color, 1)
            escribir(frame, etiqueta, x1, y1 - 6, color)
        self.dibujar_estado(frame)
        if suscrito:
            msg = Image()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = 'camera_color_optical_frame'
            msg.height, msg.width = frame.shape[:2]
            msg.encoding = 'bgr8'
            msg.step = msg.width * 3
            msg.data = array.array('B', frame.tobytes())
            self.pub_imagen.publish(msg)
        if self.mostrar:
            try:
                cv2.imshow(VENTANA, frame)
                cv2.waitKey(1)
            except cv2.error:
                self.get_logger().warn('Este OpenCV no puede abrir ventanas')
                self.mostrar = False


def ejecutar(clase, args=None):
    rclpy.init(args=args)
    nodo = None
    try:
        nodo = clase()
        rclpy.spin(nodo)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if nodo is not None:
            nodo.cerrar_camara()
            nodo.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
