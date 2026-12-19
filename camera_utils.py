"""
camera_utils.py — ยูทิลิตี้อ่าน จัดอันดับ และเลือก QCameraFormat สำหรับ PyQt6
==============================================================================
- รองรับไดรเวอร์ที่รายงาน FPS เป็น 0.00 (เช่น EOS Webcam Utility, Virtual Camera)
  โดยไม่คัดทิ้ง (ถือว่า 0.0 คือไม่ระบุ FPS / neutral)
- เลือกความละเอียดสูงสุด (auto_max) พร้อมให้คะแนน FPS และ PixelFormat อย่างเหมาะสม
"""

from __future__ import annotations

from typing import Any, Iterable

PIXEL_FORMAT_SCORES: dict[str, int] = {
    "Format_Jpeg": 5,
    "Format_NV12": 4,
    "Format_UYVY": 3,
    "Format_YUYV": 2,
    "Format_YUV420P": 1,
}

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


def _fps_tier(max_fps: float) -> int:
    """จัดกลุ่ม FPS โดยไม่คัดทิ้ง 0.0 (neutral / unspecified):
    - >= 24 fps: 3 (ลื่น เหมาะสำหรับ Live Preview)
    - == 0 fps:  2 (ไดรเวอร์ไม่ระบุ FPS เช่น EOS Webcam Utility / Virtual Cam)
    - 15..23:    1 (พอใช้ได้)
    - 0 < f < 15: 0 (ช้า/กระตุก ควรหลีกเลี่ยงหากมีความละเอียดเท่ากันที่เร็วกว่า)
    """
    if max_fps >= 24.0:
        return 3
    if max_fps <= 0.0:
        return 2
    if max_fps >= 15.0:
        return 1
    return 0


def format_score(fmt: Any) -> tuple[int, int, int, float]:
    """คำนวณ tuple คะแนนสำหรับเปรียบเทียบจัดอันดับ (ค่ามาก = ดีกว่า)

    เกณฑ์:
        1) พื้นที่พิกเซล width * height สูงสุดเป็นหลัก
        2) ลำดับชั้น FPS: >=24 > 0 (unspecified) > 15..23 > (0..15)
        3) คะแนน PixelFormat (Jpeg > NV12 > UYVY > YUYV > YUV420P)
        4) maxFrameRate สูงกว่า
    """
    w, h = get_format_resolution(fmt)
    area = w * h
    max_fps = float(fmt.maxFrameRate())
    fps_priority = _fps_tier(max_fps)
    pix_score = PIXEL_FORMAT_SCORES.get(get_pixel_format_name(fmt), 0)
    return (area, fps_priority, pix_score, max_fps)


def rank_camera_formats(formats: Iterable[Any]) -> list[Any]:
    """คัดกรอง format ที่ขนาดถูกต้อง (>0) และเรียงจากดีที่สุดไปน้อยที่สุด"""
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
    """ดึงรายการตัวเลือก format จาก camera_device เรียงจากคมชัดสูงสุดลงมา (ไม่ซ้ำ key)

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
    best = select_best_format(formats)
    if best is None:
        return (0, 0)
    return get_format_resolution(best)


def is_low_resolution_camera(formats: Iterable[Any], threshold_w: int = 1280, threshold_h: int = 720) -> tuple[bool, int, int]:
    """ตรวจว่ากล้องรายงานความละเอียดสูงสุด <= 1280x720 หรือไม่
    Returns:
        (is_low, max_w, max_h)
    """
    max_w, max_h = get_max_resolution(formats)
    if max_w <= 0 or max_h <= 0:
        return (False, 0, 0)
    return ((max_w * max_h) <= (threshold_w * threshold_h), max_w, max_h)
