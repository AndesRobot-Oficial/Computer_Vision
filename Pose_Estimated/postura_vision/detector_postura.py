#!/usr/bin/env python3
"""Nodo ROS 2 (Humble): postura de pie / sentado con MediaPipe.

Abre la cámara él mismo:
  fuente:=webcam     -> cámara del computador (cv2.VideoCapture)
  fuente:=realsense  -> Intel RealSense (pyrealsense2, stream de color)

Publica: postura/estado (String), postura/angulo_cadera (Float32),
         postura/imagen_anotada (Image)
"""
import math

import cv2
import mediapipe as mp
import numpy as np
import rclpy
from cv_bridge import CvBridge
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_msgs.msg import Float32, String

mp_pose = mp.solutions.pose


# --- Funciones (tu lógica de video_prube.py) ---

def calcular_angulo(a, b, c):
    """Ángulo interno en 'b' formado por b->a y b->c (0-180 grados)."""
    if None in a or None in b or None in c:
        return None
    ang_a = math.atan2(a[1] - b[1], a[0] - b[0])
    ang_c = math.atan2(c[1] - b[1], c[0] - b[0])
    angulo = abs(math.degrees(ang_a - ang_c))
    if angulo > 180:
        angulo = 360 - angulo
    return angulo


def clasificar_postura(angulo, de_pie_min, sentado_max):
    if angulo is None:
        return 'Sin datos'
    if angulo >= de_pie_min:
        return 'De pie'
    if angulo <= sentado_max:
        return 'Sentado'
    return 'Indeterminado'


def points_line(first, second, image):
    cv2.circle(image, first, 5, (255, 0, 0), -1)
    cv2.circle(image, second, 5, (255, 0, 0), -1)
    cv2.line(image, first, second, (255, 255, 255), 2)


def dibujar_texto(image, texto, posicion):
    cv2.putText(image, texto, posicion, cv2.FONT_HERSHEY_SIMPLEX,
                0.8, (0, 255, 0), 2)


# --- Nodo ---

