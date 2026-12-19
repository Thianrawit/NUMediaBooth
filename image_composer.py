"""
Image Composition Module สำหรับ Photobooth
============================================
โมดูลนี้ใช้สำหรับรวมรูปถ่ายจากกล้องเข้ากับกรอบ Template จาก Canva
โดยจะนำรูปถ่ายมา Resize ให้พอดี Slot, วางไว้เลเยอร์ล่าง,
แล้วเอากรอบ PNG (โปร่งใส) ทับด้านบน

Usage:
    from image_composer import merge_photobooth

    layout = {
        "total_photos": 2,
        "slots": [
            {"x": 100, "y": 150, "width": 400, "height": 300},
            {"x": 550, "y": 150, "width": 400, "height": 300},
        ]
    }
    result = merge_photobooth("frame.png", ["p1.jpg", "p2.jpg"], layout)
"""

import io
import os
import logging
from datetime import datetime
from typing import Optional

from PIL import Image, ImageCms, ImageOps

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Error Classes
# ---------------------------------------------------------------------------

class ImageComposerError(Exception):
    """Base exception สำหรับ Image Composer ทุก error ในโมดูลนี้สืบทอดจาก class นี้"""
    pass


class TemplateNotFoundError(ImageComposerError):
    """Template image file ไม่เจอ หรือเปิดไม่ได้"""
    pass


class PhotoNotFoundError(ImageComposerError):
    """Photo file ไม่เจอ หรือเปิดไม่ได้"""
    pass


class LayoutConfigError(ImageComposerError):
    """Layout config ไม่ถูกต้อง (key หาย, จำนวนไม่ตรง, ค่าผิด)"""
    pass


class ExportError(ImageComposerError):
    """เซฟไฟล์ output ไม่ได้"""
    pass


# ---------------------------------------------------------------------------
# Config Validation
# ---------------------------------------------------------------------------

_REQUIRED_SLOT_KEYS = {"x", "y", "width", "height"}


def validate_layout_config(layout_config: dict, photo_count: int) -> None:
    """ตรวจสอบ layout_config ว่าถูกต้องและสมบูรณ์หรือไม่

    Args:
        layout_config: Dictionary ที่บอก total_photos และ slots
        photo_count: จำนวนรูปถ่ายจริงที่ส่งเข้ามา

    Raises:
        LayoutConfigError: ถ้า config ไม่ถูกต้อง
    """
    # --- ต้องเป็น dict ---
    if not isinstance(layout_config, dict):
        raise LayoutConfigError(
            f"layout_config ต้องเป็น dict แต่ได้รับ {type(layout_config).__name__}"
        )

    # --- ต้องมี total_photos ---
    if "total_photos" not in layout_config:
        raise LayoutConfigError("layout_config ขาด key 'total_photos'")

    total_photos = layout_config["total_photos"]
    if not isinstance(total_photos, int) or total_photos < 1:
        raise LayoutConfigError(
            f"'total_photos' ต้องเป็น int >= 1 แต่ได้รับ {total_photos!r}"
        )

    # --- ต้องมี slots ---
    if "slots" not in layout_config:
        raise LayoutConfigError("layout_config ขาด key 'slots'")

    slots = layout_config["slots"]
    if not isinstance(slots, list):
        raise LayoutConfigError(
            f"'slots' ต้องเป็น list แต่ได้รับ {type(slots).__name__}"
        )

    # --- จำนวน slots ต้องตรงกับ total_photos (Linked Slots: หลาย slot ใช้รูปเดียวกันได้) ---
    # ไม่ check len(slots) != total_photos อีกต่อไป เพราะ slots อาจมีมากกว่า total_photos (linked)

    # --- จำนวนรูปถ่ายต้องตรงกับ total_photos ---
    if photo_count != total_photos:
        raise LayoutConfigError(
            f"จำนวนรูปถ่าย ({photo_count}) ไม่ตรงกับ total_photos ({total_photos})"
        )

    # --- ตรวจแต่ละ slot ---
    for i, slot in enumerate(slots):
        if not isinstance(slot, dict):
            raise LayoutConfigError(
                f"slot[{i}] ต้องเป็น dict แต่ได้รับ {type(slot).__name__}"
            )

        missing = _REQUIRED_SLOT_KEYS - slot.keys()
        if missing:
            raise LayoutConfigError(
                f"slot[{i}] ขาด key: {', '.join(sorted(missing))}"
            )

        for key in _REQUIRED_SLOT_KEYS:
            val = slot[key]
            if not isinstance(val, (int, float)) or val < 0:
                raise LayoutConfigError(
                    f"slot[{i}]['{key}'] ต้องเป็นตัวเลข >= 0 แต่ได้รับ {val!r}"
                )

        if slot["width"] <= 0 or slot["height"] <= 0:
            raise LayoutConfigError(
                f"slot[{i}] width/height ต้อง > 0 "
                f"(ได้ width={slot['width']}, height={slot['height']})"
            )


