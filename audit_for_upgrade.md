# Audit Report for Upgrade — NUMediaBooth

เอกสารสรุปโครงสร้างโค้ดจริง ผลการทดสอบกล้องบนเครื่องทดสอบ และข้อมูลขนาด Template ปัจจุบัน เพื่อใช้เป็นฐานข้อมูลก่อนวางแผนอัปเกรดระบบ (ไม่มีการแก้ไขโค้ดเดิมของโปรเจกต์)

---

## 1. สรุปโครงสร้าง ชื่อฟังก์ชัน และตัวแปรหลัก

### 1.1 `config_manager.py`
- **Class หลัก:** `ConfigManager`
- **Path ไฟล์ตั้งค่า:** `get_dynamic_path("saveSetting/config.json")`
- **เมธอดหลัก:**
  - `load()`, `save()`, `get(key, default=None)`, `set(key, value)`, `update(new_config: dict)`, `get_all() -> dict`
  - `get_key_binding(action: str) -> int`, `set_key_binding(action: str, key_value: int) -> None`
- **Key ใน `DEFAULT_CONFIG` (`config_manager.py` บรรทัด 19–32):**
  | Key | Default Value | หมายเหตุ |
  | :--- | :--- | :--- |
  | `export_path` | `""` | โฟลเดอร์ Export รูปรวม |
  | `gdrive_folder_id` | `""` | Google Drive Folder ID |
  | `printer_name` | `""` | ชื่อเครื่องปริ้นเตอร์ |
  | `camera_name` | `""` | ชื่อกล้อง (`cam.description()`) |
  | `admin_password` | `"1234"` | รหัสผ่านเข้าหน้า Setting |
  | `countdown_seconds` | `3` | เวลานับถอยหลัง (1–10 วินาที) |
  | `password_enabled` | `True` | เปิด/ปิดการถามรหัสผ่าน |
  | `key_confirm` | `16777220` | `Qt.Key.Key_Return` |
  | `key_back` | `16777216` | `Qt.Key.Key_Escape` |
  | `key_left` | `16777234` | `Qt.Key.Key_Left` |
  | `key_right` | `16777236` | `Qt.Key.Key_Right` |
- **Key เพิ่มเติมที่ถูกเขียนลง `config.json` แบบ Dynamic จากหน้า UI (ไม่ได้อยู่ใน `DEFAULT_CONFIG`):**
  - จาก `SettingWidget.get_settings()` / `MainWindow`: `fullscreen` (`bool`, default `False`), `paper_size` (`str`, default `"A4"`), `media_type` (`str`, default `"กระดาษธรรมดา"`), `print_copies` (`int`, default `1`)
  - จาก `TemplateSelectWidget`: `template_grid_columns` (`int`, default `4`), `hide_template_names` (`bool`, default `False`)
  - Key เก่าที่ยังค้างอยู่ใน `saveSetting/config.json` จริง: `key_up` (`16777235`), `key_down` (`16777237`)

---

### 1.2 `ui/styles.py` และ `main.py`
- **การตั้งค่า DPI / Scale / Style (`main.py`):**
  - ตั้ง `os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"` ก่อนสร้าง `QApplication`
  - ตั้ง `app.setStyle("Fusion")`
  - บังคับ Locale เลขอารบิก: `QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))` (ทั้งใน `main.py` และซ้ำใน `init_app_font_and_locale()`)
  - Splash Screen: คำนวณกว้าง 50% ของ `app.primaryScreen().geometry().width()` แต่ไม่เกินความกว้างต้นฉบับของ `image/splash_logo.png` (`SmoothTransformation`) + `time.sleep(2)`
  - หลังเปิด `MainWindow` จะสร้าง `window.updater = AutoUpdater(window)` และเรียก `QTimer.singleShot(1000, window.updater.check_for_updates)`
