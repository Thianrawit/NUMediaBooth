"""
MainWindow — หน้าต่างหลักที่ใช้ QStackedWidget สลับหน้า
=========================================================
จัดการ Navigation ระหว่าง 3 หน้า:
    0 = HomeWidget
    1 = TemplateSelectWidget
    2 = SettingWidget

Signal จากแต่ละ Widget จะถูก connect ไว้ที่นี่
เพื่อให้ MainWindow เป็น "ผู้ควบคุม" การสลับหน้าจอเพียงจุดเดียว
"""

import os
import logging

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QMainWindow,
    QStackedWidget,
    QMessageBox,
    QDialog,
)

from image_composer import merge_photobooth
from config_manager import ConfigManager
from printer_module import silent_print_photo
from printer_monitor import check_printer_status
from gdrive_module import GoogleDriveUploadThread

from ui.home_widget import HomeWidget
from ui.template_select_widget import TemplateSelectWidget
from ui.setting_widget import SettingWidget
from ui.capture_widget import CameraCaptureWidget
from ui.finish_widget import FinishWidget
from ui.printer_alert_dialog import PrinterAlertDialog
from ui.styles import (
    GLOBAL_STYLESHEET,
    build_global_stylesheet,
    compute_ui_scale,
    init_app_font_and_locale,
)
from path_manager import get_resource_path, get_documents_path
import qrcode

logger = logging.getLogger(__name__)


# ==================== Page Index Constants ====================
PAGE_HOME = 0
PAGE_TEMPLATE_SELECT = 1
PAGE_SETTINGS = 2
PAGE_CAPTURE = 3
PAGE_FINISH = 4

class ImageProcessorThread(QThread):
    """Thread สำหรับทำงานรวมภาพและ Upscaling อยู่เบื้องหลังเพื่อไม่ให้ UI ค้าง"""
    process_finished = pyqtSignal(str)
    process_failed = pyqtSignal(str)

    def __init__(
        self,
        template_image_path: str,
        photo_paths: list[str],
        layout_config: dict,
        output_dir: str,
        target_dpi: int = 600,
    ):
        super().__init__()
        self.template_image_path = template_image_path
        self.photo_paths = photo_paths
        self.layout_config = layout_config
        self.output_dir = output_dir
        self.target_dpi = target_dpi

    def run(self):
        try:
            output_path = merge_photobooth(
                template_image_path=self.template_image_path,
                photo_paths=self.photo_paths,
                layout_config=self.layout_config,
                output_dir=self.output_dir,
                target_dpi=self.target_dpi,
            )
            self.process_finished.emit(output_path)
        except Exception as e:
            self.process_failed.emit(str(e))


