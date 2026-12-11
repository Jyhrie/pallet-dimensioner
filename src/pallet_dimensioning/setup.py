from setuptools import find_packages, setup

package_name = 'pallet_dimensioning'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='you',
    maintainer_email='you@example.com',
    description='Station processing: calibration, cloud preparation, dimensioning, health.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'calibration = pallet_dimensioning.nodes.calibration:main',
            'cloud_prep = pallet_dimensioning.nodes.cloud_prep:main',
            'dimensioner = pallet_dimensioning.nodes.dimensioner:main',
            'health = pallet_dimensioning.nodes.health:main',
            'generate_board = pallet_dimensioning.tools.generate_board:main',
        ],
    },
)
