"""
CameraCaptureWidget — หน้าจอถ่ายภาพด้วย Webcam (QCamera) พร้อม Live Preview
======================================================================
- รับค่าจำนวนรูปจาก Template
- แสดง Live Preview จาก Webcam ที่เสียบอยู่
- นับถอยหลัง (Countdown) กลางจอแบบ Overlay
- ถ่ายรูปและพรีวิวรูป + เลือก ถ่ายใหม่ / ถัดไป
"""

import os
import time
import logging

from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QRectF, QSizeF, QVariantAnimation
from PyQt6.QtGui import QPixmap, QFont, QColor, QPen, QBrush, QPainter, QTransform
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QMessageBox,
    QStackedWidget,
    QFrame,
    QGraphicsView,
    QGraphicsScene,
    QGraphicsPixmapItem,
    QGraphicsTextItem,
    QGraphicsRectItem,
    QGraphicsItem
)
from PyQt6.QtMultimedia import QMediaDevices, QCamera, QMediaCaptureSession, QImageCapture, QVideoFrame
from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
from path_manager import get_dynamic_path
from sound_manager import SoundManager
from camera_utils import (
    format_to_label,
    get_format_resolution,
    get_pixel_format_name,
    resolve_camera_format,
)
from ui.styles import compute_ui_scale, scaled_px

logger = logging.getLogger(__name__)


def compute_countdown_font_px(slot_w: float, slot_h: float) -> int:
    """คำนวณขนาดฟอนต์ (px) ของตัวเลขนับถอยหลังให้สัมพันธ์กับขนาด Slot ในพิกัด Scene"""
    return max(32, int(min(slot_w, slot_h) * 0.42))


def compute_placeholder_font_px(slot_w: float, slot_h: float) -> int:
    """คำนวณขนาดฟอนต์ (px) ของข้อความ Placeholder ในพิกัด Scene"""
    return max(18, int(min(slot_w, slot_h) * 0.16))


def compute_processing_font_px(scene_w: float, scene_h: float) -> int:
    """คำนวณขนาดฟอนต์ (px) ของข้อความ 'กำลังรวมภาพ...' ให้พอดีกับ Scene"""
    return max(24, int(min(scene_w, scene_h) * 0.045))


