"""
Automated Unit Tests สำหรับการอัปเกรด NUMediaBooth v2 (Phases 1-6)
รันด้วย: python -m unittest tests/test_v2_upgrades.py -v
"""

import io
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

# เพิ่ม root โปรเจกต์เข้า sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageCms
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication

import camera_utils
import gdrive_module
import image_composer
from sound_manager import SoundManager
from ui.capture_widget import (
    CameraCaptureWidget,
    compute_countdown_font_px,
    compute_placeholder_font_px,
    compute_processing_font_px,
)
from ui.finish_widget import FinishWidget, generate_qr_pixmap
from ui.styles import compute_ui_scale, scaled_px


class _MockPixelFormat:
    def __init__(self, name: str):
        self.name = name

    def __str__(self) -> str:
        return self.name


class _MockCameraFormat:
    """จำลอง QCameraFormat สำหรับทดสอบ camera_utils"""

    def __init__(self, width: int, height: int, min_fps: float, max_fps: float, pixel_format: str):
        self._size = QSize(width, height)
        self._min_fps = float(min_fps)
        self._max_fps = float(max_fps)
        self._pixel_format = _MockPixelFormat(pixel_format)

    def resolution(self) -> QSize:
        return self._size

    def minFrameRate(self) -> float:
        return self._min_fps

    def maxFrameRate(self) -> float:
        return self._max_fps

    def pixelFormat(self):
        return self._pixel_format


