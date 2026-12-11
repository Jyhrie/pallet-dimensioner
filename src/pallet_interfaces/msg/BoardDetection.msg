# ChArUco board seen in one IR frame. /<cam>/calibration/detection, only while someone listens.
std_msgs/Header header
uint32 corners          # ChArUco corners found
uint32 corners_total    # inner corners on the board
float32 rms_px          # reprojection error of the board pose; 0 = no pose
bool good               # good enough to calibrate with
