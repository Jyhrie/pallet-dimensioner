cmake_minimum_required(VERSION 3.8)
project(pallet_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  msg/BoardDetection.msg
  msg/Dimensions.msg
  srv/Measure.srv
  srv/SetPose.srv
  srv/ZeroFloor.srv
  DEPENDENCIES std_msgs geometry_msgs
)

ament_package()
