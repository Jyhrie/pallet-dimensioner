"""Write a printable ChArUco board PNG matching the board in pallet_bringup/config/calibration.yaml.

    ros2 run pallet_dimensioning generate_board --out /ws/config/board.png
    ros2 run pallet_dimensioning generate_board --square 0.03 --marker 0.022 --out a4_test.png

Print at 100% scale (no "fit to page"), then MEASURE a square with a ruler and put the
real value in square_length / marker_length. Laser-printed or matte, so IR can see it.
"""

import argparse

import cv2

from pallet_dimensioning.geometry.charuco import BoardSpec, make_board, render_board


def main():
    d = BoardSpec()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--squares-x', type=int, default=d.squares_x)
    ap.add_argument('--squares-y', type=int, default=d.squares_y)
    ap.add_argument('--square', type=float, default=d.square_length, help='square size in metres')
    ap.add_argument('--marker', type=float, default=d.marker_length, help='marker size in metres')
    ap.add_argument('--dictionary', default=d.dictionary)
    ap.add_argument('--dpi', type=int, default=300)
    ap.add_argument('--out', default='charuco_board.png')
    a = ap.parse_args()

    spec = BoardSpec(a.squares_x, a.squares_y, a.square, a.marker, a.dictionary)
    board, _ = make_board(spec)
    w_m, h_m = spec.size
    px_per_m = a.dpi / 0.0254
    img = render_board(board, round(w_m * px_per_m), round(h_m * px_per_m))
    cv2.imwrite(a.out, img)
    print(f'{a.out}: {spec.squares_x}x{spec.squares_y} squares, square {spec.square_length * 1000:.0f} mm, '
          f'marker {spec.marker_length * 1000:.0f} mm, {spec.dictionary}, '
          f'print size {w_m * 1000:.0f} x {h_m * 1000:.0f} mm at {a.dpi} dpi')


if __name__ == '__main__':
    main()
