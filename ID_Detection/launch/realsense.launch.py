import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    params = os.path.join(get_package_share_directory('robocup_id_vision'),
                          'config', 'params.yaml')
    ventana = ParameterValue(LaunchConfiguration('ventana'), value_type=bool)
    return LaunchDescription([
        DeclareLaunchArgument('ventana', default_value='true',
                              description='Mostrar lo que ve la camara'),
        Node(package='robocup_id_vision', executable='id_realsense',
             name='id_realsense', output='screen',
             parameters=[params, {'mostrar_ventana': ventana}]),
    ])
