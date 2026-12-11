# One measurement of the load on the forks. Lengths in metres.

uint8 OK = 0
uint8 NO_PALLET = 1
uint8 NOT_STABLE = 2
uint8 CAMERA_MISSING = 3

std_msgs/Header header        # frame: world
uint8 status
string message                # human-readable reason when status != OK
bool stable                   # reading has settled (see dimensioner stable_tol / stable_time)

float32 length                # longer side of the footprint
float32 width                 # shorter side of the footprint
float32 height                # top of the load above the floor
geometry_msgs/Pose pose       # box centre and orientation in world, for drawing
uint32 points                 # points that were measured