- **การตั้งค่า Font (`ui/styles.py`):**
  - ฟังก์ชัน `init_app_font_and_locale(app=None) -> str`
  - โหลดไฟล์ `Font/GoogleSans-VariableFont_GRAD,opsz,wght.ttf` ผ่าน `QFontDatabase.addApplicationFont(...)`
  - ตั้งค่า `app.setFont(QFont(family_name, 10))` (fallback เป็น `"Google Sans"`)
- **ตัวแปรสีและ QSS หลัก (`ui/styles.py`):**
  - สีหลัก: `PRIMARY = "#FF6B2B"`, `PRIMARY_HOVER = "#E85A1F"`, `PRIMARY_PRESSED = "#D04C16"`, `ACCENT = "#FFA040"`, `BG_DARK = "#121214"`, `BG_CARD = "#1C1C1F"`, `BG_INPUT = "#26262B"`, `BG_HOVER = "#2F2F36"`, `TEXT_PRIMARY = "#FFFFFF"`, `TEXT_SECONDARY = "#B0B0BC"`, `TEXT_MUTED = "#767682"`, `BORDER = "#3E3E46"`, `SUCCESS = "#22C55E"`, `WARNING = "#F59E0B"`, `DANGER = "#EF4444"`
  - `GLOBAL_STYLESHEET`: กำหนดสไตล์ให้ `QMainWindow`, `QWidget` (`font-family: "Google Sans", "Segoe UI", sans-serif; font-size: 14px;`), `QPushButton` (`cssClass`: `primary`, `accent`, `danger`, `nav`, `nav-active`, `template-card`, `template-card-selected`), `QLabel` (`title`, `subtitle`, `muted`, `section-title`), `QLineEdit`, `QComboBox`, `QScrollArea`/`QScrollBar`, `QGroupBox`, `QCheckBox`, `QSpinBox`, `QListWidget`, `QMenu`, `QSlider`

---

### 1.3 `ui/setting_widget.py`
- **โครงสร้างหน้า Setting:** ไม่ได้ใช้ `QTabWidget` แต่ใช้ **`QScrollArea` แนวตั้งเรียง `QGroupBox` 7 หมวดหมู่** ต่อเนื่องกันในหน้าเดียว:
  1. **Group 1: การตั้งค่าทั่วไป (General)** — `chk_fullscreen`, `spin_countdown` (1–10s), `input_export_path` + `btn_browse_export`, `btn_view_raw` (`RawImagesDialog`), `btn_clear_cache`
  2. **Group 2: Google Drive** — `gdrive_hint` (คลิกคัดลอกอีเมล `photobooth.numedia@gmail.com`), `input_gdrive_id` (รองรับวาง URL เต็มแล้ว regex ตัดเหลือเฉพาะ Folder ID ใน `get_settings()`)
  3. **Group 3: เครื่องปริ้นเตอร์** — `combo_printer`, `btn_refresh_printer`, `combo_paper_size` (`2x6`, `4x6`, `5x7`, `A4`, `A5`, `A6`), `combo_media_type`, `spin_copies` (1–10), `btn_test_print`
  4. **Group 4: กล้องถ่ายภาพ (Webcam)** — `combo_camera` (`NoScrollComboBox`), `btn_refresh_camera`, `label_camera_status`, `video_widget` (`QVideoWidget` ขนาดคงที่ `320×240`), `camera_session` (`QMediaCaptureSession`), `active_camera` (`QCamera`)
     - โหลดกล้องผ่าน `QMediaDevices.videoInputs()` เก็บ `cam.description()` เป็น text และ `cam.id()` เป็น userData
     - **ยังไม่มีตัวเลือกความละเอียดกล้อง / FPS / โหมด DSLR**
  5. **Group 5: จัดการ Template** — `btn_add_template`, `btn_open_template_dir`, `list_templates`, `btn_edit_template`, `btn_delete_template`
  6. **Group 6: ตั้งรหัสผ่านโปรแกรม** — `chk_password_enabled`, `input_admin_password`, `btn_toggle_pw_visibility`
  7. **Group 7: ตั้งค่าคีย์ลัด (Key Bindings)** — `KeyBindButton` สำหรับ `confirm`, `back`, `left`, `right`
