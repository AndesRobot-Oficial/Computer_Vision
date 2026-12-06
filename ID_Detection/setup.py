from glob import glob

from setuptools import setup

package_name = 'robocup_id_vision'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
        ('share/' + package_name + '/models', glob('models/*.onnx')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Juan',
    maintainer_email='tu@correo.com',
    description='Identificacion de personas para RoboCup@Home (ROS 2 Humble)',
    license='AGPL-3.0',
    entry_points={
        'console_scripts': [
            'id_webcam = robocup_id_vision.id_webcam_node:main',
            'id_realsense = robocup_id_vision.id_realsense_node:main',
            'nombre_simulado = robocup_id_vision.nombre_simulado_node:main',
        ],
    },
)
