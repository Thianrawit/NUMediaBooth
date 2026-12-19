# ReviewIDE — 2026-12-19

## งานที่ทำ
- สร้างไฟล์เอกสาร [can.md](file:///d:/Program/NUMediaBooth/can.md) จากการตรวจสอบโค้ดจริงทั้งโปรเจกต์ `NUMediaBooth` (`v1.9`)

## สิ่งที่ครอบคลุมใน `can.md`
1. **ความสามารถและฟีเจอร์ทั้งหมด:** หน้า Home, หน้าเลือก/จัดเรียง Template, หน้าถ่ายภาพ (Live Preview + Countdown + Linked Slots), ระบบรวมภาพ (`image_composer.py`), ระบบพิมพ์อัตโนมัติและเฝ้าระวังปริ้นเตอร์ (`printer_module.py`, `printer_monitor.py`, `PrinterAlertDialog`), ระบบอัปโหลด Google Drive ผ่าน GAS และ QR Code (`gdrive_module.py`, `GAS/Code.gs`, `FinishWidget`), หน้าตั้งค่า + Template Editor (Chroma Key, Linked Slots, Dummy Preview) + Raw Images Dialog, และ Auto-Updater (`auto_updater.py`)
2. **ส่วนประกอบของโปรแกรม:** ตารางระบุหน้าที่ของทุกไฟล์/โมดูล และไลบรารีหลักที่ใช้
3. **ที่อยู่จัดเก็บไฟล์:** แยกชัดเจนทั้งโหมดพัฒนาและโหมด `.exe` (PyInstaller `--onedir` + Inno Setup)
4. **ข้อจำกัดของโปรแกรม:** อ้างอิงจากโค้ดจริง (DSLR ผ่านสตรีมวิดีโอ, ไม่มีตั้งความละเอียดกล้อง, บังคับ resize 1200x1800/1800x1200, บังคับพิมพ์ Portrait, Windows-only, GAS Base64 timeout 60s, GitHub API rate limit, `app.log` เขียนทับทุกรอบ)
5. **ข้อห้ามและข้อควรระวัง:** การแชร์สิทธิ์ Google Drive, โครงสร้าง `.json` ของ Template, ความเสี่ยงไฟล์ Template หายตอนอัปเดต, การล้างแคชถาวร, การแย่งกล้อง, พื้นที่ดิสก์ ฯลฯ

## หมายเหตุ
- ไม่มีการแก้ไขซอร์สโค้ดใดๆ ของโปรแกรม

---

## งานที่ทำเพิ่มเติม (Audit for Upgrade)
- สร้างสคริปต์ทดสอบกล้อง [tools/probe_camera_formats.py](file:///d:/Program/NUMediaBooth/tools/probe_camera_formats.py) และรันตรวจสอบจริงบนเครื่องทดสอบ (พบ 3 กล้อง: `HD Webcam`, `EOS Webcam Utility`, `Trw (Windows Virtual Camera)` ทั้งหมดรายงาน `1280x720` เพียง 1 format)
- ตรวจสอบขนาดจริงของ Template PNG ทั้ง 10 ไฟล์ใน `assets/templates/` (`1200x1800 RGBA`, `dpi=None`) และโครงสร้าง `.json` คู่กัน (พิกัดเป็น absolute pixels)
- สร้างเอกสารสรุป [audit_for_upgrade.md](file:///d:/Program/NUMediaBooth/audit_for_upgrade.md) ครบทั้ง 3 หัวข้อตามสั่ง โดยไม่ได้แก้ไขซอร์สโค้ดเดิมของโปรเจกต์

---

## งานที่ทำเพิ่มเติม (NUMediaBooth v2 Upgrade — Phases 1–6)

### ไฟล์ที่สร้างใหม่
- `camera_utils.py`: จัดอันดับและเลือก `QCameraFormat` (รองรับ `FPS == 0.0` ของ EOS Webcam Utility / Virtual Cam), สร้าง label/key, และตรวจจับกล้องความละเอียดต่ำ `<= 1280x720`
- `sound_manager.py`: จัดการเสียงนับถอยหลัง 3 วินาทีสุดท้าย + เสียงชัตเตอร์ผ่าน `QSoundEffect` พร้อมสังเคราะห์ไฟล์ `.wav` Fallback อัตโนมัติใน `.NUMediaBooth_Temp/sounds/`
- `tests/test_v2_upgrades.py`: ชุด Unit Test 9 เคสครอบคลุมทุก Phase

### ไฟล์ที่แก้ไข
- `main.py`: ตั้ง `QGuiApplication.setHighDpiScaleFactorRoundingPolicy(PassThrough)` ก่อนสร้าง `QApplication`
- `ui/styles.py`: เพิ่ม `compute_ui_scale()`, `scaled_px()`, `build_global_stylesheet(scale)` พร้อมคง `GLOBAL_STYLESHEET`
- `ui/main_window.py`: ลด `minimumSize` เป็น `860x540`, เพิ่ม debounce 80ms สำหรับอัปเดต Global QSS (>3%), เชื่อม `back_home_clicked` จากหน้าถ่ายภาพ, ส่งค่าตั้งค่ากล้อง/เสียงเข้า `setup_capture()`, เชื่อม Progressive QR + Retry ในหน้า Finish พร้อมป้องกัน session race condition
- `ui/capture_widget.py`: เปลี่ยนฟอนต์ใน `QGraphicsScene` เป็น `setPixelSize()` อิงขนาด Slot/Scene, ปรับปุ่มและสถานะแบบ Responsive (debounce 80ms), ตั้งค่า `QCameraFormat`/`QImageCapture` ความละเอียดและคุณภาพสูงสุด + ชื่อไฟล์ millisecond timestamp, Live View Mirror (`QTransform` เฉพาะพรีวิวไม่กลับรูปจริง), Frame Watchdog (4s grace + 3s stale) + Camera Alert Overlay + Reconnect, เสียงนับถอยหลัง 3 วิสุดท้าย + เสียงชัตเตอร์ + Flash Effect (220ms)
- `config_manager.py`: เพิ่ม key ใหม่ `camera_resolution`, `camera_mirror_live`, `sound_enabled`, `sound_countdown_enabled`, `sound_shutter_enabled`, `sound_volume`
- `ui/setting_widget.py`: เพิ่มตัวเลือกความละเอียดกล้อง + คำเตือน `<= 1280x720` + Live View Mirror ใน Group 4, เพิ่ม Group เสียง (Audio) พร้อม slider ความดังและปุ่มทดสอบเสียง, เพิ่มคำแนะนำแชร์โฟลเดอร์ Google Drive แบบ Viewer ใน Group 2
- `image_composer.py`: เพิ่ม `_normalize_photo_srgb()` (EXIF transpose + `ImageCms` sRGB), คงขนาด Template จริงเมื่อ `>= 1200x1800` (รองรับ 2400x3600+), ฝัง `dpi=(300, 300)` และ sRGB ICC profile
- `printer_module.py`: แปลง `QImage` เป็น `QColorSpace.NamedColorSpace.SRgb` และเลือก `Landscape`/`Portrait` อัตโนมัติตามสัดส่วนภาพ
- `gdrive_module.py`: เพิ่ม `prepare_upload_jpeg_payload()` (บีบ JPEG q=90 sRGB ลง `BytesIO` โดยไม่แตะไฟล์ Master PNG), เพิ่ม `parse_gas_response()` และ signal `upload_completed(url, id)` (คง `upload_success(url)` เดิมไว้)
- `ui/finish_widget.py`: เพิ่ม `generate_qr_pixmap()` และ Progressive QR (`uploading` -> `uploading_fallback` 10s -> `photo` <-> `photo_showing_folder`, `error` + Retry, `folder`)
- `Photobooth_Numedia.spec`: เพิ่ม `hiddenimports=['camera_utils', 'sound_manager', 'PIL.ImageCms']`

### ผลการทดสอบ
- `python -m unittest discover -s tests -p "test_v2_upgrades.py" -v`: **ผ่าน 9/9 เคส (OK)**
- `py_compile` ไฟล์ที่แก้ทั้งหมด: **ผ่าน (exit code 0)**
- Smoke test `MainWindow` (offscreen): **ผ่าน (`minimumSize=860x540`, `pages=5`)**

---

## Release Prep v2.0 & GitHub Push
- ปรับเวอร์ชันเป็น `v2.0` ใน `auto_updater.py`, `auto_updater2.py`, `can.md`
- อัปเดตไฟล์ตัวติดตั้ง `setup.iss` (`AppVersion=2.0`, `OutputBaseFilename=NUMediaBooth_Installer_v2.0`, วันที่ `19/12/2569`) พร้อมให้ผู้ใช้กด Build ต่อใน Inno Setup
- เตรียม commit และ push ขึ้น `origin/main` บน GitHub (`Thianrawit/NUMediaBooth`)