class CameraCaptureWidget(QWidget):
    """หน้าจอควบคุมการถ่ายภาพด้วย Webcam
    
    Signals:
        capture_finished(list): เมื่อถ่ายครบทุกรูป จะส่ง list ของ path รูปถ่ายกลับไป
        cancel_clicked(): เมื่อผู้ใช้กดยกเลิกกลับไปหน้าเลือก Template
    """

    capture_finished = pyqtSignal(list)
    cancel_clicked = pyqtSignal()
    back_home_clicked = pyqtSignal()

    _WATCHDOG_GRACE_SECONDS = 4.0
    _WATCHDOG_STALE_SECONDS = 3.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CameraCaptureWidget")

        # ---------------- State Variables ----------------
        self.total_photos = 0
        self.current_photo_idx = 0
        self.countdown_seconds = 3
        self.current_countdown = 0
        self.taken_photos: list[str] = []
        self.camera_name = ""
        self.camera_resolution = "auto_max"
        self.camera_mirror_live = True
        self._temp_last_photo = None
        
        # Linked Slots state
        self._unique_photo_indices: list[int] = []  # ลำดับ unique photo_index
        self._photo_index_to_slots: dict[int, list[int]] = {}  # photo_index → [slot_indices (0-based)]
        self._current_shot_idx = 0  # index ใน _unique_photo_indices (0-based)
        
        # โฟลเดอร์พักไฟล์ (ย้ายจาก Pictures ของ User มาไว้ในตัวโปรแกรม)
        self.temp_dir = get_dynamic_path(".NUMediaBooth_Temp")
        os.makedirs(self.temp_dir, exist_ok=True)

        # Qt Multimedia Components
        self.camera = None
        self.capture_session = None
        self.image_capture = None
        self._waiting_for_first_frame = False
        self._active_camera_id: bytes | None = None

        # Media device monitor (ตรวจจับกล้องหลุด/เสียบใหม่)
        self._media_devices = QMediaDevices(self)
        self._media_devices.videoInputsChanged.connect(self._on_video_inputs_changed)

        # Frame Watchdog Timer (ตรวจจับกล้องหยุดส่งภาพ)
        self._camera_started_at: float = 0.0
        self._last_frame_time: float = 0.0
        self._watchdog_active: bool = False
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.setInterval(1000)
        self._watchdog_timer.timeout.connect(self._on_watchdog_tick)

        # Timer สำหรับนับถอยหลัง
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_timer_tick)

        # Sound Manager (เสียงนับถอยหลัง 3 วิสุดท้าย & เสียงชัตเตอร์)
        self.sound_manager = SoundManager(self)

        # Flash Animation (ขาววูบ 220ms ตอนลั่นชัตเตอร์)
        self._flash_anim = QVariantAnimation(self)
        self._flash_anim.setDuration(220)
        self._flash_anim.setStartValue(0.85)
        self._flash_anim.setEndValue(0.0)
        self._flash_anim.valueChanged.connect(self._on_flash_opacity_changed)
        self._flash_anim.finished.connect(self._on_flash_finished)

        # Debounce Timer สำหรับปรับขนาดปุ่ม/ฟอนต์แบบ Responsive (80ms)
        self._last_ui_scale: float | None = None
        self._ui_resize_timer = QTimer(self)
        self._ui_resize_timer.setSingleShot(True)
        self._ui_resize_timer.setInterval(80)
        self._ui_resize_timer.timeout.connect(self._apply_responsive_controls)

        self._init_ui()
        self._apply_responsive_controls(force=True)

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(24, 24, 24, 24)

        # ---------- Top Bar ----------
        top_bar = QHBoxLayout()
        self.btn_cancel = QPushButton("✖ ยกเลิก / กลับ")
        self.btn_cancel.setProperty("cssClass", "nav")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._on_cancel)
        top_bar.addWidget(self.btn_cancel)

        top_bar.addStretch()

        self.lbl_status = QLabel("กำลังเตรียมกล้อง...")
        self.lbl_status.setProperty("cssClass", "title")
        top_bar.addWidget(self.lbl_status)

        top_bar.addStretch()
        self._top_spacer = QWidget()
        self._top_spacer.setFixedWidth(self.btn_cancel.sizeHint().width())
        top_bar.addWidget(self._top_spacer)

        root_layout.addLayout(top_bar)

        # ---------- Main Content Area (Stacked) ----------
        # 0: หน้า Live Preview วิดีโอ + นับถอยหลัง
        # 1: หน้า Preview รูปที่ถ่ายเสร็จ
        self.content_stack = QStackedWidget()
        root_layout.addWidget(self.content_stack, stretch=1)

        # === Page 0: Live Video ===
        self.page_live = QWidget()
        layout_live = QVBoxLayout(self.page_live)
        layout_live.setContentsMargins(0, 0, 0, 0)
        
        # QGraphicsView for rendering template + camera
        self.graphics_scene = QGraphicsScene()
        self.graphics_view = QGraphicsView(self.graphics_scene)
        self.graphics_view.setRenderHint(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.graphics_view.setStyleSheet("background-color: #12121A; border: none; border-radius: 12px;")
        
        # Camera Video Container (Z-value 0)
        self.video_container = QGraphicsRectItem()
        self.video_container.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape, True)
        self.video_container.setPen(QPen(Qt.PenStyle.NoPen))
        self.graphics_scene.addItem(self.video_container)
        self.video_container.setZValue(0)

        # Camera Video Item (Z-value 0, child of container)
        self.video_item = QGraphicsVideoItem(self.video_container)
        self.video_item.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        
        # Template Image Item (Z-value 1)
        self.template_item = QGraphicsPixmapItem()
        self.graphics_scene.addItem(self.template_item)
        self.template_item.setZValue(1)
        
        # Countdown Text Item (Z-value 3, on top of everything)
        # ใช้ setPixelSize() แทน setPointSize() เพื่อป้องกันขนาดฟอนต์เพี้ยนตาม Windows DPI Scaling
        self.countdown_item = QGraphicsTextItem("")
        font_countdown = QFont()
        font_countdown.setPixelSize(120)
        font_countdown.setBold(True)
        self.countdown_item.setFont(font_countdown)
        self.countdown_item.setDefaultTextColor(QColor(255, 107, 43))
        self.countdown_item.setZValue(3)
        self.graphics_scene.addItem(self.countdown_item)
        self.countdown_item.hide()

        # Flash Effect Overlay Item (Z-value 10, คลุมทั้ง Scene)
        self.flash_item = QGraphicsRectItem()
        self.flash_item.setBrush(QBrush(QColor(255, 255, 255)))
        self.flash_item.setPen(QPen(Qt.PenStyle.NoPen))
        self.flash_item.setZValue(10)
        self.flash_item.setOpacity(0.0)
        self.graphics_scene.addItem(self.flash_item)
        self.flash_item.hide()
        
        # Dictionary เก็บ placeholder และรูปที่ถ่ายแล้ว
        self.placeholder_items = {}
        self.taken_photo_items = {}
        
        layout_live.addWidget(self.graphics_view)

        # Camera Alert Overlay ทับบน page_live เมื่อกล้องหลุด / หยุดส่งภาพ / เกิด error
        self._init_camera_alert_overlay()

        self.content_stack.addWidget(self.page_live)

        # === Page 1: Image Preview ===
        page_preview = QWidget()
        layout_preview = QVBoxLayout(page_preview)
        layout_preview.setContentsMargins(0, 0, 0, 0)

        self.lbl_preview = QLabel()
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setStyleSheet("background-color: #000; border-radius: 12px;")
        layout_preview.addWidget(self.lbl_preview, stretch=1)

        self.content_stack.addWidget(page_preview)

        # ---------- Bottom Bar (Buttons) ----------
        self.bottom_bar = QWidget()
        bottom_layout = QHBoxLayout(self.bottom_bar)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        
        self.btn_start_capture = QPushButton("เริ่มถ่ายรูป")
        self.btn_start_capture.setProperty("cssClass", "primary")
        self.btn_start_capture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_capture.clicked.connect(self.start_countdown)
        
        self.btn_retake = QPushButton("ถ่ายใหม่ (Retake)")
        self.btn_retake.setProperty("cssClass", "danger")
        self.btn_retake.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_retake.clicked.connect(self._on_retake)

        self.btn_next = QPushButton("ถัดไป (Next)")
        self.btn_next.setProperty("cssClass", "primary")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.clicked.connect(self._on_next)

        bottom_layout.addStretch()
        bottom_layout.addWidget(self.btn_start_capture)
        bottom_layout.addWidget(self.btn_retake)
        bottom_layout.addWidget(self.btn_next)
        bottom_layout.addStretch()

        root_layout.addWidget(self.bottom_bar)

    # ------------------------------------------------------------------
    # Public Methods
    # ------------------------------------------------------------------

    def setup_capture(
        self, 
        total_photos: int, 
        countdown_seconds: int = 3, 
        camera_name: str = "",
        template_path: str = "",
        layout_config: dict = None,
        camera_resolution: str = "auto_max",
        camera_mirror_live: bool = True,
        sound_config: dict | None = None,
    ) -> None:
        """เตรียมความพร้อมก่อนเริ่มถ่าย
        
        Args:
            total_photos: จำนวนรูปที่ต้องถ่ายทั้งหมด (unique photo_index count)
            countdown_seconds: เวลานับถอยหลังต่อรูป (วินาที)
            camera_name: ชื่อกล้องที่เลือกจากหน้าตั้งค่า (ถ้าว่างจะใช้ตัวแรกที่เจอ)
            template_path: พาธไฟล์รูป Template
            layout_config: Dict การจัดเรียง (slots)
            camera_resolution: key ความละเอียดกล้อง หรือ 'auto_max'
            camera_mirror_live: เปิดกลับภาพซ้าย-ขวาเฉพาะ Live View หรือไม่
            sound_config: Dict ตั้งค่าเสียง (Phase 4)
        """
        self.total_photos = total_photos
        self.countdown_seconds = countdown_seconds
        self.camera_name = camera_name
        self.camera_resolution = camera_resolution or "auto_max"
        self.camera_mirror_live = bool(camera_mirror_live)
        self.template_path = template_path
        self.layout_config = layout_config or {}

        # ตั้งค่าเสียงจาก sound_config (รองรับ fallback ค่าเริ่มต้น)
        sc = sound_config or {}
        self.sound_manager.configure(
            enabled=sc.get("sound_enabled", True),
            countdown_enabled=sc.get("sound_countdown_enabled", True),
            shutter_enabled=sc.get("sound_shutter_enabled", True),
            volume_0_100=sc.get("sound_volume", 80),
        )
        
        # สร้าง mapping photo_index → slot_indices
        self._build_photo_index_map()
        
        self._current_shot_idx = 0
        self.current_photo_idx = 1  # สำหรับแสดงผล UI (1-based)
        self.taken_photos = []

        # ล้าง Buffer เฟรมเก่าที่อาจค้างอยู่ใน videoSink จากรอบก่อนหน้า
        if hasattr(self, 'video_item') and self.video_item:
            sink = self.video_item.videoSink()
            if sink:
                sink.setVideoFrame(QVideoFrame())
        self._waiting_for_first_frame = True

        self._setup_camera()
        self._setup_graphics_scene()
        self._show_ready_state()

    def _build_photo_index_map(self) -> None:
        """สร้าง mapping จาก photo_index → รายการ slot indices (0-based)"""
        self._photo_index_to_slots = {}
        slots = self.layout_config.get("slots", [])
        
        for i, slot in enumerate(slots):
            pi = slot.get("photo_index", i)
            if pi not in self._photo_index_to_slots:
                self._photo_index_to_slots[pi] = []
            self._photo_index_to_slots[pi].append(i)
        
        # เรียงลำดับ unique photo_index ตามที่ปรากฏ
        self._unique_photo_indices = sorted(self._photo_index_to_slots.keys())
        
        logger.info("สร้าง photo_index map: %s (จำนวนช็อตจริง=%d, จำนวน slot ทั้งหมด=%d)",
                    self._photo_index_to_slots, len(self._unique_photo_indices), len(slots))

    def _setup_camera(self) -> None:
        """เชื่อมต่อกับ Webcam ด้วย QCamera"""
        if self.camera:
            self.camera.stop()
            self.camera.deleteLater()
            
        cameras = QMediaDevices.videoInputs()
        selected_cam = None
        
        # หาชื่อกล้องที่ตรงกับ Config
        if self.camera_name:
            for cam in cameras:
                if cam.description() == self.camera_name:
                    selected_cam = cam
                    break
                    
        # ถ้าหาไม่เจอ ให้ใช้กล้องตัวแรกสุดเป็นค่าเริ่มต้น
        if not selected_cam and cameras:
            selected_cam = cameras[0]
            
        if selected_cam:
            self._active_camera_id = bytes(selected_cam.id())
            formats = selected_cam.videoFormats()
            selected_fmt = resolve_camera_format(formats, self.camera_resolution)

            self.camera = QCamera(selected_cam)
            self.camera.errorOccurred.connect(self._on_camera_error)
            if selected_fmt is not None:
                try:
                    self.camera.setCameraFormat(selected_fmt)
                except Exception as e:
                    logger.warning("ไม่สามารถตั้งค่า CameraFormat ได้: %s", e)

            self.capture_session = QMediaCaptureSession()
            self.capture_session.setCamera(self.camera)
            self.capture_session.setVideoOutput(self.video_item)

            self.image_capture = QImageCapture()
            self.image_capture.setQuality(QImageCapture.Quality.VeryHighQuality)
            if selected_fmt is not None:
                try:
                    self.image_capture.setResolution(selected_fmt.resolution())
                except Exception as e:
                    logger.warning("ไม่สามารถตั้งค่า QImageCapture.setResolution ได้: %s", e)

            if selected_fmt is not None:
                fw, fh = get_format_resolution(selected_fmt)
                logger.info(
                    "เชื่อมต่อกล้อง '%s' | Resolution: %dx%d | FPS: %.2f-%.2f | PixelFormat: %s (config=%s)",
                    selected_cam.description(),
                    fw,
                    fh,
                    selected_fmt.minFrameRate(),
                    selected_fmt.maxFrameRate(),
                    get_pixel_format_name(selected_fmt),
                    self.camera_resolution,
                )
            else:
                logger.info(
                    "เชื่อมต่อกล้อง '%s' (ไม่มี videoFormats จากไดรเวอร์, ใช้ค่าเริ่มต้น)",
                    selected_cam.description(),
                )

            self.capture_session.setImageCapture(self.image_capture)
            
            self.image_capture.imageSaved.connect(self._on_image_saved)
            self.image_capture.errorOccurred.connect(self._on_image_error)

            # เชื่อมต่อ videoSink เพื่อตรวจจับเฟรมสดแรก (Cold Start)
            sink = self.video_item.videoSink()
            if sink:
                try:
                    sink.videoFrameChanged.disconnect(self._on_video_frame_changed)
                except Exception:
                    pass
                sink.videoFrameChanged.connect(self._on_video_frame_changed)
            
        else:
            self.camera = None
            self.capture_session = None
            self.image_capture = None
            self._active_camera_id = None
            logger.error("ไม่พบกล้อง Webcam ใดๆ")
            self._show_camera_alert("ไม่พบกล้องที่เชื่อมต่ออยู่ กรุณาตรวจสอบสาย USB / Capture Card")

    def _setup_graphics_scene(self) -> None:
        """ตั้งค่า Scene โหลด Template วาด Placeholder และกำหนดกล้องให้ตรง Slot"""
        # เคลียร์ของเก่า (ยกเว้น video_item, template_item, countdown_item ที่มีอยู่แล้ว)
        for item in self.placeholder_items.values():
            self.graphics_scene.removeItem(item)
        for item in self.taken_photo_items.values():
            self.graphics_scene.removeItem(item)
        self.placeholder_items.clear()
        self.taken_photo_items.clear()
        
        # 1. โหลด Template
        if os.path.exists(self.template_path):
            pixmap = QPixmap(self.template_path)
            self.template_item.setPixmap(pixmap)
            self.graphics_scene.setSceneRect(QRectF(pixmap.rect()))
            # ย่อให้พอดีจอ
            self.graphics_view.fitInView(self.graphics_scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        else:
            self.template_item.setPixmap(QPixmap())
            
        # 2. วาด Placeholder ลงทุกช่อง พร้อมแสดง photo_index
        slots = self.layout_config.get("slots", [])
        for i, slot in enumerate(slots):
            idx = i + 1
            w = slot.get("width", 400)
            h = slot.get("height", 300)
            x = slot.get("x", 0)
            y = slot.get("y", 0)
            angle = slot.get("angle", 0)
            pi = slot.get("photo_index", i)
            
            # วงกลมพื้นดำโปร่งใส พร้อมตัวเลขสีขาวตรงกลาง
            placeholder = QGraphicsRectItem(0, 0, w, h)
            placeholder.setPos(x, y)
            placeholder.setTransformOriginPoint(w/2, h/2)
            placeholder.setRotation(angle)
            placeholder.setBrush(QBrush(QColor(0, 0, 0, 150)))
            placeholder.setPen(QPen(Qt.PenStyle.NoPen))
            placeholder.setZValue(2)
            
            # แสดง photo_index แทนตัวเลข slot (ใช้ setPixelSize สัมพันธ์กับขนาด Slot)
            display_text = f"📸 {pi}"
            text_item = QGraphicsTextItem(display_text, placeholder)
            font = QFont()
            font.setPixelSize(compute_placeholder_font_px(w, h))
            font.setBold(True)
            text_item.setFont(font)
            text_item.setDefaultTextColor(QColor(255, 255, 255))
            # จัดกึ่งกลาง
            br = text_item.boundingRect()
            text_item.setPos(w/2 - br.width()/2, h/2 - br.height()/2)
            
            self.graphics_scene.addItem(placeholder)
            self.placeholder_items[idx] = placeholder
            
        self._update_scene_for_current_slot()

    def _update_scene_for_current_slot(self) -> None:
        """ย้ายกล้องไป Slot แรกของกลุ่ม photo_index ปัจจุบัน ซ่อน Placeholder ทั้งกลุ่ม และจัดตำแหน่ง Countdown"""
        slots = self.layout_config.get("slots", [])
        
        if not slots or self._current_shot_idx >= len(self._unique_photo_indices):
            self.video_container.hide()
            return
            
        if not self._waiting_for_first_frame:
            self.video_container.show()
        else:
            self.video_container.hide()
            # Safety timeout เผื่อสัญญาณ videoFrameChanged ดีเลย์
            QTimer.singleShot(1500, self._ensure_video_container_shown)
        
        # หา slot indices ที่ตรงกับ photo_index ปัจจุบัน
        current_pi = self._unique_photo_indices[self._current_shot_idx]
        current_slot_indices = self._photo_index_to_slots.get(current_pi, [])
        
        # ซ่อน/แสดง Placeholder
        # ซ่อน placeholder ของ slot ที่ถ่ายแล้ว + slot ที่กำลังจะถ่าย
        already_shot_pis = set(self._unique_photo_indices[:self._current_shot_idx])
        for idx, item in self.placeholder_items.items():
            slot_pi = slots[idx - 1].get("photo_index", idx - 1)
            if slot_pi in already_shot_pis or slot_pi == current_pi:
                item.hide()
            else:
                item.show()
                
        # ดึงค่าพิกัด Slot แรกของกลุ่มนี้ (วางกล้องตรง slot แรก)
        first_slot_idx = current_slot_indices[0]
        slot = slots[first_slot_idx]
        w = slot.get("width", 400)
        h = slot.get("height", 300)
        x = slot.get("x", 0)
        y = slot.get("y", 0)
        angle = slot.get("angle", 0)
        
        # อัปเดต Video Container ให้หมุนและพอดีกับกล่อง
        self.video_container.setRect(0, 0, w, h)
        self.video_container.setPos(x, y)
        self.video_container.setTransformOriginPoint(w/2, h/2)
        self.video_container.setRotation(angle)
        
        # อัปเดต Video Item ให้มีขนาดเท่ากัน (มันจะถูกคลิปใน Container)
        self.video_item.setSize(QSizeF(w, h))
        self.video_item.setPos(0, 0)
        # Live View Mirror: กลับภาพซ้าย-ขวาเฉพาะ Live Preview (ไม่กระทบภาพที่ถ่ายจริง)
        if self.camera_mirror_live:
            self.video_item.setTransform(QTransform().translate(w, 0).scale(-1, 1))
        else:
            self.video_item.setTransform(QTransform())
        
        # อัปเดตขนาดฟอนต์และตำแหน่ง Countdown ให้อยู่กลาง Slot ปัจจุบัน
        self._set_countdown_font_px(compute_countdown_font_px(w, h))
        self._center_countdown_in_current_slot()

    def _get_current_slot(self) -> dict | None:
        """คืน dict ของ Slot แรกในกลุ่ม photo_index ปัจจุบัน"""
        slots = self.layout_config.get("slots", [])
        if self._current_shot_idx < len(self._unique_photo_indices):
            current_pi = self._unique_photo_indices[self._current_shot_idx]
            current_slot_indices = self._photo_index_to_slots.get(current_pi, [])
            if current_slot_indices:
                first_slot_idx = current_slot_indices[0]
                if first_slot_idx < len(slots):
                    return slots[first_slot_idx]
        return None

    def _set_countdown_font_px(self, pixel_size: int) -> None:
        """ตั้งขนาดฟอนต์ของ countdown_item เป็นพิกเซล (DPI-safe)"""
        font = self.countdown_item.font()
        font.setPixelSize(max(12, int(pixel_size)))
        font.setBold(True)
        self.countdown_item.setFont(font)

    def _center_countdown_in_current_slot(self) -> None:
        """จัดกึ่งกลาง countdown_item ภายใน Slot ปัจจุบันตามขนาด boundingRect ล่าสุด"""
        slot = self._get_current_slot()
        if not slot:
            return
        w = slot.get("width", 400)
        h = slot.get("height", 300)
        x = slot.get("x", 0)
        y = slot.get("y", 0)
        br = self.countdown_item.boundingRect()
        self.countdown_item.setPos(x + w / 2 - br.width() / 2, y + h / 2 - br.height() / 2)

    def _apply_responsive_controls(self, force: bool = False) -> None:
        """ปรับขนาดปุ่มและฟอนต์นอก QGraphicsScene ตามขนาดหน้าต่าง (debounce 80ms)"""
        w = self.width() or 1200
        h = self.height() or 800
        scale = compute_ui_scale(w, h)
        if not force and self._last_ui_scale is not None and abs(scale - self._last_ui_scale) <= 0.03:
            return
        self._last_ui_scale = scale

        btn_h = scaled_px(56, scale, min_px=42, max_px=76)
        btn_start_w = scaled_px(240, scale, min_px=170, max_px=340)
        btn_act_w = scaled_px(210, scale, min_px=150, max_px=300)
        btn_font_px = scaled_px(20, scale, min_px=14, max_px=28)
        nav_font_px = scaled_px(14, scale, min_px=12, max_px=20)
        status_font_px = scaled_px(26, scale, min_px=16, max_px=38)

        self.btn_start_capture.setMinimumSize(btn_start_w, btn_h)
        self.btn_retake.setMinimumSize(btn_act_w, btn_h)
        self.btn_next.setMinimumSize(btn_act_w, btn_h)

        action_btn_qss = f"font-size: {btn_font_px}px; font-weight: 700; padding: 8px 18px;"
        self.btn_start_capture.setStyleSheet(action_btn_qss)
        self.btn_retake.setStyleSheet(action_btn_qss)
        self.btn_next.setStyleSheet(action_btn_qss)

        self.btn_cancel.setStyleSheet(f"font-size: {nav_font_px}px;")
        self.lbl_status.setStyleSheet(f"font-size: {status_font_px}px; font-weight: 800;")
        if hasattr(self, "_top_spacer"):
            self._top_spacer.setFixedWidth(self.btn_cancel.sizeHint().width())


    def _init_camera_alert_overlay(self) -> None:
        """สร้าง Overlay แจ้งเตือนกล้องขัดข้องทับบน page_live"""
        self.camera_alert_overlay = QFrame(self.page_live)
        self.camera_alert_overlay.setObjectName("CameraAlertOverlay")
        self.camera_alert_overlay.setStyleSheet("""
            QFrame#CameraAlertOverlay {
                background-color: rgba(18, 18, 22, 232);
                border: 4px solid #EF4444;
                border-radius: 14px;
            }
            QLabel#CameraAlertTitle {
                color: #FF6B6B;
                font-size: 32px;
                font-weight: 800;
                background: transparent;
            }
            QLabel#CameraAlertReason {
                color: #FFFFFF;
                font-size: 20px;
                font-weight: 500;
                background: transparent;
            }
        """)
        overlay_layout = QVBoxLayout(self.camera_alert_overlay)
        overlay_layout.setContentsMargins(40, 40, 40, 40)
        overlay_layout.setSpacing(20)
        overlay_layout.addStretch()

        lbl_title = QLabel("⚠️ กล้องขัดข้อง / ไม่พบสัญญาณภาพ")
        lbl_title.setObjectName("CameraAlertTitle")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_title.setWordWrap(True)
        overlay_layout.addWidget(lbl_title)

        self.lbl_camera_alert_reason = QLabel("")
        self.lbl_camera_alert_reason.setObjectName("CameraAlertReason")
        self.lbl_camera_alert_reason.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_camera_alert_reason.setWordWrap(True)
        overlay_layout.addWidget(self.lbl_camera_alert_reason)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(20)
        btn_row.addStretch()

        self.btn_camera_reconnect = QPushButton("🔄 เชื่อมต่อกล้องใหม่ (Reconnect)")
        self.btn_camera_reconnect.setProperty("cssClass", "primary")
        self.btn_camera_reconnect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_camera_reconnect.setMinimumSize(260, 56)
        self.btn_camera_reconnect.setStyleSheet("font-size: 18px; font-weight: 700; padding: 10px 22px;")
        self.btn_camera_reconnect.clicked.connect(self._on_reconnect_camera)
        btn_row.addWidget(self.btn_camera_reconnect)

        self.btn_camera_back_home = QPushButton("✖ กลับหน้าหลัก")
        self.btn_camera_back_home.setProperty("cssClass", "danger")
        self.btn_camera_back_home.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_camera_back_home.setMinimumSize(190, 56)
        self.btn_camera_back_home.setStyleSheet("font-size: 18px; font-weight: 700; padding: 10px 22px;")
        self.btn_camera_back_home.clicked.connect(self._on_camera_alert_home)
        btn_row.addWidget(self.btn_camera_back_home)

        btn_row.addStretch()
        overlay_layout.addLayout(btn_row)
        overlay_layout.addStretch()

        self.camera_alert_overlay.hide()

    def _sync_camera_alert_geometry(self) -> None:
        if hasattr(self, "camera_alert_overlay") and hasattr(self, "page_live"):
            self.camera_alert_overlay.setGeometry(self.page_live.rect())

    def _start_watchdog(self) -> None:
        """เริ่มจับตาดูเฟรมจากกล้อง"""
        self._camera_started_at = time.monotonic()
        self._last_frame_time = 0.0
        self._watchdog_active = True
        self._watchdog_timer.start()

    def _stop_watchdog(self) -> None:
        """หยุด Watchdog ทันที"""
        self._watchdog_active = False
        if self._watchdog_timer.isActive():
            self._watchdog_timer.stop()

    def _show_camera_alert(self, reason: str) -> None:
        """หยุด countdown และแสดง Overlay แจ้งเตือนปัญหากล้อง"""
        logger.error("Camera Alert: %s", reason)
        self.timer.stop()
        self._stop_watchdog()
        self.countdown_item.hide()
        self.btn_cancel.setEnabled(True)
        self.lbl_camera_alert_reason.setText(reason)
        self._sync_camera_alert_geometry()
        self.camera_alert_overlay.show()
        self.camera_alert_overlay.raise_()

    def _hide_camera_alert(self) -> None:
        if hasattr(self, "camera_alert_overlay"):
            self.camera_alert_overlay.hide()

    def _on_camera_error(self, error, error_string: str) -> None:
        """รับสัญญาณ error จาก QCamera"""
        if error == QCamera.Error.NoError:
            return
        if not self.isVisible() or not self._watchdog_active:
            logger.warning("QCamera error (background/inactive): %s", error_string)
            return
        msg = error_string or "ไม่สามารถเชื่อมต่อกับกล้องได้"
        self._show_camera_alert(f"กล้องเกิดข้อผิดพลาด: {msg}\n(อาจมีโปรแกรมอื่นใช้งานกล้องอยู่ หรือสายเชื่อมต่อหลุด)")

    def _on_video_inputs_changed(self) -> None:
        """ตรวจจับเมื่อรายการกล้องในระบบเปลี่ยน (เช่น สาย USB หลุดขณะกำลังถ่าย)"""
        if not self.isVisible() or not self._watchdog_active or self._active_camera_id is None:
            return
        current_ids = {bytes(cam.id()) for cam in QMediaDevices.videoInputs()}
        if self._active_camera_id not in current_ids:
            self._show_camera_alert("ไม่พบกล้อง / สาย USB หลุดออกจากเครื่อง")

    def _on_watchdog_tick(self) -> None:
        """ตรวจสอบทุก 1 วินาทีว่ากล้องยังส่งเฟรมสดอยู่หรือไม่"""
        if not self._watchdog_active or not self.isVisible() or self.content_stack.currentIndex() != 0:
            return
        now = time.monotonic()
        if self._last_frame_time > 0.0:
            if (now - self._last_frame_time) > self._WATCHDOG_STALE_SECONDS:
                self._show_camera_alert(
                    "กล้องหยุดส่งภาพ (อาจมีโปรแกรมอื่นใช้งานกล้องอยู่ หรือสายเชื่อมต่อหลุด)"
                )
        else:
            # ให้ grace period 4 วินาทีตอนเปิดกล้องใหม่ (เผื่อ EOS Webcam Utility)
            # หากหลังจากนั้นไม่ได้รับ videoFrameChanged เกิน 3 วินาทีให้แจ้งเตือน
            if (now - self._camera_started_at) > (self._WATCHDOG_GRACE_SECONDS + self._WATCHDOG_STALE_SECONDS):
                self._show_camera_alert(
                    "กล้องหยุดส่งภาพหรือไม่ตอบสนอง (อาจมีโปรแกรมอื่นใช้งานกล้องอยู่ หรือกล้องปิดพักหน้าจอ)"
                )

    def _on_reconnect_camera(self) -> None:
        """พยายามเชื่อมต่อกล้องใหม่และกลับสู่สถานะพร้อมถ่าย"""
        self._hide_camera_alert()
        self._waiting_for_first_frame = True
        if hasattr(self, "video_item") and self.video_item:
            sink = self.video_item.videoSink()
            if sink:
                sink.setVideoFrame(QVideoFrame())
        self._setup_camera()
        if self.camera is not None:
            self._show_ready_state()

    def _on_camera_alert_home(self) -> None:
        """ปิดกล้องและกลับหน้าหลักจากหน้าต่างแจ้งเตือนกล้อง"""
        self.timer.stop()
        self._stop_watchdog()
        self._hide_camera_alert()
        if self.camera:
            self.camera.stop()
        self.back_home_clicked.emit()

    def _on_video_frame_changed(self, frame: QVideoFrame) -> None:
        """ตรวจจับเฟรมสดจากกล้อง อัปเดตเวลา Watchdog และเปิด video_container เมื่อได้เฟรมแรก"""
        if frame.isValid():
            self._last_frame_time = time.monotonic()
            if self._waiting_for_first_frame:
                self._waiting_for_first_frame = False
                self.video_container.show()

    def _ensure_video_container_shown(self) -> None:
        """Timeout สำรอง เผื่อสัญญาณ videoFrameChanged ไม่ถูกเรียก"""
        if self._waiting_for_first_frame:
            self._waiting_for_first_frame = False
            self.video_container.show()

    # ------------------------------------------------------------------
    # Capture Logic
    # ------------------------------------------------------------------

    def _show_ready_state(self) -> None:
        """แสดงหน้าจอเตรียมพร้อม + โชว์วิดีโอสด"""
        self.timer.stop()
        self.content_stack.setCurrentIndex(0)

        if self.camera is None:
            self._stop_watchdog()
            self._show_camera_alert("ไม่พบกล้องที่เชื่อมต่ออยู่ กรุณาตรวจสอบสาย USB / Capture Card")
            return

        self._hide_camera_alert()
        if not self.camera.isActive():
            self.camera.start()
        self._start_watchdog()
        
        # แสดงจำนวนช็อตจริงและจำนวนช่องทั้งหมด
        total_slots = len(self.layout_config.get("slots", []))
        shot_num = self._current_shot_idx + 1
        total_shots = len(self._unique_photo_indices)
        if total_shots < total_slots:
            self.lbl_status.setText(f"📸 ช็อตที่ {shot_num} / {total_shots} ({total_slots} ช่อง)")
        else:
            self.lbl_status.setText(f"📸 รูปที่ {shot_num} / {total_shots}")
        
        self.countdown_item.hide()
        
        self._update_scene_for_current_slot()
        
        self.btn_start_capture.setVisible(False)
        self.btn_retake.setVisible(False)
        self.btn_next.setVisible(False)
        self.btn_cancel.setEnabled(True)
        
        # เริ่มนับถอยหลังถ่ายรูปอัตโนมัติ 
        self.start_countdown()

    def start_countdown(self) -> None:
        """เริ่มนับถอยหลัง (ซ้อนบนวิดีโอ)"""
        self.btn_start_capture.setVisible(False)
        self.btn_cancel.setEnabled(False)
        self.current_countdown = self.countdown_seconds

        slot = self._get_current_slot()
        if slot:
            self._set_countdown_font_px(
                compute_countdown_font_px(slot.get("width", 400), slot.get("height", 300))
            )
        self.countdown_item.setPlainText(str(self.current_countdown))
        self._center_countdown_in_current_slot()
        self.countdown_item.show()

        # เล่นเสียงนับถอยหลังเฉพาะ 3 วินาทีสุดท้าย (3, 2, 1)
        if self.current_countdown in (3, 2, 1):
            self.sound_manager.play_countdown_beep()

        self.timer.start(1000)

    def _on_timer_tick(self) -> None:
        """อัปเดตตัวเลขนับถอยหลังทุกๆ 1 วินาที"""
        self.current_countdown -= 1

        if self.current_countdown > 0:
            self.countdown_item.setPlainText(str(self.current_countdown))
            self._center_countdown_in_current_slot()
            if self.current_countdown in (3, 2, 1):
                self.sound_manager.play_countdown_beep()
        else:
            self.timer.stop()
            self.countdown_item.setPlainText("📸")
            self._center_countdown_in_current_slot()
            # หน่วงเวลาเล็กน้อยให้คนโพสค้างไว้ แล้วค่อยจับภาพ
            QTimer.singleShot(200, self._trigger_camera)

    def _trigger_flash(self) -> None:
        """แสดง Flash Effect สีขาววูบทั่ว Scene แล้ว fade ออกภายใน ~220ms"""
        if not hasattr(self, "flash_item"):
            return
        rect = self.graphics_scene.sceneRect()
        if rect.isEmpty():
            rect = QRectF(0, 0, 1200, 1800)
        self.flash_item.setRect(rect)
        self.flash_item.setOpacity(0.85)
        self.flash_item.show()
        self._flash_anim.stop()
        self._flash_anim.start()

    def _on_flash_opacity_changed(self, value) -> None:
        if hasattr(self, "flash_item"):
            try:
                self.flash_item.setOpacity(float(value))
            except Exception:
                pass

    def _on_flash_finished(self) -> None:
        if hasattr(self, "flash_item"):
            self.flash_item.setOpacity(0.0)
            self.flash_item.hide()

    def _trigger_camera(self) -> None:
        """สั่ง Webcam จับภาพ (Capture)"""
        self._stop_watchdog()
        if not self.image_capture:
            self._show_camera_alert("ไม่สามารถเข้าถึงระบบจับภาพของกล้องได้")
            return
            
        filename = f"capture_{int(time.time() * 1000)}.jpg"
        filepath = os.path.join(self.temp_dir, filename)
        
        self.countdown_item.hide()
        self.sound_manager.play_shutter()
        self._trigger_flash()
        # สั่งจับภาพและเซฟลงไฟล์
        # เมื่อเซฟเสร็จ จะไป trigger สัญญาณ imageSaved -> เรียก _on_image_saved()
        self.image_capture.captureToFile(filepath)

    def _on_image_saved(self, request_id: int, fileName: str) -> None:
        """ทำงานเมื่อกล้องบันทึกรูปเสร็จสมบูรณ์ — วางรูปลงทุก linked slot"""
        logger.info("Webcam ถ่ายภาพสำเร็จ: %s", fileName)
        self._stop_watchdog()
        self._temp_last_photo = fileName
        
        # ซ่อนเฉพาะ video_container เพื่อแสดงรูปพรีวิวที่เพิ่งถ่าย
        # (ไม่ต้องสั่ง camera.stop() เพื่อให้กล้องสตรีมต่อ ไม่เกิด Lag/Warmup ในช็อตถัดไป)
        self.video_container.hide()
        
        # วาดรูปที่เพิ่งถ่ายลงทุก Slot ที่มี photo_index เดียวกัน
        slots = self.layout_config.get("slots", [])
        if self._current_shot_idx < len(self._unique_photo_indices):
            current_pi = self._unique_photo_indices[self._current_shot_idx]
            target_slot_indices = self._photo_index_to_slots.get(current_pi, [])
            
            for slot_idx in target_slot_indices:
                slot = slots[slot_idx]
                w = slot.get("width", 400)
                h = slot.get("height", 300)
                x = slot.get("x", 0)
                y = slot.get("y", 0)
                angle = slot.get("angle", 0)
                
                pixmap = QPixmap(fileName)
                # Resize and crop
                scaled = pixmap.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                cw, ch = scaled.width(), scaled.height()
                crop_rect = QRectF((cw - w) / 2, (ch - h) / 2, w, h).toRect()
                cropped = scaled.copy(crop_rect)
                
                item = QGraphicsPixmapItem(cropped)
                item.setPos(x, y)
                item.setTransformOriginPoint(w/2, h/2)
                item.setRotation(angle)
                item.setZValue(0)
                
                self.graphics_scene.addItem(item)
                # เก็บไว้ทุก slot (ใช้ 1-based key)
                self.taken_photo_items[slot_idx + 1] = item

        self.btn_retake.setVisible(True)
        self.btn_next.setVisible(True)
        self.btn_cancel.setEnabled(True)
        
    def _on_image_error(self, request_id: int, error, errorString: str) -> None:
        """ทำงานเมื่อการจับภาพเกิดข้อผิดพลาด"""
        logger.error("Webcam Error: %s", errorString)
        QMessageBox.warning(self, "กล้องมีปัญหา", f"ไม่สามารถถ่ายภาพได้: {errorString}")
        self._show_ready_state()

    # ------------------------------------------------------------------
    # Button Actions
    # ------------------------------------------------------------------

    def _on_retake(self) -> None:
        """ทิ้งรูปเดิม แล้วกลับไปเปิดกล้องถ่ายใหม่ — ลบรูปจากทุก linked slot"""
        self._temp_last_photo = None
        
        # ลบรูปที่เพิ่งวาดใส่ออกไป — ทุก slot ที่มี photo_index เดียวกัน
        if self._current_shot_idx < len(self._unique_photo_indices):
            current_pi = self._unique_photo_indices[self._current_shot_idx]
            target_slot_indices = self._photo_index_to_slots.get(current_pi, [])
            for slot_idx in target_slot_indices:
                key = slot_idx + 1  # 1-based key
                if key in self.taken_photo_items:
                    self.graphics_scene.removeItem(self.taken_photo_items[key])
                    del self.taken_photo_items[key]
            
        self._show_ready_state()

    def _on_next(self) -> None:
        """เก็บรูปนี้ไว้ และไปลุยช็อตถัดไป (ตาม unique photo_index)"""
        if self._temp_last_photo:
            self.taken_photos.append(self._temp_last_photo)
            
        # ไม่ต้องวาดรูปลง Scene แล้ว เพราะวาดไปตั้งแต่ตอน _on_image_saved แล้วรูปนั้นก็คาอยู่แบบนั้นเลย!
        
        self._current_shot_idx += 1
        
        if self._current_shot_idx < len(self._unique_photo_indices):
            # ช็อตยังไม่ครบ ถ่ายต่อ
            self.current_photo_idx = self._current_shot_idx + 1
            self._show_ready_state()
        else:
            # ถ่ายครบโควต้าเทมเพลตแล้ว
            self._stop_watchdog()
            if self.camera:
                self.camera.stop()
            self.lbl_status.setText("✅ ถ่ายภาพเสร็จสิ้น!")
            self.content_stack.setCurrentIndex(0)
            
            # ปรับขนาดฟอนต์และตำแหน่งของข้อความรวมภาพให้อยู่กลางจอรวม (ฉากหลังคือ Scene)
            sr = self.graphics_scene.sceneRect()
            self._set_countdown_font_px(compute_processing_font_px(sr.width(), sr.height()))
            self.countdown_item.setPlainText("กำลังรวมภาพ...\nโปรดรอสักครู่")
            br = self.countdown_item.boundingRect()
            self.countdown_item.setPos(sr.width()/2 - br.width()/2, sr.height()/2 - br.height()/2)
            self.countdown_item.show()
            
            self.btn_retake.setVisible(False)
            self.btn_next.setVisible(False)
            self.btn_cancel.setEnabled(False)
            
            QTimer.singleShot(500, lambda: self.capture_finished.emit(self.taken_photos))

    def _on_cancel(self) -> None:
        """เมื่อกดยกเลิกกลางคัน ให้ปิดกล้องก่อนแล้วค่อยแจ้ง Signal"""
        self.timer.stop()
        self._stop_watchdog()
        self._hide_camera_alert()
        if self.camera:
            self.camera.stop()
        self.cancel_clicked.emit()

    def hideEvent(self, event) -> None:
        """เมื่อหน้าต่างนี้ถูกซ่อน ให้ปิดกล้องและหยุด Watchdog ด้วย"""
        super().hideEvent(event)
        self.timer.stop()
        self._stop_watchdog()
        if self.camera:
            self.camera.stop()

    def showEvent(self, event) -> None:
        """เมื่อหน้าต่างถูกเปิดขึ้นมาใหม่ ให้เปิดกล้อง (ถ้ามีรูปที่ต้องถ่าย)"""
        super().showEvent(event)
        if self.camera and self.content_stack.currentIndex() == 0:
            self.camera.start()
        # ทำการปรับขนาดให้พอดีจอทันทีที่เปิด
        if hasattr(self, 'graphics_view') and hasattr(self, 'graphics_scene'):
            self.graphics_view.fitInView(self.graphics_scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self._sync_camera_alert_geometry()
        self._apply_responsive_controls()

    def resizeEvent(self, event) -> None:
        """เมื่อหน้าต่างถูก Resize ให้ปรับขนาดของ Canvas ให้พอดีกับกรอบเสมอ"""
        super().resizeEvent(event)
        if hasattr(self, 'graphics_view') and hasattr(self, 'graphics_scene'):
            self.graphics_view.fitInView(self.graphics_scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self._sync_camera_alert_geometry()
        if hasattr(self, "_ui_resize_timer"):
            self._ui_resize_timer.start()