# ---------------------------------------------------------------------------
# Image Helpers
# ---------------------------------------------------------------------------

def _get_srgb_icc_bytes() -> bytes | None:
    """สร้าง sRGB ICC profile bytes สำหรับฝังลงไฟล์ผลลัพธ์"""
    try:
        srgb_profile = ImageCms.createProfile("sRGB")
        return ImageCms.ImageCmsProfile(srgb_profile).tobytes()
    except Exception as e:
        logger.debug("สร้าง sRGB ICC profile ไม่ได้: %s", e)
        return None


def _normalize_photo_srgb(img: Image.Image) -> Image.Image:
    """แก้ทิศทางภาพจาก EXIF Orientation และแปลงสีเป็น sRGB (RGBA) อย่างปลอดภัย"""
    try:
        img = ImageOps.exif_transpose(img)
    except Exception as e:
        logger.debug("ข้าม exif_transpose: %s", e)

    icc_bytes = img.info.get("icc_profile")
    if icc_bytes:
        try:
            src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
            srgb_profile = ImageCms.createProfile("sRGB")
            src_cs = (getattr(src_profile.profile, "xcolor_space", "") or "").strip().upper()

            if src_cs == "LAB" and img.mode == "LAB":
                rgb_srgb = ImageCms.profileToProfile(
                    img, src_profile, srgb_profile, outputMode="RGB"
                )
                return rgb_srgb.convert("RGBA")

            if src_cs == "CMYK" or img.mode == "CMYK":
                cmyk_img = img if img.mode == "CMYK" else img.convert("CMYK")
                rgb_srgb = ImageCms.profileToProfile(
                    cmyk_img, src_profile, srgb_profile, outputMode="RGB"
                )
                return rgb_srgb.convert("RGBA")

            if img.mode in ("RGBA", "LA", "PA"):
                rgba = img.convert("RGBA")
                alpha = rgba.getchannel("A")
                rgb = rgba.convert("RGB")
                rgb_srgb = ImageCms.profileToProfile(
                    rgb, src_profile, srgb_profile, outputMode="RGB"
                )
                rgb_srgb.putalpha(alpha)
                return rgb_srgb

            rgb = img.convert("RGB")
            rgb_srgb = ImageCms.profileToProfile(
                rgb, src_profile, srgb_profile, outputMode="RGB"
            )
            return rgb_srgb.convert("RGBA")
        except Exception as e:
            logger.warning("แปลง ICC profile เป็น sRGB ไม่สำเร็จ ใช้ fallback convert RGBA: %s", e)

    return img.convert("RGBA")