- **คลาสช่วยในไฟล์:** `NoScrollComboBox`, `KeyBindButton`
- **Signals หลัก:** `back_clicked`, `settings_saved(dict)`, `template_added(str)`
- **เมธอดสำคัญ:** `_load_printers()`, `_load_cameras()`, `_on_camera_changed()`, `_stop_camera()`, `get_settings()`, `set_settings()`, `_clear_cache()`, `_test_print()`

---

### 1.4 `image_composer.py` และ `printer_module.py`
- **`image_composer.py`:**
  - **ฟังก์ชันหลัก:** `validate_layout_config()`, `_load_image()`, `_fit_photo_to_slot(photo, slot_width, slot_height, fit_mode="cover")`, `merge_photobooth(...)`
  - **การแปลงสีและซ้อนภาพ:**
    - โหลด Template และแปลงเป็น `RGBA`, สร้าง `canvas = Image.new("RGBA", (canvas_width, canvas_height), (255, 255, 255, 255))`
    - โหลดแต่ละรูปถ่ายแปลงเป็น `RGBA`, fit ด้วย `cover` (`Image.LANCZOS`), หมุนด้วย `fitted.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)` แล้ว `canvas.paste(..., mask=fitted)`
    - ซ้อนกรอบทับด้วย `Image.alpha_composite(canvas, template)`
  - **ขนาด Output (Hardcoded):**
    - บรรทัด 360–363: บังคับ Resize ผลลัพธ์เป็น **`(1800, 1200)`** (ถ้า `width > height`) หรือ **`(1200, 1800)`** (ถ้า `height >= width`) ด้วย `Image.Resampling.LANCZOS`
    - ค่า default `output_format="PNG"` (ไม่มีการฝังค่า `dpi=(300, 300)` ใน metadata ตอน `canvas.save()`); ถ้า `JPEG` จะแปลงเป็น `RGB` (`quality=95`)
- **`printer_module.py`:**
  - **ฟังก์ชันหลัก:** `_try_set_media_type(printer_name, media_type_str)`, `silent_print_photo(image_path, config_data) -> bool`
  - **การตั้งหน้ากระดาษและการพิมพ์:**
    - พยายามแก้ `devmode.MediaType` ผ่าน `win32print.OpenPrinter(..., PRINTER_ALL_ACCESS)`
    - สร้าง `QPrinter(printer_info, QPrinter.PrinterMode.HighResolution)`
    - ตั้ง `QPageSize`: `A4`, `A5`, `A6`, `2x6` นิ้ว, `4x6` นิ้ว, `5x7` นิ้ว (default `A4`)
    - **บังคับแนวตั้งเสมอ:** `printer.setPageOrientation(QPageLayout.Orientation.Portrait)`
    - ตั้ง `CopyCount`, ตั้ง Margins เป็น `QMarginsF(0, 0, 0, 0)`
    - วาด `QImage` ลง `QPainter` โดยคำนวณ `ratio = min(page_w / img_w, page_h / img_h)` (แบบ Fit กึ่งกลางกระดาษ)

---