class MainWindow(QMainWindow):
    """หน้าต่างหลักของ NUMediaBooth

    ใช้ QStackedWidget ในการสลับระหว่าง 3 หน้า:
        - Home (index 0)
        - Template Select (index 1)
        - Settings (index 2)

    Attributes:
        home_widget: หน้า Home
        template_widget: หน้าเลือก Template
        setting_widget: หน้าตั้งค่า
        stacked: QStackedWidget สำหรับสลับหน้า
    """

    def __init__(self) -> None:
        super().__init__()

        self.setWindowTitle("NU Media Booth — Photobooth")
        self.setMinimumSize(860, 540)
        self.resize(1200, 800)

        # ตั้ง font, locale บังคับเลขอารบิก และ stylesheet ทั้งแอป
        from PyQt6.QtWidgets import QApplication
        init_app_font_and_locale(QApplication.instance())
        self._current_ui_scale = compute_ui_scale(self.width(), self.height())
        self.setStyleSheet(build_global_stylesheet(self._current_ui_scale))

        # Debounce Timer สำหรับปรับ Global QSS เมื่อหน้าต่างเปลี่ยนขนาด (>3%)
        self._resize_debounce_timer = QTimer(self)
        self._resize_debounce_timer.setSingleShot(True)
        self._resize_debounce_timer.setInterval(80)
        self._resize_debounce_timer.timeout.connect(self._apply_responsive_stylesheet)

        logger.info("Initializing MainWindow")

        self._templates_dir = get_resource_path(os.path.join("assets", "templates"))
        
        # โหลดการตั้งค่า
        self.config_manager = ConfigManager()
        
        # เตรียมตัวแปรสำหรับ Caching QR Code และติดตาม session การอัปโหลด
        self.cached_qr_pixmap = None
        self._upload_session_id = 0
        gdrive_id = self.config_manager.get("gdrive_folder_id", "")
        if gdrive_id:
            self._update_qr_cache(gdrive_id)
            
        if self.config_manager.get("fullscreen", False):
            self.showFullScreen()

        self._init_pages()
        
        # นำการตั้งค่าไปใส่ใน SettingWidget
        self.setting_widget.set_settings(self.config_manager.get_all())
        
        # ส่งรหัสผ่านจาก config ให้ HomeWidget เผื่อต้องการเปลี่ยน
        self.home_widget.admin_password = self.config_manager.get("admin_password", "1234")
        self.home_widget.password_enabled = self.config_manager.get("password_enabled", True)

        self._connect_signals()

        # Global Shortcut สำหรับ F11 เต็มจอทุกหน้า
        self.f11_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F11), self)
        self.f11_shortcut.activated.connect(self._toggle_fullscreen)

        # เริ่มที่หน้า Home
        self.navigate_to(PAGE_HOME)
        logger.info("MainWindow พร้อมใช้งาน")

    # ------------------------------------------------------------------
    # Page Initialization
    # ------------------------------------------------------------------

    def _update_qr_cache(self, folder_id: str) -> None:
        """สร้างและแคช QR Code สำหรับ Google Drive Folder"""
        if not folder_id:
            self.cached_qr_pixmap = None
            return
            
        try:
            drive_url = f"https://drive.google.com/drive/folders/{folder_id}"
            
            # สร้าง QR Code
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=2,
            )
            qr.add_data(drive_url)
            qr.make(fit=True)
            
            img = qr.make_image(fill_color="black", back_color="white")
            pil_image = (img.get_image() if hasattr(img, "get_image") else img).convert("RGB")
            
            # Backup ลงไฟล์
            save_dir = get_documents_path("saveSetting")
            os.makedirs(save_dir, exist_ok=True)
            cache_path = os.path.join(save_dir, "qr_cache.png")
            
            # เซฟไฟล์รูปลงดิสก์
            pil_image.save(cache_path)
            
            # โหลดเป็น QPixmap จากไฟล์แทนการแปลงตรงๆ เพื่อป้องกันปัญหา Memory (C++ Assertion/Crash)
            self.cached_qr_pixmap = QPixmap(cache_path)
            
            logger.info("สร้าง Cache QR Code สำหรับ GDrive ID: %s เรียบร้อย", folder_id)
        except Exception as e:
            logger.error("เกิดข้อผิดพลาดในการสร้าง Cache QR Code: %s", e)
            self.cached_qr_pixmap = None

    def _init_pages(self) -> None:
        """สร้าง QStackedWidget และเพิ่ม 3 หน้าเข้าไป"""
        self.stacked = QStackedWidget()
        self.setCentralWidget(self.stacked)

        # Page 0: Home
        self.home_widget = HomeWidget(config_manager=self.config_manager)
        self.stacked.addWidget(self.home_widget)  # index 0

        # Page 1: Template Select
        self.template_widget = TemplateSelectWidget(
            templates_dir=self._templates_dir,
        )
        self.stacked.addWidget(self.template_widget)  # index 1

        # Page 2: Settings
        self.setting_widget = SettingWidget(
            templates_dir=self._templates_dir,
        )
        self.stacked.addWidget(self.setting_widget)  # index 2

        # Page 3: Capture
        self.capture_widget = CameraCaptureWidget()
        self.stacked.addWidget(self.capture_widget)  # index 3

        # Page 4: Finish
        self.finish_widget = FinishWidget(self)
        self.stacked.addWidget(self.finish_widget)  # index 4

    # ------------------------------------------------------------------
    # Signal Connections
    # ------------------------------------------------------------------

    def _connect_signals(self) -> None:
        """เชื่อม Signal จากทุก Widget กับ navigation logic"""

        # ----- Home -----
        self.home_widget.start_clicked.connect(
            lambda: self.navigate_to(PAGE_TEMPLATE_SELECT)
        )
        self.home_widget.settings_clicked.connect(
            lambda: self.navigate_to(PAGE_SETTINGS)
        )
        self.home_widget.logo_clicked.connect(
            self._on_home_logo_clicked
        )

        # ----- Template Select -----
        self.template_widget.back_clicked.connect(
            lambda: self.navigate_to(PAGE_HOME)
        )
        self.template_widget.template_selected.connect(
            self._on_template_selected
        )

        # ----- Settings -----
        self.setting_widget.back_clicked.connect(
            lambda: self.navigate_to(PAGE_HOME)
        )
        self.setting_widget.settings_saved.connect(
            self._on_settings_saved
        )
        self.setting_widget.template_added.connect(
            self._on_template_added
        )

        # ----- Capture -----
        self.capture_widget.cancel_clicked.connect(
            lambda: self.navigate_to(PAGE_TEMPLATE_SELECT)
        )
        self.capture_widget.back_home_clicked.connect(
            lambda: self.navigate_to(PAGE_HOME)
        )
        self.capture_widget.capture_finished.connect(
            self._on_capture_finished
        )
        
        # ----- Finish -----
        self.finish_widget.back_home_clicked.connect(
            lambda: self.navigate_to(PAGE_HOME)
        )
        self.finish_widget.retry_upload_clicked.connect(
            self._retry_last_gdrive_upload
        )

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def navigate_to(self, page_index: int) -> None:
        """สลับไปหน้าที่กำหนด

        Args:
            page_index: ใช้ค่า PAGE_HOME, PAGE_TEMPLATE_SELECT, PAGE_SETTINGS
        """
        if page_index < 0 or page_index >= self.stacked.count():
            logger.warning("หน้า index %d ไม่มีอยู่", page_index)
            return

        # Refresh data เมื่อเข้าหน้า
        if page_index == PAGE_TEMPLATE_SELECT:
            self.template_widget.refresh_templates()

        self.stacked.setCurrentIndex(page_index)

        page_names = {
            PAGE_HOME: "Home",
            PAGE_TEMPLATE_SELECT: "Template Select",
            PAGE_SETTINGS: "Settings",
            PAGE_CAPTURE: "Capture",
            PAGE_FINISH: "Finish",
        }
        logger.info("สลับไปหน้า: %s (index %d)", page_names.get(page_index), page_index)

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------
    
    def keyPressEvent(self, event):
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_resize_debounce_timer"):
            self._resize_debounce_timer.start()

    def _apply_responsive_stylesheet(self) -> None:
        """อัปเดต Global QSS เฉพาะเมื่อ ui scale เปลี่ยนเกิน 3% เพื่อไม่ให้รีสไตล์รัวๆ"""
        new_scale = compute_ui_scale(self.width(), self.height())
        if abs(new_scale - self._current_ui_scale) > 0.03:
            self._current_ui_scale = new_scale
            self.setStyleSheet(build_global_stylesheet(new_scale))
        
    def _toggle_fullscreen(self):
        is_fullscreen = not self.isFullScreen()
        if is_fullscreen:
            self.showFullScreen()
        else:
            self.showNormal()
        self.config_manager.set("fullscreen", is_fullscreen)
        self.setting_widget.chk_fullscreen.setChecked(is_fullscreen)

    def _on_home_logo_clicked(self) -> None:
        """เมื่อกดโลโก้ในหน้าแรก ให้ข้ามไปหน้า QR Code ทันที (สำหรับคนที่ต้องการสแกนย้อนหลัง)"""
        gdrive_folder_id = self.config_manager.get("gdrive_folder_id", "")
        self.finish_widget.setup_finish(self.cached_qr_pixmap, gdrive_folder_id)
        self.navigate_to(PAGE_FINISH)

    def _on_template_selected(self, template_path: str, layout_config) -> None:
        """เมื่อเลือก Template แล้วกด Next"""
        logger.info("เลือก Template: %s", template_path)
        logger.info("Layout Config: %s", layout_config)

        # เก็บ path template เอาไว้ไปใช้ตอนรวมภาพ
        self._current_template_path = template_path
        self._current_layout_config = layout_config

        total_photos = 1
        if layout_config and "total_photos" in layout_config:
            total_photos = layout_config["total_photos"]

        # ตั้งค่าจำนวนรูปที่จะถ่าย
        camera_name = self.config_manager.get("camera_name", "")
        camera_resolution = self.config_manager.get("camera_resolution", "auto_max")
        camera_mirror_live = self.config_manager.get("camera_mirror_live", True)
        countdown_sec = self.config_manager.get("countdown_seconds", 3)
        sound_config = {
            "sound_enabled": self.config_manager.get("sound_enabled", True),
            "sound_countdown_enabled": self.config_manager.get("sound_countdown_enabled", True),
            "sound_shutter_enabled": self.config_manager.get("sound_shutter_enabled", True),
            "sound_volume": self.config_manager.get("sound_volume", 80),
        }
        self.capture_widget.setup_capture(
            total_photos=total_photos, 
            countdown_seconds=countdown_sec,
            camera_name=camera_name,
            template_path=self._current_template_path,
            layout_config=self._current_layout_config,
            camera_resolution=camera_resolution,
            camera_mirror_live=camera_mirror_live,
            sound_config=sound_config,
        )
        self.navigate_to(PAGE_CAPTURE)

    def _on_capture_finished(self, taken_photos: list[str]) -> None:
        """เมื่อถ่ายภาพครบทุกรูป
        
        Args:
            taken_photos: list ของ path รูปภาพที่ถ่ายเสร็จ
        """
        logger.info("ถ่ายภาพครบแล้ว: %s", taken_photos)
        
        if not hasattr(self, '_current_template_path') or not self._current_template_path:
            logger.error("ไม่มีข้อมูล Template ปัจจุบัน")
            QMessageBox.critical(self, "ข้อผิดพลาด", "ไม่พบข้อมูล Template กรุณากลับไปเลือกใหม่")
            self.navigate_to(PAGE_HOME)
            return
            
        if not hasattr(self, '_current_layout_config') or not self._current_layout_config:
            logger.error("ไม่มีข้อมูล Layout Config")
            QMessageBox.critical(self, "ข้อผิดพลาด", "ไม่พบข้อมูล Layout Config สำหรับ Template นี้")
            self.navigate_to(PAGE_HOME)
            return

        # ดึงโฟลเดอร์สำหรับ Export จาก Config
        export_dir = self.config_manager.get("export_path", "")
        
        if not export_dir:
            # ใช้ default ถ้าไม่ได้ตั้งค่า
            export_dir = os.path.join(os.path.expanduser("~"), "Pictures", "NUMediaBooth_Export")
            
        try:
            # 5. เริ่มรันงานประมวลผลรูป (ขยาย Canvas ตาม export_dpi + Merge) ใน QThread
            export_dpi = int(self.config_manager.get("export_dpi", 600))
            self.processor_thread = ImageProcessorThread(
                template_image_path=self._current_template_path,
                photo_paths=taken_photos,
                layout_config=self._current_layout_config,
                output_dir=export_dir,
                target_dpi=export_dpi,
            )
            self.processor_thread.process_finished.connect(self._on_processing_finished)
            self.processor_thread.process_failed.connect(self._on_processing_failed)
            self.processor_thread.start()
            
            logger.info("กำลังรวมภาพและ Upscaling อยู่ในเบื้องหลัง...")
            # ยังไม่เปลี่ยนหน้า ปล่อยให้หน้า Capture โชว์ "กำลังรวมภาพ..." ต่อไป
            
        except Exception as e:
            logger.error("เกิดข้อผิดพลาดในการเริ่มประมวลผล: %s", e)
            QMessageBox.critical(self, "ข้อผิดพลาด", str(e))
            self.navigate_to(PAGE_HOME)

    def _on_processing_finished(self, output_path: str) -> None:
        """ทำงานเมื่อรวมรูปและ Upscaling ใน ImageProcessorThread เสร็จสมบูรณ์"""
        logger.info("รวมภาพเสร็จสิ้น! เซฟไว้ที่: %s", output_path)
        
        # --- 6. ส่งพิมพ์อัตโนมัติ (Silent Print) ---
        printer_name = self.config_manager.get("printer_name", "")
        if printer_name:
            # ลูปเช็คสถานะปริ้นเตอร์
            while True:
                is_ok, err_msg = check_printer_status(printer_name)
                if is_ok:
                    logger.info("สถานะปริ้นเตอร์ปกติ ส่งรูปภาพไปพิมพ์ที่: %s", printer_name)
                    success = silent_print_photo(output_path, self.config_manager.get_all())
                    if not success:
                        logger.warning("ไม่สามารถส่งข้อมูลไปปริ้นเตอร์ได้")
                    break
                else:
                    # แสดงหน้าต่างแจ้งเตือนปริ้นเตอร์
                    alert_dialog = PrinterAlertDialog(err_msg, self)
                    result = alert_dialog.exec()
                    if result == QDialog.DialogCode.Rejected:
                        # ผู้ใช้กด Skip
                        logger.info("ผู้ใช้เลือกข้ามการพิมพ์")
                        break
                    # ถ้ากด Retry ก็จะวนลูปกลับไปเช็คสถานะใหม่
                
        # --- 7. อัปโหลดไป Google Drive + Progressive QR ---
        gdrive_folder_id = self.config_manager.get("gdrive_folder_id", "")

        self.navigate_to(PAGE_FINISH)
        if gdrive_folder_id:
            # เก็บค่าไว้เผื่อกด Retry
            self.last_upload_path = output_path
            self.last_folder_id = gdrive_folder_id
            self.finish_widget.setup_uploading(self.cached_qr_pixmap, gdrive_folder_id)
            self._start_gdrive_upload(output_path, gdrive_folder_id)
        else:
            self.finish_widget.setup_finish(self.cached_qr_pixmap, gdrive_folder_id)

    def _on_processing_failed(self, err_msg: str) -> None:
        """ทำงานเมื่อเกิดข้อผิดพลาดในการรวมรูปใน Thread"""
        logger.error("เกิดข้อผิดพลาดในการรวมภาพ: %s", err_msg)
        QMessageBox.critical(self, "ข้อผิดพลาดในการรวมภาพ", str(err_msg))
        self.navigate_to(PAGE_HOME)

    # ------------------------------------------------------------------
    # Upload Callbacks
    # ------------------------------------------------------------------
    def _start_gdrive_upload(self, file_path: str, folder_id: str) -> None:
        """เริ่มกระบวนการอัปโหลดไฟล์ไป GDrive"""
        self._upload_session_id += 1
        session_id = self._upload_session_id

        self.uploader_thread = GoogleDriveUploadThread(
            file_path=file_path,
            folder_id=folder_id
        )
        self.uploader_thread.upload_completed.connect(
            lambda file_url, file_id, sid=session_id: self._on_upload_completed(file_url, file_id, sid)
        )
        self.uploader_thread.upload_failed.connect(
            lambda err_msg, sid=session_id: self._on_upload_failed(err_msg, sid)
        )
        self.uploader_thread.start()
        logger.info("กำลังอัปโหลดไฟล์ไปที่ Google Drive ในเบื้องหลัง (session=%d)...", session_id)

    def _retry_last_gdrive_upload(self) -> None:
        """ลองอัปโหลดไฟล์ล่าสุดใหม่จากปุ่ม Retry บนหน้า Finish"""
        if hasattr(self, "last_upload_path") and hasattr(self, "last_folder_id") and self.last_folder_id:
            self.finish_widget.setup_uploading(self.cached_qr_pixmap, self.last_folder_id)
            self._start_gdrive_upload(self.last_upload_path, self.last_folder_id)
        else:
            logger.error("ไม่พบข้อมูลไฟล์ล่าสุดสำหรับ Retry")

    def _on_upload_completed(self, file_url: str, file_id: str, session_id: int) -> None:
        """ทำงานเมื่อ Google Drive อัปโหลดเสร็จสมบูรณ์ — อัปเดต Progressive QR เป็นรูปล่าสุด"""
        if session_id != self._upload_session_id:
            return
        logger.info("อัปโหลดสำเร็จแล้วลิงก์คือ: %s (id=%s)", file_url, file_id)
        self.finish_widget.set_photo_qr(file_url, file_id)

    def _on_upload_failed(self, error_msg: str, session_id: int | None = None) -> None:
        """ทำงานเมื่อ Google Drive อัปโหลดไม่สำเร็จ — สลับไป QR โฟลเดอร์รวม + ปุ่ม Retry"""
        if session_id is not None and session_id != self._upload_session_id:
            return
        logger.error("อัปโหลดพลาด: %s", error_msg)
        self.finish_widget.set_upload_failed(error_msg)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def _on_settings_saved(self, settings: dict) -> None:
        """เมื่อบันทึก Settings
        Args:
            settings: dict จาก SettingWidget.get_settings()
        """
        logger.info("Settings saved: %s", settings)
        
        # อัปเดต QR Code Cache เมื่อมีการบันทึก Settings
        new_gdrive_id = settings.get("gdrive_folder_id", "")
        old_gdrive_id = self.config_manager.get("gdrive_folder_id", "")
        if new_gdrive_id != old_gdrive_id or not self.cached_qr_pixmap:
            self._update_qr_cache(new_gdrive_id)
        
        # บันทึกลงไฟล์ config.json
        self.config_manager.update(settings)
        
        # อัปเดตค่ารหัสผ่านไป HomeWidget
        self.home_widget.admin_password = settings.get("admin_password", "1234")
        self.home_widget.password_enabled = settings.get("password_enabled", True)
        
        # ปรับหน้าจอตามที่ตั้ง
        if settings.get("fullscreen", False):
            self.showFullScreen()
        else:
            self.showNormal()

    def _on_template_added(self, templates_dir: str) -> None:
        """เมื่อเพิ่ม Template ใหม่สำเร็จ → refresh หน้า Template Select"""
        logger.info("Template ถูกเพิ่มที่: %s", templates_dir)
        # refresh จะทำตอน navigate_to(PAGE_TEMPLATE_SELECT) อยู่แล้ว
