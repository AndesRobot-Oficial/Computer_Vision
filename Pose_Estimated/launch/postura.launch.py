import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    params = os.path.join(get_package_share_directory('postura_vision'),
                          'config', 'params.yaml')

    return LaunchDescription([
        DeclareLaunchArgument('topic_imagen', default_value='/camera/color/image_raw',
                              description='Topic de la imagen de la camara'),
        DeclareLaunchArgument('mostrar_ventana', default_value='false'),
        Node(
            package='postura_vision',
            executable='detector_postura',
            name='detector_postura',
            output='screen',
            parameters=[params, {
                'topic_imagen': LaunchConfiguration('topic_imagen'),
                'mostrar_ventana': LaunchConfiguration('mostrar_ventana'),
            }],
        ),
    ])
