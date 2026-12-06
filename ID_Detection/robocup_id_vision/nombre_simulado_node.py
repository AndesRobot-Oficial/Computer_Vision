"""Simula el nodo de micrófono: escribes la frase y publica el nombre."""
import re

import rclpy
from std_msgs.msg import String

PREFIJO = re.compile(
    r'^\s*(?:hola[,.]?\s+)?(?:me\s+llamo|mi\s+nombre\s+es|yo\s+soy|soy)\s+',
    re.IGNORECASE)


def extraer_nombre(frase):
    """'Hola, me llamo Ana.' -> 'Ana'."""
    return ' '.join(PREFIJO.sub('', frase).strip(' .,!¡?¿').split())


def main(args=None):
    rclpy.init(args=args)
    nodo = rclpy.create_node('nombre_simulado')
    publicador = nodo.create_publisher(String, '/vision/nombre', 10)
    print('Escribe lo que "oiría" el micrófono (ej: me llamo Ana). Ctrl+C sale.')
    try:
        while rclpy.ok():
            nombre = extraer_nombre(input('> '))
            if not nombre:
                continue
            if publicador.get_subscription_count() == 0:
                print('Aviso: ningún nodo de identificación está escuchando.')
            publicador.publish(String(data=nombre))
            print(f'Publicado: {nombre}')
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        nodo.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
