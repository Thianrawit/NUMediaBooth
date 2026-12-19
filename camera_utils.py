"""
camera_utils.py — ยูทิลิตี้อ่าน จัดอันดับ และเลือก QCameraFormat สำหรับ PyQt6
==============================================================================
- รองรับไดรเวอร์ที่รายงาน FPS เป็น 0.00 (เช่น EOS Webcam Utility, Virtual Camera)
  โดยไม่คัดทิ้ง (ถือว่า 0.0 คือไม่ระบุ FPS / neutral)
- คัดเลือกกลุ่มความละเอียดสูงที่มี FPS ลื่น (>= 24 fps หรือ 0 fps ไม่ระบุ) ก่อนกลุ่มช้า (< 15 fps)
- ลำดับความสำคัญ PixelFormat (เมื่อความละเอียดและเกณฑ์ FPS เท่ากัน):
    1) Format_NV12     (เสถียรและใช้ GPU Decode บน Windows/Qt6 ได้ดีที่สุด)
    2) Format_YUYV / Format_UYVY (เฉพาะเมื่อ FPS >= 24 เท่านั้น)
    3) Format_YUV420P
    4) Format_Jpeg     (MJPEG — ตัวสำรองเมื่อ Format ด้านบนไม่มีความละเอียดสูงที่ FPS ลื่น)
- คง MJPEG (Format_Jpeg) ไว้ใน Dropdown ครบทุกตัวเพื่อรองรับ Webcam / Capture Card USB 2.0
"""

from __future__ import annotations

from typing import Any, Iterable

PIXEL_FORMAT_SHORT_NAMES: dict[str, str] = {
    "Format_Jpeg": "MJPEG",
    "Format_NV12": "NV12",
    "Format_UYVY": "UYVY",
    "Format_YUYV": "YUYV",
    "Format_YUV420P": "YUV420P",
    "Format_RGBX8888": "RGBX8888",
    "Format_RGBA8888": "RGBA8888",
    "Format_BGRX8888": "BGRX8888",
    "Format_BGRA8888": "BGRA8888",
    "Format_XRGB8888": "XRGB8888",
    "Format_ARGB8888": "ARGB8888",
}


def get_pixel_format_name(fmt: Any) -> str:
    """คืนชื่อ PixelFormat ของ QCameraFormat เช่น 'Format_NV12'"""
    pix = fmt.pixelFormat()
    if hasattr(pix, "name"):
        return str(pix.name)
    return str(pix)


def get_pixel_format_short_name(fmt: Any) -> str:
    """คืนชื่อย่อของ PixelFormat สำหรับแสดงผลใน UI"""
    full_name = get_pixel_format_name(fmt)
    if full_name in PIXEL_FORMAT_SHORT_NAMES:
        return PIXEL_FORMAT_SHORT_NAMES[full_name]
    if full_name.startswith("Format_"):
        return full_name[len("Format_"):]
    return full_name


def get_format_resolution(fmt: Any) -> tuple[int, int]:
    """คืนขนาด (width, height) ของ QCameraFormat"""
    res = fmt.resolution()
    return int(res.width()), int(res.height())


def _fps_smooth_group(max_fps: float) -> int:
    """จัดกลุ่มความลื่นไหลของ FPS (เกณฑ์หลัก):
    - 2: ลื่น (max_fps >= 24) หรือไม่ระบุ FPS (max_fps <= 0 เช่น EOS Webcam Utility)
    - 1: ปานกลาง (15 <= max_fps < 24)
    - 0: ช้า/กระตุก (0 < max_fps < 15)
    """
    if max_fps >= 24.0 or max_fps <= 0.0:
        return 2
    if max_fps >= 15.0:
        return 1
    return 0


def _pixel_format_score(pix_name: str, max_fps: float) -> int:
    """ลำดับความสำคัญ PixelFormat (สูง -> ต่ำ):
    1) Format_NV12               -> 4
    2) Format_YUYV / Format_UYVY -> 3 (ใช้เฉพาะเมื่อ max_fps >= 24 เท่านั้น; ต่ำกว่านั้นได้ 0)
    3) Format_YUV420P            -> 2
    4) Format_Jpeg (MJPEG)       -> 1
    อื่นๆ                        -> 0
    """
    if pix_name == "Format_NV12":
        return 4
    if pix_name in ("Format_YUYV", "Format_UYVY"):
        return 3 if max_fps >= 24.0 else 0
    if pix_name == "Format_YUV420P":
        return 2
    if pix_name == "Format_Jpeg":
        return 1
    return 0


def format_score(fmt: Any) -> tuple[int, int, int, int, float]:
    """คำนวณ tuple คะแนนสำหรับเปรียบเทียบจัดอันดับโหมด auto_max (ค่ามาก = ดีกว่า)

    เกณฑ์:
        1) กลุ่ม FPS ลื่น (max_fps >= 24 หรือ == 0) > ปานกลาง (15..23) > ช้า (< 15)
        2) พื้นที่พิกเซล width * height สูงสุดในกลุ่มเดียวกัน
        3) หากความละเอียดเท่ากันในกลุ่มลื่น ให้ FPS ที่ระบุ >= 24 มาก่อน FPS == 0 (unspecified)
        4) ลำดับ PixelFormat: NV12 > YUYV/UYVY (เฉพาะ >=24fps) > YUV420P > MJPEG
        5) maxFrameRate สูงกว่า
    """
    w, h = get_format_resolution(fmt)
    area = w * h
    max_fps = float(fmt.maxFrameRate())
    fps_group = _fps_smooth_group(max_fps)
    fps_known_smooth = 1 if max_fps >= 24.0 else 0
    pix_score = _pixel_format_score(get_pixel_format_name(fmt), max_fps)
    return (fps_group, area, fps_known_smooth, pix_score, max_fps)