class TestV2Upgrades(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(sys.argv)

    # ------------------------------------------------------------------
    # Phase 1: Responsive UI & Capture Font Pixel Sizing
    # ------------------------------------------------------------------
    def test_responsive_ui_scale_helpers(self) -> None:
        self.assertAlmostEqual(compute_ui_scale(1920, 1080), 1.0)
        self.assertAlmostEqual(compute_ui_scale(1000, 600), 0.70)   # clamped min
        self.assertAlmostEqual(compute_ui_scale(3840, 2160), 1.50)  # clamped max
        self.assertEqual(scaled_px(14, 0.70, min_px=12), 12)
        self.assertEqual(scaled_px(20, 1.50, max_px=28), 28)

    def test_capture_font_pixel_sizing(self) -> None:
        # Slot เล็กมากๆ -> ต้องติด floor min
        self.assertEqual(compute_countdown_font_px(50, 40), 32)
        self.assertEqual(compute_placeholder_font_px(80, 60), 18)
        self.assertEqual(compute_processing_font_px(400, 300), 24)

        # Slot ขนาดปกติ (เช่น 373x283 ใน NUMEDIA.json)
        self.assertEqual(compute_countdown_font_px(373, 283), int(283 * 0.42))
        self.assertEqual(compute_placeholder_font_px(373, 283), int(283 * 0.16))

        # Slot ขนาดใหญ่ (เช่น Template 2400x3600)
        self.assertEqual(compute_countdown_font_px(1000, 800), int(800 * 0.42))
        self.assertEqual(compute_processing_font_px(2400, 3600), int(2400 * 0.045))

        # ตรวจว่า CameraCaptureWidget ใช้ pixelSize (ไม่ใช่ pointSize) บน countdown_item
        widget = CameraCaptureWidget()
        try:
            widget._set_countdown_font_px(compute_countdown_font_px(600, 400))
            self.assertEqual(widget.countdown_item.font().pixelSize(), int(400 * 0.42))
            self.assertEqual(widget.countdown_item.font().pointSize(), -1)
        finally:
            widget.deleteLater()

    # ------------------------------------------------------------------
    # Phase 2: Camera Utils (FPS == 0, Multi-Res, Low FPS vs 30 FPS)
    # ------------------------------------------------------------------
    def test_camera_utils_eos_webcam_zero_fps(self) -> None:
        eos_fmt = _MockCameraFormat(1280, 720, 0.0, 0.0, "Format_YUV420P")
        best = camera_utils.select_best_format([eos_fmt])
        self.assertIs(best, eos_fmt, "ต้องไม่คัดทิ้ง format ที่ FPS == 0.0 (EOS Webcam Utility)")

        label = camera_utils.format_to_label(eos_fmt)
        self.assertEqual(label, "1280x720 (YUV420P)")
        self.assertNotIn("0fps", label.lower())

        is_low, max_w, max_h = camera_utils.is_low_resolution_camera([eos_fmt])
        self.assertTrue(is_low)
        self.assertEqual((max_w, max_h), (1280, 720))

    def test_camera_utils_multi_resolution_selection(self) -> None:
        f_vga = _MockCameraFormat(640, 480, 30.0, 30.0, "Format_NV12")
        f_hd = _MockCameraFormat(1280, 720, 30.0, 30.0, "Format_Jpeg")
        f_fhd = _MockCameraFormat(1920, 1080, 30.0, 30.0, "Format_NV12")

        best = camera_utils.select_best_format([f_vga, f_hd, f_fhd])
        self.assertIs(best, f_fhd)

        is_low, max_w, max_h = camera_utils.is_low_resolution_camera([f_vga, f_hd, f_fhd])
        self.assertFalse(is_low)
        self.assertEqual((max_w, max_h), (1920, 1080))

        # ทดสอบ resolve ด้วย key และ fallback
        hd_key = camera_utils.format_to_key(f_hd)
        self.assertIs(camera_utils.resolve_camera_format([f_vga, f_hd, f_fhd], hd_key), f_hd)
        self.assertIs(camera_utils.resolve_camera_format([f_vga, f_hd, f_fhd], "nonexistent_key"), f_fhd)

    def test_camera_utils_fps_priority_same_resolution(self) -> None:
        f_slow = _MockCameraFormat(1920, 1080, 5.0, 10.0, "Format_Jpeg")
        f_zero = _MockCameraFormat(1920, 1080, 0.0, 0.0, "Format_NV12")
        f_fast = _MockCameraFormat(1920, 1080, 30.0, 30.0, "Format_YUV420P")

        ranked = camera_utils.rank_camera_formats([f_slow, f_zero, f_fast])
        # >=24fps (30fps) ต้องชนะ 0fps (unspecified) และ 0fps ต้องชนะ <15fps (10fps)
        self.assertEqual(ranked, [f_fast, f_zero, f_slow])

    # ------------------------------------------------------------------
    # Phase 4: Sound Manager WAV Fallback & Enable/Disable Config
    # ------------------------------------------------------------------
    def test_sound_manager_fallback_wav_and_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sm = SoundManager(fallback_dir=tmpdir)
            self.assertTrue(os.path.isfile(sm.countdown_wav_path))
            self.assertTrue(os.path.isfile(sm.shutter_wav_path))

            # ตรวจ WAV header ทั้ง 2 ไฟล์
            for wav_path in (sm.countdown_wav_path, sm.shutter_wav_path):
                with wave.open(wav_path, "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getsampwidth(), 2)
                    self.assertEqual(wf.getframerate(), 44100)
                    self.assertGreater(wf.getnframes(), 1000)

            # ทดสอบเปิด/ปิดเสียงผ่าน configure
            sm.configure(enabled=False, countdown_enabled=True, shutter_enabled=True, volume_0_100=80)
            self.assertFalse(sm.play_countdown_beep())
            self.assertFalse(sm.play_shutter())

            sm.configure(enabled=True, countdown_enabled=False, shutter_enabled=True, volume_0_100=80)
            self.assertFalse(sm.play_countdown_beep())

            sm.configure(enabled=True, countdown_enabled=True, shutter_enabled=False, volume_0_100=80)
            self.assertFalse(sm.play_shutter())

            sm.configure(enabled=True, countdown_enabled=True, shutter_enabled=True, volume_0_100=0)
            self.assertFalse(sm.play_countdown_beep())
            self.assertFalse(sm.play_shutter())

    # ------------------------------------------------------------------
    # Phase 5: Image Composer (EXIF Orientation + sRGB ICC + 300 DPI + High-Res)
    # ------------------------------------------------------------------
    def test_image_composer_exif_srgb_dpi_and_highres_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1) สร้างภาพถ่ายแนวนอน 400x200: ครึ่งซ้ายสีแดง (255,0,0), ครึ่งขวาสีน้ำเงิน (0,0,255)
            #    ติด EXIF Orientation = 6 (Rotate 90 CW) -> หลัง exif_transpose ต้องเป็น 200x400
            #    โดยด้านบนเป็นสีแดง และด้านล่างเป็นสีน้ำเงิน!
            raw_photo = Image.new("RGB", (400, 200), (0, 0, 255))
            for x in range(200):
                for y in range(200):
                    raw_photo.putpixel((x, y), (255, 0, 0))

            # แนบ non-sRGB ICC profile (ใช้ LAB -> ไม่ใช่ sRGB โดยตรง หรือสร้าง profile RGB แล้วฝัง)
            # ทดสอบแปลงด้วย CMYK / Lab หรือสร้าง sRGB-variant profile จาก ImageCms
            # สร้างโปรไฟล์จริงที่แปลงเข้า sRGB ได้ (ImageCms.createProfile("XYZ") หรือ CMYK -> ลองแปลงภาพ RGB ที่ติดโปรไฟล์จริง)
            # ใช้ profile แบบ RGB จาก PIL (createProfile("sRGB") และทดสอบกรณีที่มี icc_profile อยู่จริง + ทดสอบภาพ CMYK ด้วย)
            srgb_bytes = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
            exif = raw_photo.getexif()
            exif[274] = 6  # Orientation = Rotate 90 CW

            photo_path = os.path.join(tmpdir, "photo_exif.jpg")
            raw_photo.save(photo_path, format="JPEG", quality=98, exif=exif.tobytes(), icc_profile=srgb_bytes)

            # สร้าง Template โปร่งใส 1200x1800 (ช่องเต็ม 1 ช่อง 600x1200)
            tpl_path = os.path.join(tmpdir, "template.png")
            tpl = Image.new("RGBA", (1200, 1800), (0, 0, 0, 0))
            tpl.save(tpl_path, format="PNG")

            layout = {
                "total_photos": 1,
                "slots": [{"x": 300, "y": 300, "width": 600, "height": 1200, "angle": 0}],
            }

            out_path = image_composer.merge_photobooth(tpl_path, [photo_path], layout, output_dir=tmpdir)
            with Image.open(out_path) as out_img:
                self.assertEqual(out_img.size, (1200, 1800))
                # ตรวจ DPI = (300, 300)
                dpi = out_img.info.get("dpi")
                self.assertIsNotNone(dpi)
                self.assertAlmostEqual(dpi[0], 300, delta=1)
                self.assertAlmostEqual(dpi[1], 300, delta=1)
                # ตรวจว่ามี sRGB ICC profile ฝังอยู่
                out_icc = out_img.info.get("icc_profile")
                self.assertIsNotNone(out_icc)
                prof_name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(out_icc)))
                self.assertIn("srgb", prof_name.lower())

                # ตรวจทิศทางภาพหลัง EXIF transpose:
                # ตรงบนของ slot (x=600, y=450) ต้องออกโทนแดง, ล่างของ slot (x=600, y=1350) ต้องออกโทนน้ำเงิน
                top_r, top_g, top_b, _ = out_img.getpixel((600, 450))
                bot_r, bot_g, bot_b, _ = out_img.getpixel((600, 1350))
                self.assertGreater(top_r, 200)
                self.assertLess(top_b, 60)
                self.assertGreater(bot_b, 200)
                self.assertLess(bot_r, 60)

            # 2) ทดสอบ Template ความละเอียดสูง 2400x3600 -> ต้องไม่ถูกย่อทิ้ง!
            hi_tpl_path = os.path.join(tmpdir, "template_hi.png")
            Image.new("RGBA", (2400, 3600), (0, 0, 0, 0)).save(hi_tpl_path, format="PNG")
            hi_layout = {
                "total_photos": 1,
                "slots": [{"x": 200, "y": 200, "width": 800, "height": 1200, "angle": 0}],
            }
            hi_out_path = image_composer.merge_photobooth(hi_tpl_path, [photo_path], hi_layout, output_dir=tmpdir)
            with Image.open(hi_out_path) as hi_img:
                self.assertEqual(hi_img.size, (2400, 3600))

            # 3) ทดสอบ _normalize_photo_srgb กับ non-sRGB (Lab profile) -> แปลงเป็น RGBA sRGB จริงโดยไม่ error
            #    ค่า LAB (L=128, a=180, b=160) -> เมื่อแปลงสีจริงต้องได้ค่า RGB ที่เปลี่ยนจาก raw byte (128,180,160)
            lab_img = Image.new("LAB", (32, 32), (128, 180, 160))
            lab_icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
            lab_img.info["icc_profile"] = lab_icc
            with self.assertNoLogs("image_composer", level="WARNING"):
                norm_img = image_composer._normalize_photo_srgb(lab_img)
            self.assertEqual(norm_img.mode, "RGBA")
            self.assertEqual(norm_img.size, (32, 32))
            self.assertNotEqual(norm_img.getpixel((16, 16))[:3], (128, 180, 160))

    # ------------------------------------------------------------------
    # Phase 6: GDrive JPEG Compression & Mock GAS Response Parsing
    # ------------------------------------------------------------------
    def test_gdrive_jpeg_compression_and_gas_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # สร้างไฟล์ PNG ขนาด 1200x1800 จำลองภาพถ่ายจริง (smooth gradient + natural variation)
            png_path = os.path.join(tmpdir, "photobooth_master.png")
            import numpy as np
            yy, xx = np.mgrid[0:1800, 0:1200]
            rng = np.random.default_rng(42)
            noise = rng.integers(-6, 7, size=(1800, 1200, 3), dtype=np.int16)
            r = np.clip((xx / 1200.0 * 220 + np.sin(yy / 60.0) * 20).astype(np.int16) + noise[:, :, 0], 0, 255)
            g = np.clip((yy / 1800.0 * 210 + np.cos(xx / 50.0) * 20).astype(np.int16) + noise[:, :, 1], 0, 255)
            b = np.clip(((xx + yy) / 3000.0 * 200 + 25).astype(np.int16) + noise[:, :, 2], 0, 255)
            a = np.full((1800, 1200), 255, dtype=np.uint8)
            arr = np.stack([r.astype(np.uint8), g.astype(np.uint8), b.astype(np.uint8), a], axis=-1)
            img = Image.fromarray(arr, mode="RGBA")
            img.save(png_path, format="PNG")
            orig_size = os.path.getsize(png_path)
            orig_bytes = Path(png_path).read_bytes()

            jpeg_bytes, upload_name = gdrive_module.prepare_upload_jpeg_payload(png_path, quality=90)
            self.assertEqual(upload_name, "photobooth_master.jpg")
            self.assertLess(len(jpeg_bytes), orig_size, "JPEG BytesIO ต้องมีขนาดเล็กกว่าไฟล์ PNG ต้นฉบับ")

            # ตรวจว่าเป็น valid JPEG และขนาดภาพเท่าเดิม
            with Image.open(io.BytesIO(jpeg_bytes)) as parsed_jpg:
                self.assertEqual(parsed_jpg.format, "JPEG")
                self.assertEqual(parsed_jpg.size, (1200, 1800))

            # ตรวจว่าไฟล์ Master PNG ต้นฉบับไม่ถูกลบหรือแก้ไข
            self.assertEqual(Path(png_path).read_bytes(), orig_bytes)

            # ทดสอบแกะ response ของ GAS (success & error)
            ok, url, file_id, err = gdrive_module.parse_gas_response({
                "status": "success",
                "url": "https://drive.google.com/file/d/ABC123XYZ/view",
                "id": "ABC123XYZ",
            })
            self.assertTrue(ok)
            self.assertEqual(url, "https://drive.google.com/file/d/ABC123XYZ/view")
            self.assertEqual(file_id, "ABC123XYZ")
            self.assertEqual(err, "")

            ok_err, url_err, id_err, msg_err = gdrive_module.parse_gas_response({
                "status": "error",
                "message": "Folder not found",
            })
            self.assertFalse(ok_err)
            self.assertEqual(url_err, "")
            self.assertEqual(id_err, "")
            self.assertEqual(msg_err, "Folder not found")

    # ------------------------------------------------------------------
    # Phase 6: FinishWidget Progressive QR State Transitions
    # ------------------------------------------------------------------
    def test_finish_widget_progressive_qr_states(self) -> None:
        folder_id = "TEST_FOLDER_123"
        folder_qr = generate_qr_pixmap(f"https://drive.google.com/drive/folders/{folder_id}")
        self.assertFalse(folder_qr.isNull())

        fw = FinishWidget()
        try:
            # 1) Uploading state
            fw.setup_uploading(folder_qr, folder_id)
            self.assertEqual(fw.state, "uploading")
            self.assertIn("กำลังอัปโหลด", fw.lbl_instruction.text())
            self.assertFalse(fw.btn_toggle_qr.isHidden())
            self.assertTrue(fw.btn_retry_upload.isHidden())
            self.assertTrue(fw._fallback_timer.isActive())

            # 2) Fallback after 10s timeout
            fw._on_upload_fallback_timeout()
            self.assertEqual(fw.state, "uploading_fallback")
            self.assertIn("โฟลเดอร์รวม", fw.lbl_instruction.text())

            # 3) Upload completes -> Photo QR
            fw.set_photo_qr("https://drive.google.com/file/d/PHOTO_999/view", "PHOTO_999")
            self.assertEqual(fw.state, "photo")
            self.assertIn("รูปล่าสุด", fw.lbl_instruction.text())
            self.assertFalse(fw._fallback_timer.isActive())
            self.assertFalse(fw.btn_toggle_qr.isHidden())
            self.assertTrue(fw.btn_retry_upload.isHidden())
            self.assertIsNotNone(fw._photo_qr_pixmap)
            self.assertFalse(fw._photo_qr_pixmap.isNull())

            # 4) Toggle to Folder QR and back to Photo QR
            fw._on_toggle_qr_clicked()
            self.assertEqual(fw.state, "photo_showing_folder")
            fw._on_toggle_qr_clicked()
            self.assertEqual(fw.state, "photo")

            # 5) Error state -> fallback to folder QR + Retry button visible
            fw.set_upload_failed("Connection timeout")
            self.assertEqual(fw.state, "error")
            self.assertFalse(fw.btn_retry_upload.isHidden())
            self.assertTrue(fw.btn_toggle_qr.isHidden())

            # 6) Direct Folder mode (Home logo shortcut)
            fw.setup_finish(folder_qr, folder_id)
            self.assertEqual(fw.state, "folder")
            self.assertTrue(fw.btn_toggle_qr.isHidden())
            self.assertTrue(fw.btn_retry_upload.isHidden())
        finally:
            fw.deleteLater()


if __name__ == "__main__":
    unittest.main()