### 1.5 `gdrive_module.py`, `GAS/Code.gs`, `ui/finish_widget.py`, `ui/main_window.py`
- **Flow การอัปโหลดและการแสดง QR Code:**
  1. `MainWindow._on_capture_finished()` รัน `ImageProcessorThread` → เรียก `merge_photobooth()`
  2. `MainWindow._on_processing_finished(output_path)`:
     - เช็คสถานะปริ้นเตอร์ (`check_printer_status`) + พิมพ์ (`silent_print_photo`)
     - ถ้ามี `gdrive_folder_id` จะเรียก `self._start_gdrive_upload(output_path, gdrive_folder_id)` (สร้าง `GoogleDriveUploadThread` รันเบื้องหลัง)
     - สลับหน้าไป `PAGE_FINISH` ทันทีโดย **ไม่รอให้อัปโหลดเสร็จ** และส่ง `self.cached_qr_pixmap` + `gdrive_folder_id` ให้ `FinishWidget.setup_finish(...)`
  3. `GoogleDriveUploadThread.run()` (`gdrive_module.py`):
     - อ่านไฟล์ภาพทั้งหมดเป็น Base64 → ส่ง HTTP `POST` JSON (`{"image", "folder_id", "filename"}`) ไปที่ `GAS_WEBAPP_URL` (`timeout=60`)
     - หากพลาดจะเรียก `save_crash_dump()` และ emit `upload_failed(str)` → `MainWindow._on_upload_failed()` เด้ง `QMessageBox` ให้กด Retry
- **Response ที่ `GAS/Code.gs` คืนกลับมา:**
  - สำเร็จ: `{"status": "success", "url": file.getUrl(), "id": file.getId()}` (หมายเหตุ: `Code.gs` สร้าง Blob ด้วย MIME `'image/jpeg'` แม้ไฟล์ที่ส่งจะเป็น `.png` และคอมเมนต์บรรทัด `file.setSharing(...)` ไว้)
  - ล้มเหลว: `{"status": "error", "message": error.toString()}`
- **การสร้างและแสดง QR Code:**
  - `MainWindow._update_qr_cache(folder_id)` สร้าง QR จาก URL โฟลเดอร์ `https://drive.google.com/drive/folders/{folder_id}` ด้วยไลบรารี `qrcode` (`ERROR_CORRECT_L`, `box_size=10`, `border=2`)
  - บันทึกไฟล์แคชไว้ที่ `Documents/NUMediaBooth/saveSetting/qr_cache.png` แล้วโหลดเป็น `QPixmap` เก็บใน `self.cached_qr_pixmap` (ไม่ได้สร้าง QR รายไฟล์จาก `file_url` ที่ GAS คืนกลับมา)
  - `FinishWidget` แสดง QR ผ่าน `ResponsiveImageLabel` (สเกลแบบ `FastTransformation` ให้คมชัด) และซ่อน `lbl_link` ไว้

---

### 1.6 `Photobooth_Numedia.spec`
- **โหมด Build:** `--onedir` (`exclude_binaries=True` + `COLLECT`) ชื่อ `Photobooth_Numedia`, `console=False`, `upx=True`, `icon=['image\\icon.ico']`
- **`datas`:** `[('image', 'image'), ('assets', 'assets'), ('Font', 'Font')]`
- **`hiddenimports`:** `[]` (ว่าง)
- **`binaries`:** `[]`, **`excludes`:** `[]`

---

## 2. ผลการรัน `tools/probe_camera_formats.py` บนเครื่องทดสอบจริง