def _load_image(path: str, label: str = "image") -> Image.Image:
    """โหลดรูปภาพจาก path พร้อม error handling

    Args:
        path: path ของไฟล์รูปภาพ
        label: ชื่อเรียกสำหรับ error message (เช่น 'template', 'photo[0]')

    Returns:
        PIL Image object

    Raises:
        TemplateNotFoundError / PhotoNotFoundError
    """
    ErrorClass = TemplateNotFoundError if label == "template" else PhotoNotFoundError

    if not os.path.isfile(path):
        raise ErrorClass(f"ไม่เจอไฟล์ {label}: {path}")

    try:
        img = Image.open(path)
        img.load()  # Force load เพื่อจับ error ตั้งแต่ตอนนี้
        return img
    except Exception as e:
        raise ErrorClass(f"เปิดไฟล์ {label} ไม่ได้: {path} — {e}") from e


def compute_target_canvas_size(orig_w: int, orig_h: int, target_dpi: int = 600) -> tuple[int, int]:
    """คำนวณขนาด Canvas เป้าหมายสำหรับสัดส่วน 4x6 นิ้วตาม target_dpi และทิศทางของ Template

    - target_dpi >= 600: แนวตั้ง (2400, 3600) / แนวนอน (3600, 2400)
      (หาก Template ต้นฉบับใหญ่กว่านี้อยู่แล้ว ให้คงขนาดตาม Template ต้นฉบับ ห้ามย่อทิ้ง)
    - target_dpi == 300 (หรือ < 600): แนวตั้ง (1200, 1800) / แนวนอน (1800, 1200)
    """
    is_landscape = orig_w > orig_h
    if target_dpi >= 600:
        base_w, base_h = (3600, 2400) if is_landscape else (2400, 3600)
        if orig_w > base_w or orig_h > base_h:
            return (orig_w, orig_h)
        return (base_w, base_h)

    return (1800, 1200) if is_landscape else (1200, 1800)


def _fit_photo_to_slot(
    photo: Image.Image,
    slot_width: int,
    slot_height: int,
    fit_mode: str = "cover",
) -> Image.Image:
    """Resize + Crop รูปถ่ายให้พอดี slot

    fit_mode:
        - "cover"   : ขยายให้เต็ม slot แล้ว crop ส่วนเกิน (ไม่มีขอบดำ) — Default
        - "contain" : ย่อให้อยู่ใน slot ทั้งรูป (อาจมีขอบดำ/padding)
        - "stretch" : ยืดให้พอดี slot ตรงๆ (อาจบิดเบี้ยว)

    Args:
        photo: PIL Image ของรูปถ่าย
        slot_width: ความกว้าง slot (px)
        slot_height: ความสูง slot (px)
        fit_mode: วิธี fit รูป ("cover" | "contain" | "stretch")

    Returns:
        PIL Image ที่มีขนาดพอดี slot_width x slot_height
    """
    slot_width = int(slot_width)
    slot_height = int(slot_height)

    if fit_mode == "stretch":
        return photo.resize((slot_width, slot_height), Image.LANCZOS)

    if fit_mode == "contain":
        # ย่อให้อยู่ใน slot ทั้งรูป แล้ววางกึ่งกลาง
        photo.thumbnail((slot_width, slot_height), Image.LANCZOS)
        canvas = Image.new("RGBA", (slot_width, slot_height), (0, 0, 0, 255))
        offset_x = (slot_width - photo.width) // 2
        offset_y = (slot_height - photo.height) // 2
        canvas.paste(photo, (offset_x, offset_y))
        return canvas

    # --- "cover" mode (default) ---
    # คำนวณ scale ratio ที่ทำให้รูปเต็ม slot
    src_w, src_h = photo.size
    scale = max(slot_width / src_w, slot_height / src_h)
    new_w = int(src_w * scale)
    new_h = int(src_h * scale)

    photo = photo.resize((new_w, new_h), Image.LANCZOS)

    # Crop จากกึ่งกลาง
    left = (new_w - slot_width) // 2
    top = (new_h - slot_height) // 2
    return photo.crop((left, top, left + slot_width, top + slot_height))


# ---------------------------------------------------------------------------
# Main Function
# ---------------------------------------------------------------------------