def rank_camera_formats(formats: Iterable[Any]) -> list[Any]:
    """คัดกรอง format ที่ขนาดถูกต้อง (>0) และเรียงจากดีที่สุดไปน้อยที่สุด (ไม่ตัด MJPEG ออก)"""
    valid = []
    for fmt in formats or []:
        w, h = get_format_resolution(fmt)
        if w > 0 and h > 0:
            valid.append(fmt)
    return sorted(valid, key=format_score, reverse=True)


def select_best_format(formats: Iterable[Any]) -> Any | None:
    """เลือก QCameraFormat ที่ดีที่สุดตามเกณฑ์ auto_max (คืน None หากไม่มี format)"""
    ranked = rank_camera_formats(formats)
    return ranked[0] if ranked else None


def format_to_key(fmt: Any) -> str:
    """สร้างสตริง key เสถียรสำหรับเก็บลง config.json เช่น '1920x1080@30|Format_NV12'"""
    w, h = get_format_resolution(fmt)
    max_fps = float(fmt.maxFrameRate())
    fps_int = int(round(max_fps)) if max_fps > 0 else 0
    pix_name = get_pixel_format_name(fmt)
    return f"{w}x{h}@{fps_int}|{pix_name}"


def format_to_label(fmt: Any) -> str:
    """สร้างป้ายชื่อที่อ่านง่ายสำหรับแสดงใน UI
    - ถ้า FPS > 0: '1920x1080 @ 30fps (NV12)'
    - ถ้า FPS == 0: '1280x720 (YUV420P)' (ไม่แสดง 0fps)
    """
    w, h = get_format_resolution(fmt)
    max_fps = float(fmt.maxFrameRate())
    pix_short = get_pixel_format_short_name(fmt)
    if max_fps > 0:
        fps_str = f"{int(round(max_fps))}" if abs(max_fps - round(max_fps)) < 0.05 else f"{max_fps:.1f}"
        return f"{w}x{h} @ {fps_str}fps ({pix_short})"
    return f"{w}x{h} ({pix_short})"


def get_camera_format_options(camera_device: Any) -> list[tuple[str, str, Any]]:
    """ดึงรายการตัวเลือก format จาก camera_device เรียงจากดีที่สุดลงมา (ไม่ซ้ำ key และไม่ตัด MJPEG)

    Returns:
        list ของ (label, key, fmt)
    """
    if camera_device is None:
        return []
    ranked = rank_camera_formats(camera_device.videoFormats())
    seen_keys: set[str] = set()
    options: list[tuple[str, str, Any]] = []
    for fmt in ranked:
        key = format_to_key(fmt)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        options.append((format_to_label(fmt), key, fmt))
    return options


def resolve_camera_format(formats: Iterable[Any], resolution_key: str = "auto_max") -> Any | None:
    """แมป resolution_key จาก config กลับเป็น QCameraFormat
    - ถ้าเป็น 'auto_max' หรือว่าง หรือหาไม่เจอ จะ fallback ไปที่ select_best_format()
    - รองรับทั้ง key ('1920x1080@30|Format_NV12'), label ('1920x1080 @ 30fps (NV12)'),
      และขนาดอย่างเดียว ('1920x1080')
    """
    ranked = rank_camera_formats(formats)
    if not ranked:
        return None

    key_clean = (resolution_key or "auto_max").strip()
    if not key_clean or key_clean == "auto_max":
        return ranked[0]

    # 1. Exact key match
    for fmt in ranked:
        if format_to_key(fmt) == key_clean:
            return fmt

    # 2. Exact label match
    for fmt in ranked:
        if format_to_label(fmt) == key_clean:
            return fmt

    # 3. Match by resolution prefix 'WxH' (เลือกตัวที่ score สูงสุดในความละเอียดนั้น)
    res_prefix = key_clean.split("@")[0].split(" ")[0].strip().lower()
    for fmt in ranked:
        w, h = get_format_resolution(fmt)
        if f"{w}x{h}" == res_prefix:
            return fmt

    # Fallback: auto_max
    return ranked[0]


def get_max_resolution(formats: Iterable[Any]) -> tuple[int, int]:
    """คืนขนาด (width, height) ของ format ที่พื้นที่พิกเซลใหญ่ที่สุด (หรือ (0, 0) ถ้าไม่มี)"""
    valid = []
    for fmt in formats or []:
        w, h = get_format_resolution(fmt)
        if w > 0 and h > 0:
            valid.append((w, h))
    if not valid:
        return (0, 0)
    return max(valid, key=lambda wh: wh[0] * wh[1])


def is_low_resolution_camera(formats: Iterable[Any], threshold_w: int = 1280, threshold_h: int = 720) -> tuple[bool, int, int]:
    """ตรวจว่ากล้องรายงานความละเอียดสูงสุด <= 1280x720 หรือไม่
    Returns:
        (is_low, max_w, max_h)
    """
    max_w, max_h = get_max_resolution(formats)
    if max_w <= 0 or max_h <= 0:
        return (False, 0, 0)
    return ((max_w * max_h) <= (threshold_w * threshold_h), max_w, max_h)