สร้างสคริปต์ไว้ที่ [tools/probe_camera_formats.py](file:///d:/Program/NUMediaBooth/tools/probe_camera_formats.py) และรันทดสอบได้ผลจริงดังนี้:

```text
Found 3 camera(s):

[0] Description: HD Webcam
    ID: \\?\usb#vid_5986&pid_211b&mi_00#7&d90177c&2&0000#{e5323777-f976-4f5b-9b55-b94699c46e44}\global
    Default: False
    videoFormats count: 1
      [00] 1280x720 | FPS: 30.00-30.00 | PixelFormat: Format_NV12

[1] Description: EOS Webcam Utility
    ID: \\?\root#eoswebcamsource#0000#{e5323777-f976-4f5b-9b55-b94699c46e44}\eoswebcamcamerasource
    Default: False
    videoFormats count: 1
      [00] 1280x720 | FPS: 0.00-0.00 | PixelFormat: Format_YUV420P

[2] Description: Trw (Windows Virtual Camera)
    ID: \\?\swd#vcamdevapi#e5aa70eaf60387c811491014422f185e0e8bdd49a4cfda9b5d1ecd849048c18c#{e5323777-f976-4f5b-9b55-b94699c46e44}\{fcebba03-9d13-4c13-9940-cc84fcd132d1}
    Default: False
    videoFormats count: 1
      [00] 1280x720 | FPS: 0.00-0.00 | PixelFormat: Format_NV12
```

### ข้อค้นพบสำคัญจากการ Probe กล้อง
- กล้องทั้ง 3 ตัวที่ Windows มองเห็นผ่าน Qt Multimedia (`QMediaDevices.videoInputs()`) **รายงาน `videoFormats()` เพียง 1 รายการต่อตัว และสูงสุดแค่ `1280×720` เท่านั้น**
- โดยเฉพาะ **`EOS Webcam Utility`** (ไดรเวอร์กล้อง Canon DSLR) ถูกจำกัดที่ `1280×720` (`Format_YUV420P`, `FPS: 0.00-0.00`) — แสดงให้เห็นชัดเจนว่า **การแค่เรียก `setCameraFormat()` บน `QCamera` จะไม่สามารถเพิ่มความละเอียดเกิน 720p ได้สำหรับ EOS Webcam Utility** หากต้องการความละเอียดเต็มจาก DSLR ต้องใช้ Capture Card (1080p/4K) หรือระบบ Tethered Capture (เช่น Canon EDSDK / digiCamControl / gPhoto2)

---

## 3. ผลการตรวจสอบไฟล์ Template `.png` และ `.json` ใน `assets/templates/`

### 3.1 ขนาดพิกเซลจริงของไฟล์ `.png` ทั้งหมด (10 ไฟล์)
| ไฟล์ | ขนาดพิกเซล (W × H) | โหมดสี | DPI Metadata |
| :--- | :--- | :--- | :--- |
| `1.png` – `9.png` (9 ไฟล์) | `1200 × 1800` | `RGBA` | `None` |
| `NUMEDIA.png` | `1200 × 1800` | `RGBA` | `None` |

### 3.2 โครงสร้าง `.json` คู่กันและหน่วยพิกัด
- **หน่วยพิกัด:** เป็น **ค่าพิกเซลจริง (Absolute Pixels)** อ้างอิงตรงกับขนาดภาพ `1200 × 1800` (ไม่ใช่ normalized `0.0–1.0`)
- **ตัวอย่างโครงสร้าง 2 รูปแบบที่พบในโปรเจกต์:**
  1. **รูปแบบมาตรฐาน (`1.json`, `2.json`):** ไม่มี `photo_index` และไม่มี `chroma_layers`
     ```json
     {
       "total_photos": 4,
       "slots": [
         { "x": 469, "y": 225, "width": 641, "height": 433, "angle": 6.58 }
       ]
     }
     ```
  2. **รูปแบบใหม่ที่มี Linked Slots + Chroma Key (`NUMEDIA.json`):** มี `photo_index` (0-based สำหรับเชื่อมหลายช่องใช้ช็อตเดียวกัน: 6 slots ใช้ 3 ช็อต) และ `chroma_layers`
     ```json
     {
       "total_photos": 3,
       "slots": [
         { "x": 181, "y": 382, "width": 373, "height": 283, "angle": 0.0, "photo_index": 0 }
       ],
       "chroma_layers": [
         { "color": [0, 191, 99], "rect": null, "tolerance": 30, "edge_crop": 1 }
       ]
     }
     ```
- **ข้อสังเกตสำหรับการอัปเกรดความละเอียด Template:** หากอนาคตต้องการรองรับ Template ความละเอียดสูงกว่า `1200×1800` (เช่น 600 DPI `2400×3600`) จะต้องระวังจุดที่ `image_composer.py` บังคับ resize กลับเป็น `(1200, 1800)` / `(1800, 1200)` และต้องพิจารณาว่าพิกัด `x, y, width, height` ใน `.json` ผูกกับพิกเซลต้นฉบับของไฟล์ `.png` นั้นๆ