def merge_photobooth(
    template_image_path: str,
    photo_paths: list[str],
    layout_config: dict,
    output_dir: str = "output",
    output_filename: Optional[str] = None,
    fit_mode: str = "cover",
    output_format: str = "PNG",
    jpeg_quality: int = 95,
    target_dpi: int = 600,
) -> str:
    """รวมรูปถ่ายจากกล้องเข้ากับกรอบ Template แล้ว Export เป็นไฟล์ใหม่

    ขั้นตอนการทำงาน:
        1. Validate layout_config
        2. โหลด Template ต้นฉบับ และคำนวณขนาด Canvas เป้าหมายตาม target_dpi (เช่น 600 DPI -> 2400x3600)
        3. สร้าง Canvas (RGBA) ขนาดเป้าหมายก่อน เพื่อให้รูปถ่ายบุคคลได้ความละเอียดเต็มที่
        4. Scale พิกัด Slot อัตโนมัติ (ไม่เขียนทับ .json เดิม) → โหลดรูปถ่าย → Resize/Crop → หมุน → วางลง Canvas
        5. ขยายเฉพาะไฟล์กรอบ Template PNG เป็นขนาดเป้าหมายด้วย LANCZOS แล้ว alpha_composite ทับบนสุด
        6. Export เซฟไฟล์ลง output_dir พร้อมฝัง DPI และ sRGB ICC profile

    Args:
        template_image_path: Path ไปยังรูปกรอบ PNG (พื้นโปร่งใส) จาก Canva
        photo_paths: List ของ path รูปถ่ายจากกล้อง
        layout_config: Dictionary ที่บอกจำนวนรูปและพิกัดการวาง
        output_dir: โฟลเดอร์สำหรับเซฟไฟล์ output (default: "output")
        output_filename: ชื่อไฟล์ output (ถ้าไม่ระบุจะ auto-generate จาก timestamp)
        fit_mode: วิธี fit รูปถ่ายลง slot — "cover" | "contain" | "stretch"
        output_format: ฟอร์แมตไฟล์ output — "PNG" | "JPEG" (default: "PNG")
        jpeg_quality: คุณภาพ JPEG 1-100 (default: 95, ใช้เฉพาะ format JPEG)
        target_dpi: ความละเอียดเป้าหมายของไฟล์ Master — 600 (default) หรือ 300

    Returns:
        str — absolute path ของไฟล์ output ที่เซฟเรียบร้อย

    Raises:
        TemplateNotFoundError: template file หาไม่เจอ
        PhotoNotFoundError: รูปถ่ายหาไม่เจอ
        LayoutConfigError: layout_config ไม่ถูกต้อง
        ExportError: เซฟไฟล์ไม่ได้
    """
    # ========== 1. Validate ==========
    logger.info("เริ่มต้น merge_photobooth (target_dpi=%s)", target_dpi)
    logger.info("Template: %s", template_image_path)
    logger.info("Photos: %s", photo_paths)

    validate_layout_config(layout_config, len(photo_paths))

    slots = layout_config["slots"]

    # Validate fit_mode
    valid_fit_modes = ("cover", "contain", "stretch")
    if fit_mode not in valid_fit_modes:
        raise LayoutConfigError(
            f"fit_mode ต้องเป็น {valid_fit_modes} แต่ได้รับ '{fit_mode}'"
        )

    # Validate output_format
    output_format = output_format.upper()
    if output_format not in ("PNG", "JPEG"):
        raise ExportError(f"output_format ต้องเป็น 'PNG' หรือ 'JPEG' แต่ได้รับ '{output_format}'")

    try:
        resolved_dpi = int(target_dpi)
        if resolved_dpi <= 0:
            resolved_dpi = 600
    except (TypeError, ValueError):
        resolved_dpi = 600

    # ========== 2. Load Template & คำนวณขนาด Canvas เป้าหมาย ==========
    template = _load_image(template_image_path, label="template")
    template = _normalize_photo_srgb(template)
    orig_w, orig_h = template.size
    target_w, target_h = compute_target_canvas_size(orig_w, orig_h, resolved_dpi)
    scale_x = target_w / float(orig_w)
    scale_y = target_h / float(orig_h)
    logger.info(
        "Template size: %dx%d -> Target Canvas (%d DPI): %dx%d (scale=%.3fx, %.3fy)",
        orig_w, orig_h, resolved_dpi, target_w, target_h, scale_x, scale_y,
    )

    # ========== 3. สร้าง Canvas ความละเอียดสูง (เลเยอร์ล่าง) ก่อนวางรูปถ่าย ==========
    # พื้นหลังสีขาวทึบ เพื่อไม่ให้เห็นเป็นสีดำตรงส่วนที่ไม่มีรูป
    canvas = Image.new("RGBA", (target_w, target_h), (255, 255, 255, 255))

    # ========== 4. วางรูปถ่ายลง Slot ที่ Scale พิกัดแล้ว (ไม่แก้ไข .json ต้นฉบับ) ==========
    for i, slot in enumerate(slots):
        # อ่าน photo_index จาก slot data; backward compatible ถ้าไม่มีให้ใช้ i
        photo_idx = slot.get("photo_index", i)
        
        # ตรวจสอบขอบเขต
        if photo_idx >= len(photo_paths):
            logger.warning(
                "slot[%d] photo_index=%d เกินจำนวนรูปถ่าย (%d), ใช้ fallback index=%d",
                i, photo_idx, len(photo_paths), i % len(photo_paths)
            )
            photo_idx = i % len(photo_paths)
        
        photo_path = photo_paths[photo_idx]

        # Scale พิกัด Slot เฉพาะตอนคำนวณ (ห้ามเขียนทับ dict เดิม)
        scaled_x = int(round(slot["x"] * scale_x))
        scaled_y = int(round(slot["y"] * scale_y))
        scaled_w = max(1, int(round(slot["width"] * scale_x)))
        scaled_h = max(1, int(round(slot["height"] * scale_y)))
        
        logger.info(
            "กำลังวางรูป [%d/%d]: %s (photo_index=%d) → scaled slot(%d, %d, %dx%d)",
            i + 1, len(slots), photo_path, photo_idx,
            scaled_x, scaled_y, scaled_w, scaled_h,
        )

        photo = _load_image(photo_path, label=f"photo[{photo_idx}]")
        photo = _normalize_photo_srgb(photo)

        # Resize + Crop รูปความละเอียดเต็มจากกล้องให้พอดีขนาด Slot ที่ขยายแล้ว (LANCZOS)
        fitted = _fit_photo_to_slot(
            photo,
            slot_width=scaled_w,
            slot_height=scaled_h,
            fit_mode=fit_mode,
        )

        # หมุนภาพที่ความละเอียดสูงแล้ว (ถ้าระบุ)
        angle = slot.get("angle", 0)
        if angle != 0:
            # Pillow: positive angle is counter-clockwise. QGraphicsItem: positive is clockwise.
            fitted = fitted.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
            
            # คำนวณพิกัดมุมบนซ้ายใหม่ เพื่อให้จุดกึ่งกลางของภาพที่หมุนตรงกับจุดกึ่งกลางของ Slot พอดี
            center_x = scaled_x + scaled_w / 2.0
            center_y = scaled_y + scaled_h / 2.0
            pos_x = int(round(center_x - fitted.width / 2.0))
            pos_y = int(round(center_y - fitted.height / 2.0))
        else:
            pos_x = scaled_x
            pos_y = scaled_y

        # วางลง canvas โดยใช้ mask ให้รักษาขอบที่โปร่งใสจากการหมุน
        canvas.paste(fitted, (pos_x, pos_y), mask=fitted)

        # ปิด image เพื่อปล่อย memory
        photo.close()
        fitted.close()

    # ========== 5. ขยายเฉพาะกรอบ Template เป็นขนาด Canvas แล้ว Overlay ทับด้านบน ==========
    if template.size != (target_w, target_h):
        logger.info("ขยายกรอบ Template จาก %dx%d เป็น %dx%d (LANCZOS)", orig_w, orig_h, target_w, target_h)
        resized_template = template.resize((target_w, target_h), Image.Resampling.LANCZOS)
        template.close()
        template = resized_template

    # ใช้ alpha_composite เพื่อรักษาความโปร่งใสของ template
    canvas = Image.alpha_composite(canvas, template)
    template.close()
    logger.info("Overlay template frame เรียบร้อย (%dx%d @ %d DPI)", target_w, target_h, resolved_dpi)

    # ========== 6. Export ==========
    try:
        os.makedirs(output_dir, exist_ok=True)
    except OSError as e:
        raise ExportError(f"สร้างโฟลเดอร์ output ไม่ได้: {output_dir} — {e}") from e

    # Auto-generate filename ถ้าไม่ได้ระบุ
    if not output_filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        ext = "png" if output_format == "PNG" else "jpg"
        output_filename = f"photobooth_{timestamp}.{ext}"

    output_path = os.path.join(output_dir, output_filename)
    srgb_icc = _get_srgb_icc_bytes()

    try:
        if output_format == "JPEG":
            # JPEG ไม่รองรับ alpha → แปลงเป็น RGB ก่อน
            rgb_canvas = canvas.convert("RGB")
            save_kwargs = {"format": "JPEG", "quality": jpeg_quality, "dpi": (resolved_dpi, resolved_dpi)}
            if srgb_icc:
                save_kwargs["icc_profile"] = srgb_icc
            try:
                rgb_canvas.save(output_path, **save_kwargs)
            except Exception:
                save_kwargs.pop("icc_profile", None)
                rgb_canvas.save(output_path, **save_kwargs)
            rgb_canvas.close()
        else:
            save_kwargs = {"format": "PNG", "dpi": (resolved_dpi, resolved_dpi)}
            if srgb_icc:
                save_kwargs["icc_profile"] = srgb_icc
            try:
                canvas.save(output_path, **save_kwargs)
            except Exception:
                save_kwargs.pop("icc_profile", None)
                canvas.save(output_path, **save_kwargs)

        canvas.close()
    except Exception as e:
        raise ExportError(f"เซฟไฟล์ output ไม่ได้: {output_path} — {e}") from e

    abs_output = os.path.abspath(output_path)
    logger.info("✅ เซฟไฟล์เรียบร้อย: %s", abs_output)
    return abs_output


# ---------------------------------------------------------------------------
# CLI / Quick Test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import json
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    # ตัวอย่างการใช้งาน — รันจาก command line:
    #   python image_composer.py template.png photo1.jpg photo2.jpg layout.json
    #
    # layout.json:
    # {
    #     "total_photos": 2,
    #     "slots": [
    #         {"x": 100, "y": 150, "width": 400, "height": 300},
    #         {"x": 550, "y": 150, "width": 400, "height": 300}
    #     ]
    # }

    if len(sys.argv) < 4:
        print("Usage: python image_composer.py <template.png> <photo1> [photo2 ...] <layout.json>")
        print()
        print("  template.png  — กรอบรูป PNG (พื้นโปร่งใส)")
        print("  photo1, ...   — รูปถ่ายจากกล้อง")
        print("  layout.json   — ไฟล์ JSON ที่บอกพิกัด slots")
        sys.exit(1)

    template_path = sys.argv[1]
    layout_json_path = sys.argv[-1]
    photo_list = sys.argv[2:-1]

    with open(layout_json_path, "r", encoding="utf-8") as f:
        layout = json.load(f)

    result = merge_photobooth(template_path, photo_list, layout)
    print(f"Output: {result}")
