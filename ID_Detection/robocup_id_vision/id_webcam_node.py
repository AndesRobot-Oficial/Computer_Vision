"""Nodo de identificación con una cámara normal (V4L2)."""
import cv2

from .nodo_base import NodoIdentificacion, ejecutar


class NodoIdWebcam(NodoIdentificacion):

    def __init__(self):
        self.cap = None
        super().__init__('id_webcam')

    def abrir_camara(self):
        indice = self.declare_parameter('indice_camara', 0).value
        self.cap = cv2.VideoCapture(indice)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.ancho)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.alto)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self.cap.isOpened():
            raise RuntimeError(
                f'No pude abrir la cámara {indice}. Revisa `ls /dev/video*`.')

    def leer(self):
        ok, frame = self.cap.read()
        return (frame, None) if ok else (None, None)

    def cerrar_camara(self):
        if self.cap is not None:
            self.cap.release()


def main(args=None):
    ejecutar(NodoIdWebcam, args)
