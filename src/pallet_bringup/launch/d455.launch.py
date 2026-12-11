"""Old single-camera test rig: RealSense D455 as cam1, its calibration, and foxglove_bridge.

    ros2 launch pallet_bringup d455.launch.py
    ros2 launch pallet_bringup d455.launch.py foxglove:=false

Publishes the station's standard camera topics:
    /cam1/points               sensor_msgs/PointCloud2  (depth cloud)
    /cam1/depth/image_raw      sensor_msgs/Image
    /cam1/ir/image_raw         sensor_msgs/Image        (left IR, for calibration)
    /cam1/ir/camera_info
    /cam1/color/image_raw      sensor_msgs/Image
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    cam = 'cam1'
    driver = f'/{cam}/driver'
    config = PathJoinSubstitution([FindPackageShare('pallet_bringup'), 'config', 'd455.yaml'])

    return LaunchDescription([
        DeclareLaunchArgument('foxglove', default_value='true'),
        DeclareLaunchArgument('serial_no', default_value='',
                              description='Pick a specific camera when several are attached'),

        Node(
            package='realsense2_camera',
            executable='realsense2_camera_node',
            namespace=cam,
            name='driver',
            output='screen',
            parameters=[config, {
                'camera_name': cam,                        # frames: cam1_link, cam1_depth_optical_frame, ...
                'serial_no': LaunchConfiguration('serial_no'),
            }],
            # driver topic names -> station standard names
            remappings=[
                (f'{driver}/depth/color/points', f'/{cam}/points'),
                (f'{driver}/depth/image_rect_raw', f'/{cam}/depth/image_raw'),
                (f'{driver}/depth/camera_info', f'/{cam}/depth/camera_info'),
                (f'{driver}/infra1/image_rect_raw', f'/{cam}/ir/image_raw'),
                (f'{driver}/infra1/camera_info', f'/{cam}/ir/camera_info'),
                (f'{driver}/color/image_raw', f'/{cam}/color/image_raw'),
                (f'{driver}/color/camera_info', f'/{cam}/color/camera_info'),
            ],
        ),

        # world -> cam1_link from the saved calibration; ~/calibrate to redo it
        Node(
            package='pallet_dimensioning',
            executable='calibration',
            namespace=cam,
            name='calibration',
            output='screen',
            parameters=[
                PathJoinSubstitution([FindPackageShare('pallet_bringup'), 'config', 'calibration.yaml']),
                {'camera': cam, 'emitter_param': 'depth_module.emitter_enabled'},
            ],
        ),

        IncludeLaunchDescription(
            PathJoinSubstitution([FindPackageShare('foxglove_bridge'), 'launch',
                                  'foxglove_bridge_launch.xml']),
            condition=IfCondition(LaunchConfiguration('foxglove')),
        ),
    ])
