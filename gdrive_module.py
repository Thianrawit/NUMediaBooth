import base64
import io
import logging
import os

import requests
from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

from image_composer import _get_srgb_icc_bytes, _normalize_photo_srgb
from logger_setup import save_crash_dump

logger = logging.getLogger(__name__)

GAS_WEBAPP_URL = "https://script.google.com/macros/s/AKfycbzQ2G4bDqCR-B0iMXXRgXWTSuE1GFLrxBwaLbItWcGHxLg-Fnxya-BNnJ7TmSLIsvqw/exec"  # <-- ใส่ Web App URL กลางที่นี่


MAX_GAS_UPLOAD_BYTES = int(4.5 * 1024 * 1024)  # 4.5 MB เกณฑ์ปลอดภัยสำหรับ GAS Timeout 60 วิ


def _encode_jpeg_bytes(rgb_img: Image.Image, quality: int, srgb_icc: bytes | None) -> bytes:
    buf = io.BytesIO()
    save_kwargs = {"format": "JPEG", "quality": quality, "optimize": True}
    if srgb_icc:
        save_kwargs["icc_profile"] = srgb_icc
    try:
        rgb_img.save(buf, **save_kwargs)
    except Exception:
        save_kwargs.pop("icc_profile", None)
        rgb_img.save(buf, **save_kwargs)
    return buf.getvalue()


def prepare_upload_jpeg_payload(
    file_path: str,
    quality: int = 89,
    max_bytes: int = MAX_GAS_UPLOAD_BYTES,
    fallback_quality: int = 82,
) -> tuple[bytes, str]:
    """แปลงไฟล์ภาพ (โดยไม่แตะไฟล์ Master ต้นฉบับ) เป็น JPEG sRGB ใน memory (BytesIO)
    เพื่อลดขนาด payload และให้ตรงกับ MIME 'image/jpeg' ของ GAS/Code.gs
    หากขนาดเกิน max_bytes (ค่าเริ่มต้น 4.5 MB) จะลด JPEG quality เป็น fallback_quality (82) อัตโนมัติ

    Returns:
        (jpeg_bytes, jpeg_filename)
    """
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"ไม่พบไฟล์: {file_path}")

    stem = os.path.splitext(os.path.basename(file_path))[0]
    jpeg_filename = f"{stem}.jpg"

    with Image.open(file_path) as img:
        img.load()
        normalized_rgba = _normalize_photo_srgb(img)
        # แปลง RGBA -> RGB บนพื้นขาว (รองรับกรณีมี alpha)
        rgb_bg = Image.new("RGB", normalized_rgba.size, (255, 255, 255))
        rgb_bg.paste(normalized_rgba, mask=normalized_rgba.getchannel("A"))
        normalized_rgba.close()

        srgb_icc = _get_srgb_icc_bytes()
        jpeg_bytes = _encode_jpeg_bytes(rgb_bg, quality=quality, srgb_icc=srgb_icc)

        if len(jpeg_bytes) > max_bytes and quality > fallback_quality:
            logger.info(
                "ไฟล์ JPEG (%d quality) ขนาด %.2f MB เกินเกณฑ์ %.2f MB — ลดเป็น quality=%d อัตโนมัติ",
                quality,
                len(jpeg_bytes) / (1024 * 1024),
                max_bytes / (1024 * 1024),
                fallback_quality,
            )
            jpeg_bytes = _encode_jpeg_bytes(rgb_bg, quality=fallback_quality, srgb_icc=srgb_icc)

        rgb_bg.close()
        logger.info(
            "เตรียมไฟล์ JPEG สำหรับอัปโหลดสำเร็จ: %s (%.1f KB / %.2f MB)",
            jpeg_filename,
            len(jpeg_bytes) / 1024.0,
            len(jpeg_bytes) / (1024.0 * 1024.0),
        )
        return jpeg_bytes, jpeg_filename


def parse_gas_response(result: dict) -> tuple[bool, str, str, str]:
    """แกะผลลัพธ์ JSON จาก GAS/Code.gs

    Returns:
        (is_success, file_url, file_id, error_message)
    """
    if not isinstance(result, dict):
        return False, "", "", "Invalid response format from GAS"
    if result.get("status") == "success":
        return True, str(result.get("url", "") or ""), str(result.get("id", "") or ""), ""
    return False, "", "", str(result.get("message", "Unknown error from GAS"))


class GoogleDriveUploadThread(QThread):
    """
    เธรดสำหรับอัปโหลดภาพไป Google Drive ผ่าน Google Apps Script (Web App)
    ไม่ทำให้ UI หลักค้าง
    """
    upload_success = pyqtSignal(str)         # ส่ง URL รูปกลับมา (backward compatible)
    upload_completed = pyqtSignal(str, str)  # ส่ง (file_url, file_id) กลับมา
    upload_failed = pyqtSignal(str)          # ส่งข้อความ Error กลับมา

    def __init__(self, file_path: str, folder_id: str) -> None:
        super().__init__()
        self.file_path = file_path
        self.folder_id = folder_id

    def run(self) -> None:
        try:
            if not os.path.exists(self.file_path):
                self.upload_failed.emit(f"ไม่พบไฟล์: {self.file_path}")
                return

            if not GAS_WEBAPP_URL.startswith("http"):
                self.upload_failed.emit("URL ไม่ถูกต้อง กรุณาตั้งค่า GAS_WEBAPP_URL ใน gdrive_module.py")
                return

            logger.info("เริ่มเตรียมไฟล์ JPEG และอัปโหลด %s ไปยัง Google Drive ผ่าน Web App", self.file_path)

            jpeg_bytes, upload_filename = prepare_upload_jpeg_payload(self.file_path, quality=89)
            encoded_string = base64.b64encode(jpeg_bytes).decode("utf-8")

            orig_kb = os.path.getsize(self.file_path) / 1024.0
            jpg_kb = len(jpeg_bytes) / 1024.0
            logger.info(
                "บีบอัด JPEG สำหรับอัปโหลดสำเร็จ: %s (Master %.1f KB -> Upload %.1f KB / %.2f MB)",
                upload_filename,
                orig_kb,
                jpg_kb,
                jpg_kb / 1024.0,
            )

            payload = {
                "image": encoded_string,
                "folder_id": self.folder_id,
                "filename": upload_filename,
            }

            # ส่ง POST request ไปที่ Google Apps Script
            response = requests.post(GAS_WEBAPP_URL, json=payload, timeout=60)
            response.raise_for_status()

            # อ่านผลลัพธ์
            result = response.json()
            is_ok, file_url, file_id, err_msg = parse_gas_response(result)
            if is_ok:
                logger.info("อัปโหลดสำเร็จ: url=%s id=%s", file_url, file_id)
                self.upload_success.emit(file_url)
                self.upload_completed.emit(file_url, file_id)
            else:
                logger.error("อัปโหลดไม่สำเร็จ (GAS Error): %s", err_msg)
                self.upload_failed.emit(err_msg)

        except Exception as e:
            logger.error("เกิดข้อผิดพลาดในการอัปโหลดรูป: %s", e)
            save_crash_dump(self.file_path, "gdrive_upload_failed")
            self.upload_failed.emit(str(e))
