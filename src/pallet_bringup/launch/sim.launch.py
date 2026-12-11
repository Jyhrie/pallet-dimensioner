"""Simulated station: three ToF cameras (pallet_sim) + the full pipeline.

    ros2 launch pallet_bringup sim.launch.py                      # like a real station: calibrate in the web UI
    ros2 launch pallet_bringup sim.launch.py calibration:=truth   # the sim's true camera poses, no calibration
    ros2 launch pallet_bringup sim.launch.py calibration:=live    # board scene, track the board continuously

Camera poses and the scene are in config/sim_cameras.yaml. Scene parameters can be changed live,
on every camera:  for c in cam_left cam_right cam_top; do ros2 param set /$c/sim <name> <value>; done
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

CAMERAS = ['cam_left', 'cam_right', 'cam_top']


def nodes(context):
    share = FindPackageShare('pallet_bringup').perform(context)
    sim_cfg = f'{share}/config/sim_cameras.yaml'
    arg = lambda name: context.launch_configurations[name]  # noqa: E731
    mode = arg('calibration')
    if mode not in ('saved', 'live', 'truth'):
        raise ValueError(f'calibration must be saved, live or truth, not {mode!r}')
    scene = arg('scene') or ('calibration' if mode == 'live' else 'pallet')

    out = [Node(package='pallet_sim', executable='sim_camera', namespace=cam, name='sim', output='screen',
                parameters=[sim_cfg, {'camera': cam, 'scene': scene,
                                      'publish_ground_truth_tf': mode == 'truth'}])
           for cam in CAMERAS]
    out.append(IncludeLaunchDescription(f'{share}/launch/pipeline.launch.py', launch_arguments={
        'cameras': ','.join(CAMERAS),
        'calibration': 'off' if mode == 'truth' else mode,
        'sim': 'true',
        'extrinsics_file': '/ws/config/extrinsics_sim.yaml',
        'board_file': sim_cfg,
        'gateway': arg('gateway'),
        'foxglove': arg('foxglove'),
    }.items()))
    return out


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('calibration', default_value='saved',
                              description='saved: poses from the web UI calibration | live | truth: the sim\'s own'),
        DeclareLaunchArgument('scene', default_value='', description='pallet | calibration | empty'),
        DeclareLaunchArgument('gateway', default_value='true'),
        DeclareLaunchArgument('foxglove', default_value='true'),
        OpaqueFunction(function=nodes),
    ])
