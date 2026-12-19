"""
probe_camera_formats.py — ตรวจสอบกล้องและ videoFormats ทั้งหมดผ่าน PyQt6.QtMultimedia
"""

import sys
from PyQt6.QtCore import QCoreApplication
from PyQt6.QtMultimedia import QMediaDevices


def main() -> None:
    app = QCoreApplication(sys.argv)
    cameras = QMediaDevices.videoInputs()

    print(f"Found {len(cameras)} camera(s):")
    if not cameras:
        return

    for idx, cam in enumerate(cameras):
        cam_id = bytes(cam.id()).decode("utf-8", errors="replace")
        print(f"\n[{idx}] Description: {cam.description()}")
        print(f"    ID: {cam_id}")
        print(f"    Default: {cam.isDefault()}")

        formats = cam.videoFormats()
        print(f"    videoFormats count: {len(formats)}")
        for f_idx, fmt in enumerate(formats):
            res = fmt.resolution()
            min_fps = fmt.minFrameRate()
            max_fps = fmt.maxFrameRate()
            pix = fmt.pixelFormat()
            pix_name = getattr(pix, "name", str(pix))
            print(
                f"      [{f_idx:02d}] {res.width()}x{res.height()} | "
                f"FPS: {min_fps:.2f}-{max_fps:.2f} | "
                f"PixelFormat: {pix_name}"
            )


if __name__ == "__main__":
    main()
