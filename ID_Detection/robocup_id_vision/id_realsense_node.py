"""Nodo de identificación con Intel RealSense (color + profundidad)."""
import numpy as np
import pyrealsense2 as rs

from .nodo_base import NodoIdentificacion, ejecutar


class NodoIdRealSense(NodoIdentificacion):

    def __init__(self):
        self.pipeline = None
        super().__init__('id_realsense')

    def abrir_camara(self):
        fps = self.declare_parameter('fps_camara', 15).value
        config = rs.config()
        config.enable_stream(rs.stream.color, self.ancho, self.alto,
                             rs.format.bgr8, fps)
        config.enable_stream(rs.stream.depth, self.ancho, self.alto,
                             rs.format.z16, fps)
        pipeline = rs.pipeline()
        perfil = pipeline.start(config)
        self.pipeline = pipeline
        self.escala = perfil.get_device().first_depth_sensor().get_depth_scale()
        self.alinear = rs.align(rs.stream.color)

    def leer(self):
        try:
            cuadros = self.alinear.process(self.pipeline.wait_for_frames(1000))
        except RuntimeError:
            return None, None
        color = cuadros.get_color_frame()
        profundidad = cuadros.get_depth_frame()
        if not color or not profundidad:
            return None, None
        intrinsecos = color.profile.as_video_stream_profile().intrinsics
        frame = np.asanyarray(color.get_data()).copy()
        mapa = np.asanyarray(profundidad.get_data()).copy()
        return frame, (mapa, intrinsecos)

    def completar(self, persona, extra):
        """Distancia (mediana del torso) y posición 3D en el marco óptico."""
        mapa, intrinsecos = extra
        x1, y1, x2, y2 = persona['box']
        bw, bh = x2 - x1, y2 - y1
        zona = mapa[y1 + int(.3 * bh):y1 + int(.55 * bh),
                    x1 + int(.35 * bw):x1 + int(.65 * bw)]
        validos = zona[zona > 0]
        persona['distancia_m'] = None
        persona['posicion_3d_m'] = None
        if validos.size == 0:
            return
        z = float(np.median(validos)) * self.escala
        punto = rs.rs2_deproject_pixel_to_point(
            intrinsecos, [float(c) for c in persona['center_px']], z)
        persona['distancia_m'] = round(z, 3)
        persona['posicion_3d_m'] = [round(float(v), 3) for v in punto]

    def prioridad(self, persona, area):
        """Se registra primero a quien esté más cerca."""
        z = persona.get('distancia_m')
        return (1, -z) if z else (0, area)

    def cerrar_camara(self):
        if self.pipeline is not None:
            self.pipeline.stop()


def main(args=None):
    ejecutar(NodoIdRealSense, args)