class DetectorPostura(Node):
    def __init__(self):
        super().__init__('detector_postura')   # <- nombre del NODO

        # Fuente de imagen
        self.declare_parameter('fuente', 'webcam')        # webcam | realsense
        self.declare_parameter('indice_camara', 0)        # /dev/video0 (solo webcam)
        self.declare_parameter('ancho', 640)
        self.declare_parameter('alto', 480)
        self.declare_parameter('fps', 30)
        # Detección
        self.declare_parameter('angulo_de_pie_min', 140.0)
        self.declare_parameter('angulo_sentado_max', 130.0)
        self.declare_parameter('lado', 'right')           # right | left
        self.declare_parameter('visibilidad_minima', 0.5)
        # Salida
        self.declare_parameter('mostrar_ventana', True)
        self.declare_parameter('publicar_imagen_anotada', True)

        self.bridge = CvBridge()
        self.pose = mp_pose.Pose(static_image_mode=False,
                                 min_detection_confidence=0.5,
                                 min_tracking_confidence=0.5)
        self.ultima_postura = None
        self.cap = None            # webcam
        self.rs_pipeline = None    # realsense

        self.pub_estado = self.create_publisher(String, 'postura/estado', 10)
        self.pub_angulo = self.create_publisher(Float32, 'postura/angulo_cadera', 10)
        self.pub_imagen = self.create_publisher(Image, 'postura/imagen_anotada', 10)

        self.abierta = self._abrir_fuente()
        if self.abierta:
            fps = float(self.get_parameter('fps').value)
            self.create_timer(1.0 / fps, self.procesar_frame)

    # --- Apertura de la cámara ---

    def _abrir_fuente(self):
        fuente = self.get_parameter('fuente').value
        ancho = int(self.get_parameter('ancho').value)
        alto = int(self.get_parameter('alto').value)
        fps = int(self.get_parameter('fps').value)

        if fuente == 'webcam':
            indice = int(self.get_parameter('indice_camara').value)
            self.cap = cv2.VideoCapture(indice)
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, ancho)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, alto)
            if not self.cap.isOpened():
                self.get_logger().error(
                    f'No pude abrir la webcam {indice}. Revisa `ls /dev/video*` '
                    'y que ninguna otra app la esté usando.')
                return False
            self.get_logger().info(f'Webcam {indice} abierta')
            return True

        if fuente == 'realsense':
            try:
                import pyrealsense2 as rs
            except ImportError:
                self.get_logger().error(
                    'Falta pyrealsense2. Instala con: pip install --user pyrealsense2')
                return False
            try:
                self.rs_pipeline = rs.pipeline()
                cfg = rs.config()
                cfg.enable_stream(rs.stream.color, ancho, alto, rs.format.bgr8, fps)
                self.rs_pipeline.start(cfg)
            except RuntimeError as e:
                self.get_logger().error(f'No pude iniciar la RealSense: {e}')
                self.rs_pipeline = None
                return False
            self.get_logger().info('RealSense iniciada (stream de color)')
            return True

        self.get_logger().error(f'fuente "{fuente}" no válida (usa webcam o realsense)')
        return False

    def _leer_frame(self):
        if self.cap is not None:
            ok, frame = self.cap.read()
            return frame if ok else None
        try:
            frames = self.rs_pipeline.wait_for_frames(2000)
        except RuntimeError:
            return None
        color = frames.get_color_frame()
        if not color:
            return None
        return np.asanyarray(color.get_data()).copy()

    # --- Procesamiento ---

    def _punto(self, results, parte, ancho, alto, vis_min):
        lm = results.pose_landmarks.landmark[parte.value]
        if lm.visibility < vis_min:
            return None, None
        return int(lm.x * ancho), int(lm.y * alto)

    def procesar_frame(self):
        frame = self._leer_frame()
        if frame is None:
            self.get_logger().warn('No llegó frame de la cámara')
            return

        alto, ancho, _ = frame.shape
        de_pie_min = self.get_parameter('angulo_de_pie_min').value
        sentado_max = self.get_parameter('angulo_sentado_max').value
        lado = self.get_parameter('lado').value.upper()
        vis_min = self.get_parameter('visibilidad_minima').value

        results = self.pose.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

        angulo = None
        postura = 'Sin datos'
        if results.pose_landmarks is not None:
            L = mp_pose.PoseLandmark
            hombro = self._punto(results, getattr(L, f'{lado}_SHOULDER'), ancho, alto, vis_min)
            cadera = self._punto(results, getattr(L, f'{lado}_HIP'), ancho, alto, vis_min)
            rodilla = self._punto(results, getattr(L, f'{lado}_KNEE'), ancho, alto, vis_min)

            angulo = calcular_angulo(hombro, cadera, rodilla)
            postura = clasificar_postura(angulo, de_pie_min, sentado_max)

            if angulo is not None:
                points_line(hombro, cadera, frame)
                points_line(cadera, rodilla, frame)
                dibujar_texto(frame, f'{postura} ({angulo:.1f} grados)', (30, 50))

        self.pub_estado.publish(String(data=postura))
        if angulo is not None:
            self.pub_angulo.publish(Float32(data=float(angulo)))

        if self.get_parameter('publicar_imagen_anotada').value:
            msg = self.bridge.cv2_to_imgmsg(frame, 'bgr8')
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = 'camera_color_optical_frame'
            self.pub_imagen.publish(msg)

        if postura != self.ultima_postura:
            txt = f'{angulo:.1f}°' if angulo is not None else 'n/a'
            self.get_logger().info(f'Postura: {postura} (ángulo cadera: {txt})')
            self.ultima_postura = postura

        if self.get_parameter('mostrar_ventana').value:
            cv2.imshow('Deteccion de Postura - MediaPipe', frame)
            cv2.waitKey(1)

    def destroy_node(self):
        if self.cap is not None:
            self.cap.release()
        if self.rs_pipeline is not None:
            try:
                self.rs_pipeline.stop()
            except RuntimeError:
                pass
        self.pose.close()
        cv2.destroyAllWindows()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    nodo = DetectorPostura()
    try:
        if nodo.abierta:
            rclpy.spin(nodo)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        nodo.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
