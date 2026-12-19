"""
FinishWidget — หน้าเสร็จสิ้นการถ่ายภาพ (รองรับ Progressive QR Code)
====================================================================
แสดงโลโก้, คำขอบคุณ, และ QR Code สำหรับรับรูป:
- ระหว่างกำลังอัปโหลด: แสดงสถานะรออัปโหลด + Fallback 10 วิ ไปยัง QR โฟลเดอร์รวม (หรือสลับดูได้ทันที)
- เมื่ออัปโหลดสำเร็จ: สร้าง QR เฉพาะรูปเดี่ยว (1 ครั้ง) และสลับไปดู QR โฟลเดอร์รวมได้
- เมื่ออัปโหลดล้มเหลว: แสดง QR โฟลเดอร์รวมเป็น fallback พร้อมปุ่ม Retry
- เมื่อเปิดจากทางลัดโลโก้หน้า Home: แสดง QR โฟลเดอร์รวมตามปกติ
"""

import io
import logging
import os

import qrcode
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from path_manager import get_resource_path

logger = logging.getLogger(__name__)


def generate_qr_pixmap(url: str, box_size: int = 10, border: int = 2) -> QPixmap:
    """สร้าง QPixmap ของ QR Code 1 ครั้งจาก URL (ใช้ in-memory PNG เพื่อความปลอดภัยของหน่วยความจำ)"""
    if not url:
        return QPixmap()
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=box_size,
        border=border,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    pil_image = (img.get_image() if hasattr(img, "get_image") else img).convert("RGB")
    buf = io.BytesIO()
    pil_image.save(buf, format="PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(buf.getvalue(), "PNG")
    return pixmap


class ResponsiveImageLabel(QLabel):
    """QLabel ที่วาดรูปและรักษาสัดส่วนอัตโนมัติตามขนาดของหน้าต่างโดยไม่เสียสัดส่วน"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._original_pixmap = None
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def setPixmap(self, pixmap: QPixmap):
        self._original_pixmap = pixmap
        self._update_pixmap()

    def clear(self):
        self._original_pixmap = None
        super().clear()

    def _update_pixmap(self):
        if self._original_pixmap and not self._original_pixmap.isNull():
            size = min(self.width(), self.height())
            if size <= 0:
                return
            scaled = self._original_pixmap.scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation
            )
            super().setPixmap(scaled)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_pixmap()


class FinishWidget(QWidget):
    """
    หน้าแสดงผลลัพธ์หลังถ่ายเสร็จ รองรับ Progressive QR Code
    States:
        - "folder": แสดง QR โฟลเดอร์รวม (เช่น เปิดจากทางลัดโลโก้หน้า Home)
        - "uploading": กำลังอัปโหลดรูปเดี่ยว (รอ 10 วิก่อน fallback หรือกดสลับดูโฟลเดอร์รวมทันที)
        - "uploading_fallback": อัปโหลดเกิน 10 วิ แสดง QR โฟลเดอร์รวมรอไปก่อน
        - "photo": อัปโหลดสำเร็จ แสดง QR รูปเดี่ยว (สลับดูโฟลเดอร์รวมไปมาได้)
        - "photo_showing_folder": อัปโหลดสำเร็จแล้ว แต่ผู้ใช้กดสลับมาดู QR โฟลเดอร์รวม
        - "error": อัปโหลดล้มเหลว แสดง QR โฟลเดอร์รวม + ปุ่ม Retry
    """

    back_home_clicked = pyqtSignal()
    retry_upload_clicked = pyqtSignal()

    FALLBACK_TIMEOUT_MS = 10_000

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FinishWidget")

        self._state: str = "folder"
        self._folder_id: str = ""
        self._folder_qr_pixmap: QPixmap | None = None
        self._photo_url: str = ""
        self._photo_id: str = ""
        self._photo_qr_pixmap: QPixmap | None = None

        self._fallback_timer = QTimer(self)
        self._fallback_timer.setSingleShot(True)
        self._fallback_timer.setInterval(self.FALLBACK_TIMEOUT_MS)
        self._fallback_timer.timeout.connect(self._on_upload_fallback_timeout)

        self._init_ui()

    @property
    def state(self) -> str:
        """สถานะปัจจุบันของ Progressive QR"""
        return self._state

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setSpacing(16)

        # Spacer บนสุด
        layout.addStretch(1)

        # 1. โลโก้ชมรม
        self.lbl_logo = QLabel()
        self.lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_path = get_resource_path(os.path.join("image", "Nu media.png"))
        if os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            scaled_logo = pixmap.scaledToHeight(130, Qt.TransformationMode.SmoothTransformation)
            self.lbl_logo.setPixmap(scaled_logo)
        else:
            self.lbl_logo.setText("📷 NU Media")
            self.lbl_logo.setStyleSheet("font-size: 36px; font-weight: bold; color: #FFFFFF;")
        layout.addWidget(self.lbl_logo)

        # 2. คำขอบคุณ
        lbl_thank_you = QLabel("ขอบคุณที่ใช้บริการครับ/ค่ะ 💖")
        lbl_thank_you.setProperty("cssClass", "title")
        lbl_thank_you.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_thank_you.setStyleSheet("font-size: 30px; font-weight: bold; margin-top: 6px; margin-bottom: 10px;")
        layout.addWidget(lbl_thank_you)

        # กรอบสำหรับ QR Code
        qr_frame = QFrame()
        qr_frame.setObjectName("QRFrame")
        qr_frame.setStyleSheet("""
            #QRFrame {
                background: #FFFFFF;
                border-radius: 20px;
                padding: 18px;
            }
        """)
        qr_layout = QVBoxLayout(qr_frame)
        qr_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_layout.setContentsMargins(20, 18, 20, 18)
        qr_layout.setSpacing(10)

        self.lbl_instruction = QLabel("สามารถรับรูปได้ที่")
        self.lbl_instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_instruction.setWordWrap(True)
        self.lbl_instruction.setStyleSheet("color: #333333; font-size: 24px; font-weight: bold;")
        qr_layout.addWidget(self.lbl_instruction)

        # 3. ภาพ QR Code
        self.lbl_qr = ResponsiveImageLabel()
        self.lbl_qr.setStyleSheet("background: white;")
        qr_layout.addWidget(self.lbl_qr, stretch=1)

        # 4. ข้อความลิงก์สำรอง / สถานะย่อย
        self.lbl_link = QLabel("Google Drive Folder")
        self.lbl_link.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_link.setStyleSheet("color: #666666; font-size: 14px; margin-top: 4px;")
        self.lbl_link.setWordWrap(True)
        self.lbl_link.setVisible(False)
        qr_layout.addWidget(self.lbl_link)

        # ปุ่มสลับ QR โฟลเดอร์รวม / Retry
        qr_btn_row = QHBoxLayout()
        qr_btn_row.setSpacing(12)
        qr_btn_row.addStretch()

        self.btn_toggle_qr = QPushButton("📂 สลับดู QR โฟลเดอร์รวม")
        self.btn_toggle_qr.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_qr.setStyleSheet("""
            QPushButton {
                background-color: #26262B;
                color: #FFFFFF;
                border: 1px solid #3E3E46;
                border-radius: 8px;
                padding: 8px 16px;
                font-size: 14px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #3E3E46;
            }
        """)
        self.btn_toggle_qr.clicked.connect(self._on_toggle_qr_clicked)
        self.btn_toggle_qr.setVisible(False)
        qr_btn_row.addWidget(self.btn_toggle_qr)

        self.btn_retry_upload = QPushButton("🔄 ลองอัปโหลดใหม่ (Retry)")
        self.btn_retry_upload.setProperty("cssClass", "danger")
        self.btn_retry_upload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_retry_upload.clicked.connect(self.retry_upload_clicked.emit)
        self.btn_retry_upload.setVisible(False)
        qr_btn_row.addWidget(self.btn_retry_upload)

        qr_btn_row.addStretch()
        qr_layout.addLayout(qr_btn_row)

        # ห่อ QFrame ไว้ตรงกลางแต่ให้สามารถขยายได้
        qr_container = QHBoxLayout()
        qr_container.addStretch(1)
        qr_container.addWidget(qr_frame, stretch=2)
        qr_container.addStretch(1)
        layout.addLayout(qr_container, stretch=10)

        # Spacer ล่าง
        layout.addStretch(1)

        # 5. ปุ่มกลับหน้าหลัก
        self.btn_back = QPushButton("←  กลับหน้าหลัก")
        self.btn_back.setProperty("cssClass", "primary")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setMinimumSize(200, 56)

        font = QFont()
        font.setPixelSize(18)
        font.setBold(True)
        self.btn_back.setFont(font)

        self.btn_back.clicked.connect(self._on_back_clicked)

        btn_layout = QVBoxLayout()
        btn_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btn_layout.addWidget(self.btn_back)
        layout.addLayout(btn_layout)

    # ------------------------------------------------------------------
    # Internal Display Helpers
    # ------------------------------------------------------------------

    def _display_folder_qr(self) -> None:
        """แสดง QR โฟลเดอร์รวม หรือข้อความแจ้งหากยังไม่ได้ตั้งค่า"""
        if self._folder_id and self._folder_qr_pixmap and not self._folder_qr_pixmap.isNull():
            self.lbl_qr.setText("")
            self.lbl_qr.setStyleSheet("background: white;")
            self.lbl_qr.setPixmap(self._folder_qr_pixmap)
        else:
            self.lbl_qr.clear()
            self.lbl_qr.setText("ยังไม่ได้ตั้งค่า Google Drive ในหน้า Setting")
            self.lbl_qr.setStyleSheet("color: #FF5252; font-size: 16px; font-weight: bold;")

    def _display_photo_qr(self) -> None:
        """แสดง QR เฉพาะรูปล่าสุด (หากสร้างไม่ได้ให้ fallback เป็นโฟลเดอร์รวม)"""
        if self._photo_qr_pixmap and not self._photo_qr_pixmap.isNull():
            self.lbl_qr.setText("")
            self.lbl_qr.setStyleSheet("background: white;")
            self.lbl_qr.setPixmap(self._photo_qr_pixmap)
        else:
            self._display_folder_qr()

    # ------------------------------------------------------------------
    # Public State Transitions
    # ------------------------------------------------------------------

    def setup_finish(self, qr_pixmap: QPixmap | None, folder_id: str) -> None:
        """แสดง QR โฟลเดอร์รวมตามปกติ (เช่น เปิดจากทางลัดโลโก้หน้า Home)"""
        self._fallback_timer.stop()
        self._state = "folder"
        self._folder_id = folder_id or ""
        self._folder_qr_pixmap = qr_pixmap
        self._photo_url = ""
        self._photo_id = ""
        self._photo_qr_pixmap = None

        self.lbl_instruction.setText("สามารถรับรูปได้ที่")
        self.lbl_instruction.setStyleSheet("color: #333333; font-size: 26px; font-weight: bold;")
        self.lbl_link.setVisible(False)
        self.btn_toggle_qr.setVisible(False)
        self.btn_retry_upload.setVisible(False)
        self._display_folder_qr()

    def setup_uploading(self, folder_qr_pixmap: QPixmap | None, folder_id: str) -> None:
        """เข้าสู่โหมด Progressive QR ระหว่างกำลังอัปโหลดรูปเดี่ยวไป GAS"""
        self._fallback_timer.stop()
        self._state = "uploading"
        self._folder_id = folder_id or ""
        self._folder_qr_pixmap = folder_qr_pixmap
        self._photo_url = ""
        self._photo_id = ""
        self._photo_qr_pixmap = None

        self.lbl_instruction.setText("⏳ กำลังอัปโหลดเพื่อสร้าง QR เฉพาะรูปของคุณ...")
        self.lbl_instruction.setStyleSheet("color: #E85A1F; font-size: 22px; font-weight: bold;")
        self.lbl_link.setVisible(False)
        self.btn_retry_upload.setVisible(False)

        has_folder_qr = bool(self._folder_id and self._folder_qr_pixmap and not self._folder_qr_pixmap.isNull())
        if has_folder_qr:
            # แสดง QR โฟลเดอร์รวมรอไว้ พร้อมปุ่มสลับและ fallback timer 10 วินาที
            self._display_folder_qr()
            self.btn_toggle_qr.setText("📂 สลับดู QR โฟลเดอร์รวม")
            self.btn_toggle_qr.setVisible(True)
        else:
            self.lbl_qr.clear()
            self.lbl_qr.setText("⏳ กำลังอัปโหลดรูปภาพ...")
            self.lbl_qr.setStyleSheet("color: #333333; font-size: 18px; font-weight: bold;")
            self.btn_toggle_qr.setVisible(False)

        self._fallback_timer.start()

    def set_photo_qr(self, file_url: str, file_id: str = "") -> None:
        """อัปเดตเมื่อได้รับ URL รูปเดี่ยวจาก GAS — สร้าง QR 1 ครั้งและแสดงทันที"""
        self._fallback_timer.stop()
        self._photo_url = file_url or ""
        self._photo_id = file_id or ""
        self._photo_qr_pixmap = generate_qr_pixmap(self._photo_url) if self._photo_url else None

        if self._photo_qr_pixmap and not self._photo_qr_pixmap.isNull():
            self._state = "photo"
            self.lbl_instruction.setText("✅ สแกนรับรูปล่าสุดของคุณได้เลย!")
            self.lbl_instruction.setStyleSheet("color: #16A34A; font-size: 24px; font-weight: bold;")
            self._display_photo_qr()
            self.btn_retry_upload.setVisible(False)

            has_folder_qr = bool(self._folder_id and self._folder_qr_pixmap and not self._folder_qr_pixmap.isNull())
            self.btn_toggle_qr.setText("📂 ดู QR โฟลเดอร์รวม")
            self.btn_toggle_qr.setVisible(has_folder_qr)
        else:
            # กรณี URL ว่าง fallback กลับไปโฟลเดอร์รวม
            self.setup_finish(self._folder_qr_pixmap, self._folder_id)

    def set_upload_failed(self, error_msg: str = "") -> None:
        """กรณีอัปโหลดล้มเหลว: แสดง QR โฟลเดอร์รวมเป็น fallback พร้อมปุ่ม Retry"""
        self._fallback_timer.stop()
        self._state = "error"
        self.lbl_instruction.setText("⚠️ อัปโหลดรูปล่าสุดไม่สำเร็จ — สแกนโฟลเดอร์รวมหรือกดลองใหม่ได้")
        self.lbl_instruction.setStyleSheet("color: #DC2626; font-size: 20px; font-weight: bold;")
        self._display_folder_qr()
        self.btn_toggle_qr.setVisible(False)
        self.btn_retry_upload.setVisible(True)
        if error_msg:
            logger.warning("FinishWidget แสดง fallback เนื่องจากอัปโหลดพลาด: %s", error_msg)

    # ------------------------------------------------------------------
    # Slots & Events
    # ------------------------------------------------------------------

    def _on_upload_fallback_timeout(self) -> None:
        """หากอัปโหลดเกิน 10 วินาที ให้แสดง QR โฟลเดอร์รวมพร้อมข้อความรอ"""
        if self._state != "uploading":
            return
        self._state = "uploading_fallback"
        self.lbl_instruction.setText("กำลังอัปโหลดอยู่ สามารถสแกนโฟลเดอร์รวมรอก่อนได้")
        self.lbl_instruction.setStyleSheet("color: #333333; font-size: 22px; font-weight: bold;")
        self._display_folder_qr()
        self.btn_toggle_qr.setVisible(False)

    def _on_toggle_qr_clicked(self) -> None:
        """สลับการแสดงผลระหว่าง QR รูปล่าสุด กับ QR โฟลเดอร์รวม"""
        if self._state == "photo":
            self._state = "photo_showing_folder"
            self.lbl_instruction.setText("📂 QR โฟลเดอร์รวมทั้งหมด")
            self.lbl_instruction.setStyleSheet("color: #333333; font-size: 24px; font-weight: bold;")
            self._display_folder_qr()
            self.btn_toggle_qr.setText("📸 กลับไปดู QR รูปล่าสุด")
        elif self._state == "photo_showing_folder":
            self._state = "photo"
            self.lbl_instruction.setText("✅ สแกนรับรูปล่าสุดของคุณได้เลย!")
            self.lbl_instruction.setStyleSheet("color: #16A34A; font-size: 24px; font-weight: bold;")
            self._display_photo_qr()
            self.btn_toggle_qr.setText("📂 ดู QR โฟลเดอร์รวม")
        elif self._state == "uploading":
            # กดดู QR โฟลเดอร์รวมทันทีระหว่างกำลังอัปโหลด
            self._fallback_timer.stop()
            self._state = "uploading_fallback"
            self.lbl_instruction.setText("กำลังอัปโหลดอยู่ สามารถสแกนโฟลเดอร์รวมรอก่อนได้")
            self.lbl_instruction.setStyleSheet("color: #333333; font-size: 22px; font-weight: bold;")
            self._display_folder_qr()
            self.btn_toggle_qr.setVisible(False)

    def _on_back_clicked(self) -> None:
        self._fallback_timer.stop()
        self.back_home_clicked.emit()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._fallback_timer.stop()
