"""Lógica de visión sin ROS: personas, seguimiento, rostros y memoria.

Todo corre sobre cv2.dnn (sin PyTorch ni Ultralytics) para gastar poca RAM.
"""
import json
import os
from pathlib import Path

import cv2
import numpy as np


def iou(a, b):
    """Intersección sobre unión de dos cajas [x1, y1, x2, y2]."""
    ancho = min(a[2], b[2]) - max(a[0], b[0])
    alto = min(a[3], b[3]) - max(a[1], b[1])
    if ancho <= 0 or alto <= 0:
        return 0.0
    inter = ancho * alto
    union = ((a[2] - a[0]) * (a[3] - a[1])
             + (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return inter / union


class DetectorPersonas:
    """YOLO11n exportado a ONNX (entrada cuadrada fija)."""

    def __init__(self, ruta_modelo, confianza=0.4, lado=320):
        self.red = cv2.dnn.readNetFromONNX(str(ruta_modelo))
        self.confianza = confianza
        self.lado = lado

    def detectar(self, frame):
        """Devuelve una lista de (caja, confianza) de la clase persona."""
        alto, ancho = frame.shape[:2]
        escala = self.lado / max(alto, ancho)
        nw, nh = round(ancho * escala), round(alto * escala)
        dx, dy = (self.lado - nw) // 2, (self.lado - nh) // 2
        lienzo = np.full((self.lado, self.lado, 3), 114, np.uint8)
        lienzo[dy:dy + nh, dx:dx + nw] = cv2.resize(frame, (nw, nh))
        self.red.setInput(cv2.dnn.blobFromImage(lienzo, 1 / 255.0, swapRB=True))
        salida = self.red.forward()[0]          # (84, N): cx, cy, w, h, 80 clases

        puntajes = salida[4]                    # clase 0 = persona
        validos = puntajes >= self.confianza
        if not validos.any():
            return []
        cx, cy, w, h = salida[:4, validos]
        puntajes = puntajes[validos]
        x1 = (cx - w / 2 - dx) / escala
        y1 = (cy - h / 2 - dy) / escala
        cajas = np.stack([x1, y1, w / escala, h / escala], axis=1)
        elegidas = cv2.dnn.NMSBoxes(cajas.tolist(), puntajes.tolist(),
                                    self.confianza, 0.5)
        resultado = []
        for i in np.array(elegidas).reshape(-1):
            x, y, bw, bh = cajas[i]
            caja = [int(max(0, x)), int(max(0, y)),
                    int(min(ancho, x + bw)), int(min(alto, y + bh))]
            if caja[2] > caja[0] and caja[3] > caja[1]:
                resultado.append((caja, float(puntajes[i])))
        return resultado


class Rastreador:
    """Seguimiento por IoU: mucho más liviano que ByteTrack."""

    def __init__(self, iou_min=0.3, max_perdidos=8):
        self.iou_min = iou_min
        self.max_perdidos = max_perdidos
        self.pistas = {}            # track_id -> [caja, cuadros_perdido]
        self.siguiente = 1

    def actualizar(self, detecciones):
        pares = sorted(
            ((iou(p[0], caja), tid, i)
             for tid, p in self.pistas.items()
             for i, (caja, _) in enumerate(detecciones)),
            reverse=True)
        asignada = {}               # índice de detección -> track_id
        usados = set()
        for valor, tid, i in pares:
            if valor < self.iou_min:
                break
            if tid not in usados and i not in asignada:
                asignada[i] = tid
                usados.add(tid)

        for tid in list(self.pistas):
            if tid not in usados:
                self.pistas[tid][1] += 1
                if self.pistas[tid][1] > self.max_perdidos:
                    del self.pistas[tid]

        personas = []
        for i, (caja, conf) in enumerate(detecciones):
            tid = asignada.get(i)
            if tid is None:
                tid = self.siguiente
                self.siguiente += 1
            self.pistas[tid] = [caja, 0]
            personas.append({'track_id': tid, 'box': caja,
                             'confidence': round(conf, 3)})
        return personas


class Rostros:
    """YuNet (detección) + SFace int8 (vector de 128 valores)."""

    def __init__(self, ruta_yunet, ruta_sface):
        self.detector = cv2.FaceDetectorYN.create(
            str(ruta_yunet), '', (320, 320), 0.8, 0.3, 50)
        self.reconocedor = cv2.FaceRecognizerSF.create(str(ruta_sface), '')

    def por_persona(self, frame, personas):
        """{track_id: (vector, área, caja_rostro)}. Una sola pasada de YuNet por cuadro.

        Cada rostro se asigna a una única persona: aquella en cuya parte
        superior cae y cuyo centro horizontal le queda más cerca.
        """
        if not personas:
            return {}
        self.detector.setInputSize((frame.shape[1], frame.shape[0]))
        _, caras = self.detector.detect(frame)
        if caras is None:
            return {}
        elegida = {}
        for cara in caras:
            x, y, w, h = cara[:4]
            if w < 30 or h < 30:
                continue
            cx, cy = x + w / 2, y + h / 2
            candidatas = []
            for p in personas:
                x1, y1, x2, y2 = p['box']
                if x1 <= cx <= x2 and y1 <= cy <= y1 + 0.6 * (y2 - y1):
                    candidatas.append(
                        (abs(cx - (x1 + x2) / 2) / (x2 - x1), p['track_id']))
            if not candidatas:
                continue
            tid = min(candidatas)[1]
            if tid not in elegida or w * h > elegida[tid][1]:
                elegida[tid] = (cara, float(w * h))

        resultado = {}
        for tid, (cara, area) in elegida.items():
            alineada = self.reconocedor.alignCrop(frame, cara)
            vector = self.reconocedor.feature(alineada).reshape(-1)
            norma = np.linalg.norm(vector)
            if np.isfinite(norma) and norma > 0:
                caja = [int(v) for v in cara[:4]]
            resultado[tid] = ((vector / norma).astype(np.float32), area, caja)
        return resultado


class Memoria:
    """IDs, nombres y vectores faciales en un único JSON (escritura atómica)."""

    MAX_MUESTRAS = 20

    def __init__(self, ruta, umbral=0.363):
        self.ruta = Path(ruta).expanduser()
        self.umbral = umbral
        self.personas = {}          # id -> {'nombre', 'muestras': ndarray}
        self.siguiente = 1
        if self.ruta.exists():
            datos = json.loads(self.ruta.read_text(encoding='utf-8'))
            self.siguiente = datos['siguiente_id']
            for pid, p in datos['personas'].items():
                self.personas[int(pid)] = {
                    'nombre': p['nombre'],
                    'muestras': np.array(p['muestras'], np.float32),
                }

    def nombre(self, pid):
        return self.personas[pid]['nombre'] if pid in self.personas else None

    def puntaje(self, vector, pid):
        return float(np.max(self.personas[pid]['muestras'] @ vector))

    def reconocer(self, vectores):
        """{clave: vector} -> {clave: id}, sin repetir un ID en el cuadro."""
        pares = sorted(
            ((self.puntaje(v, pid), clave, pid)
             for clave, v in vectores.items() for pid in self.personas),
            reverse=True)
        resultado = {}
        for valor, clave, pid in pares:
            if valor < self.umbral:
                break
            if clave not in resultado and pid not in resultado.values():
                resultado[clave] = pid
        return resultado

    def registrar(self, nombre, muestras):
        """Devuelve (ok, id, mensaje). Nunca renombra a alguien ya conocido."""
        muestras = np.array(muestras, np.float32)
        mejor, pid = max(
            ((float(np.median([self.puntaje(m, i) for m in muestras])), i)
             for i in self.personas), default=(-1.0, None))
        if mejor >= self.umbral:
            actual = self.personas[pid]['nombre']
            if actual.casefold() != nombre.casefold():
                return False, pid, f'ese rostro ya está registrado como {actual}'
            juntas = np.vstack([self.personas[pid]['muestras'], muestras])
            self.personas[pid]['muestras'] = juntas[-self.MAX_MUESTRAS:]
            mensaje = 'muestras agregadas'
        else:
            pid = self.siguiente
            self.siguiente += 1
            self.personas[pid] = {'nombre': nombre, 'muestras': muestras}
            mensaje = 'persona nueva'
        self.guardar()
        return True, pid, mensaje

    def guardar(self):
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        datos = {
            'siguiente_id': self.siguiente,
            'personas': {
                str(pid): {'nombre': p['nombre'],
                           'muestras': p['muestras'].tolist()}
                for pid, p in self.personas.items()},
        }
        temporal = self.ruta.with_suffix('.tmp')
        descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as archivo:
            json.dump(datos, archivo, ensure_ascii=False)
        temporal.replace(self.ruta)


class Registro:
    """Junta varias muestras de UNA persona después de recibir su nombre."""

    def __init__(self, nombre, ahora, muestras=5, minimo=3, plazo=10.0,
                 separacion=0.3):
        self.nombre = nombre
        self.objetivo = muestras
        self.minimo = minimo
        self.limite = ahora + plazo
        self.separacion = separacion
        self.track = None
        self.muestras = []
        self.ultima = 0.0
        self.solo_conocidos = False

    def alimentar(self, ahora, rostros, identidades, memoria, prioridad):
        """Devuelve None mientras sigue; (ok, id, mensaje) al terminar.

        rostros: {track_id: vector}; prioridad(track_id): mayor = se elige
        primero (el más cercano a la cámara).
        """
        if self.track is None:
            candidatos = [
                t for t in rostros
                if identidades.get(t) is None
                or memoria.nombre(identidades[t]).casefold() == self.nombre.casefold()]
            self.solo_conocidos = bool(rostros) and not candidatos
            if candidatos:
                self.track = max(candidatos, key=prioridad)

        vector = rostros.get(self.track)
        if vector is not None and ahora - self.ultima >= self.separacion:
            # Si el vector no se parece al primero, el track cambió de persona
            if self.muestras and float(self.muestras[0] @ vector) < memoria.umbral:
                self.track, self.muestras = None, []
            else:
                self.muestras.append(vector)
                self.ultima = ahora

        vencido = ahora >= self.limite
        if len(self.muestras) >= self.objetivo or (
                vencido and len(self.muestras) >= self.minimo):
            return memoria.registrar(self.nombre, self.muestras)
        if vencido and self.solo_conocidos:
            return False, None, 'los rostros visibles ya tienen otro nombre'
        if vencido:
            return False, None, ('no logré suficientes tomas de un rostro '
                                 'sin registrar')
        return None


def color_camiseta(frame, caja):
    """Color aproximado del torso en HSV (misma heurística del prototipo)."""
    x1, y1, x2, y2 = caja
    bw, bh = x2 - x1, y2 - y1
    if bw < 18 or bh < 40:
        return 'desconocida'
    recorte = frame[y1 + int(.25 * bh):y1 + int(.53 * bh),
                    x1 + int(.27 * bw):x1 + int(.73 * bw)]
    if recorte.size == 0:
        return 'desconocida'
    H, S, V = cv2.cvtColor(recorte, cv2.COLOR_BGR2HSV).reshape(-1, 3).T
    color = (S >= 55) & (V >= 55)
    mascaras = {
        'negra': V < 55,
        'blanca': (S < 45) & (V >= 190),
        'roja': color & ((H < 9) | (H >= 172)),
        'naranja': color & (H >= 9) & (H < 20),
        'amarilla': color & (H >= 20) & (H < 35),
        'verde': color & (H >= 35) & (H < 85),
        'azul': color & (H >= 85) & (H < 132),
        'morada': color & (H >= 132) & (H < 172),
    }
    conteo = {n: int(np.count_nonzero(m)) for n, m in mascaras.items()}
    conteo['gris'] = H.size - sum(conteo.values())
    return max(conteo, key=conteo.get)
