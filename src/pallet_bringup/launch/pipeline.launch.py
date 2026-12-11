"""Everything after the camera drivers: prep and calibration per camera, dimensioner, health,
web gateway and Foxglove. Included by station.launch.py and sim.launch.py.

    calibration:=saved   publish world -> <cam>_link from extrinsics_file (normal operation)
    calibration:=live    track the ChArUco board continuously (calibrating)
    calibration:=off     someone else publishes the camera poses (the sim's ground truth)
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def nodes(context):
    arg = lambda name: LaunchConfiguration(name).perform(context)  # noqa: E731
    config = FindPackageShare('pallet_bringup').perform(context) + '/config'
    cameras = [c.strip() for c in arg('cameras').split(',') if c.strip()]
    mode = arg('calibration')
    if mode not in ('saved', 'live', 'off'):
        raise ValueError(f'calibration must be saved, live or off, not {mode!r}')

    calibration_params = [f'{config}/calibration.yaml']
    if arg('board_file'):
        calibration_params.append(arg('board_file'))
    calibration_params.append({'extrinsics_file': arg('extrinsics_file'), 'live': mode == 'live',
                               'emitter_param': arg('emitter_param')})

    out = []
    for cam in cameras:
        out.append(Node(package='pallet_dimensioning', executable='cloud_prep', namespace=cam,
                        name='prep', output='screen', parameters=[f'{config}/pipeline.yaml']))
        if mode != 'off':
            out.append(Node(package='pallet_dimensioning', executable='calibration', namespace=cam,
                            name='calibration', output='screen',
                            parameters=calibration_params + [{'camera': cam}]))

    pipeline = [f'{config}/pipeline.yaml', {'cameras': cameras}]
    out += [
        Node(package='pallet_dimensioning', executable='dimensioner', name='dimensioner',
             output='screen', parameters=pipeline),
        Node(package='pallet_dimensioning', executable='health', name='health',
             output='screen', parameters=pipeline),
    ]
    if arg('gateway').lower() == 'true':
        out.append(Node(package='pallet_gateway', executable='gateway', name='gateway', output='screen',
                        parameters=[f'{config}/gateway.yaml', {
                            'cameras': cameras, 'extrinsics_file': arg('extrinsics_file'),
                            'sim': arg('sim').lower() == 'true'}]))
    return out


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('cameras', default_value='cam_left,cam_right,cam_top'),
        DeclareLaunchArgument('calibration', default_value='saved', description='saved | live | off'),
        DeclareLaunchArgument('extrinsics_file', default_value='/ws/config/extrinsics.yaml'),
        DeclareLaunchArgument('board_file', default_value='',
                              description='extra params file with the board (overrides calibration.yaml)'),
        DeclareLaunchArgument('emitter_param', default_value='',
                              description="driver parameter that switches the IR projector; '' = none"),
        DeclareLaunchArgument('gateway', default_value='true'),
        DeclareLaunchArgument('sim', default_value='false', description='true: the cameras are pallet_sim'),
        DeclareLaunchArgument('foxglove', default_value='true'),
        OpaqueFunction(function=nodes),
        IncludeLaunchDescription(
            PathJoinSubstitution([FindPackageShare('foxglove_bridge'), 'launch', 'foxglove_bridge_launch.xml']),
            condition=IfCondition(LaunchConfiguration('foxglove')),
        ),
    ])
