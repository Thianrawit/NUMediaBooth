# NUMediaBooth — เอกสารอธิบายความสามารถ ส่วนประกอบ ที่อยู่ไฟล์ ข้อจำกัด และข้อห้าม

> **ชื่อโปรแกรม:** NUMediaBooth (Photobooth_NUMedia)  
> **เวอร์ชันปัจจุบัน:** `v2.1`  
> **แพลตฟอร์มเป้าหมาย:** Windows (PyQt6 + PyInstaller + Inno Setup)

---

## 1. ความสามารถและฟีเจอร์ทั้งหมดของโปรแกรม

### 1.1 หน้าหลัก (Home Screen — `ui/home_widget.py`)
- แสดงโลโก้ชมรม (`image/Nu media.png`) และปุ่ม **"เริ่มถ่ายภาพ"** ขนาดใหญ่
- **ทางลัดไปหน้า QR Code:** คลิกที่โลโก้มุมซ้ายบนเพื่อข้ามไปยังหน้า QR Code รับรูปย้อนหลังได้ทันที
- **ปุ่มเข้าหน้าตั้งค่าแบบป้องกันคนกดเล่น:** ต้องกดปุ่มรูปเฟืองมุมขวาบน **5 ครั้งติดกันภายใน 2 วินาที** และสามารถเปิด/ปิดการถามรหัสผ่านผู้ดูแลระบบ (ค่าเริ่มต้น `1234`) ได้
- **โหมดปุ่มกดตู้ Arcade (Keyboard Navigation):** รองรับการกดปุ่มยืนยัน (`Enter` หรือปุ่มที่ตั้งค่าไว้) เพื่อเริ่มถ่ายภาพได้ทันที
- **สลับเต็มจอได้ทุกหน้า:** กด `F11` เพื่อสลับโหมด Full Screen / หน้าต่างปกติ และจำค่าลง `config.json`

### 1.2 หน้าเลือกกรอบรูป (Template Selection — `ui/template_select_widget.py`)
- แสดงรายการ Template แบบ Grid Responsive ที่สแกนจากโฟลเดอร์ `assets/templates/`
- รองรับ **ซูมขยาย/ย่อจำนวนคอลัมน์** ด้วย `Ctrl + +`, `Ctrl + -`, และรีเซ็ตกลับเป็น 4 คอลัมน์ด้วย `Ctrl + 0` (บันทึกค่าไว้ใน `config.json`)
- **โหมดจัดเรียงและจัดการ (Arrange Mode):** กดปุ่มแก้ไข (รูปดินสอ) **5 ครั้งติดกันภายใน 2 วินาที** เพื่อเปิดโหมด:
  - ลากวางสลับลำดับ Template (Drag & Drop) บันทึกลำดับลง `template_order.json`
  - ดับเบิลคลิกเปลี่ยนชื่อ Template (เปลี่ยนชื่อทั้งไฟล์ภาพและไฟล์ `.json` คู่กัน)
  - ติ๊กซ่อน/แสดงชื่อ Template ใต้รูปได้
- รองรับ **Arcade Navigation** (ปุ่มซ้าย/ขวา เพื่อเลื่อนเลือก, ยืนยันเพื่อไปหน้าถ่ายภาพ, ย้อนกลับเพื่อกลับหน้า Home)

### 1.3 หน้าถ่ายภาพ (Camera Capture — `ui/capture_widget.py`)
- แสดง **Live Preview จากกล้อง** ซ้อนอยู่ใต้กรอบ Template จริงในตำแหน่งและมุมหมุนของช่อง (Slot) ที่กำลังจะถ่าย
- **นับถอยหลังอัตโนมัติ (Countdown Overlay):** แสดงตัวเลขนับถอยหลังกลางช่องที่กำลังถ่าย (ตั้งค่าเวลาได้ 1–10 วินาที, ค่าเริ่มต้น 3 วินาที)
- **ระบบ Linked Slots:** หาก Template กำหนดให้หลายช่องใช้ `photo_index` เดียวกัน โปรแกรมจะถ่ายเพียง 1 ช็อตแล้วนำรูปไปวางพร้อมกันทุกช่องที่เชื่อมไว้
- **ตรวจสอบและถ่ายใหม่ได้ทีละช็อต:** หลังถ่ายแต่ละช็อตจะแสดงภาพในช่องทันที พร้อมปุ่ม **ถ่ายใหม่ (Retake)** และ **ถัดไป (Next)**
- **ป้องกันเฟรมค้าง (Cold Start Protection):** ซ่อนวิดีโอไว้จนกว่าจะได้รับเฟรมสดเฟรมแรกจากกล้อง (พร้อม safety timeout 1.5 วินาที)

### 1.4 ระบบรวมภาพอัตโนมัติ (Image Composition — `image_composer.py`)
- ประมวลผลใน Background Thread (`ImageProcessorThread`) ไม่ให้หน้าจอค้าง
- วางภาพถ่ายลงในแต่ละ Slot แบบ `cover` (ขยายเต็มช่องแล้วครอปตรงกลางด้วย `LANCZOS`) พร้อมรองรับการหมุนภาพตามองศา `angle` ของแต่ละช่อง
- ซ้อนกรอบ PNG โปร่งใสทับด้านบนสุดด้วย `alpha_composite`
- ปรับขนาดภาพผลลัพธ์สุดท้ายเป็นมาตรฐาน 300 DPI สำหรับกระดาษ 4×6 นิ้ว:
  - แนวตั้ง (Portrait): `1200 × 1800 px`
  - แนวนอน (Landscape): `1800 × 1200 px`
- ส่งออกเป็นไฟล์ `.png` ชื่อ `photobooth_<YYYYMMDD_HHMMSS_ffffff>.png`

### 1.5 ระบบพิมพ์อัตโนมัติและเฝ้าระวังปริ้นเตอร์ (`printer_module.py`, `printer_monitor.py`, `ui/printer_alert_dialog.py`)
- **Silent Print:** สั่งพิมพ์อัตโนมัติทันทีหลังรวมภาพเสร็จ โดยไม่เด้งหน้าต่าง Print Dialog
- รองรับการเลือกขนาดกระดาษ (`2x6`, `4x6`, `5x7`, `A4`, `A5`, `A6`), ชนิดกระดาษ (Media Type ผ่าน `win32print` DEVMODE), และจำนวนแผ่น (1–10 แผ่น)
- **ตรวจสอบสถานะเครื่องปริ้นก่อนพิมพ์:** ตรวจจับอาการ กระดาษติด (Paper Jam), กระดาษหมด (Out of Paper), หมึกหมด/เหลือน้อย, ฝาเปิด, Offline และ Error
- หากพบปัญหาจะเด้งหน้าต่างแจ้งเตือนขนาดใหญ่ (`PrinterAlertDialog`) ให้สตาฟมองเห็นจากระยะไกล พร้อมปุ่ม **ตรวจสอบใหม่ (Retry)** หรือ **ข้ามการพิมพ์ (Skip)**

### 1.6 ระบบอัปโหลด Google Drive และหน้า QR Code (`gdrive_module.py`, `GAS/Code.gs`, `ui/finish_widget.py`)
- อัปโหลดไฟล์รูปที่รวมเสร็จแล้วไปยัง Google Drive Folder ที่กำหนด ผ่าน **Google Apps Script Web App** ใน Background Thread (`GoogleDriveUploadThread`)
- หากอัปโหลดล้มเหลวจะแจ้งเตือนให้กด **Retry** และเก็บสำเนาภาพไว้ใน `logs/crash_dumps/`
- แสดงหน้าเสร็จสิ้น (`FinishWidget`) พร้อม **QR Code** ที่ชี้ไปยังโฟลเดอร์ Google Drive (สร้างและแคชภาพ QR ไว้ล่วงหน้าใน `qr_cache.png` เพื่อให้เปิดหน้าเร็ว)

### 1.7 หน้าตั้งค่าและเครื่องมือสร้าง/แก้ไข Template (`ui/setting_widget.py`, `ui/template_editor_dialog.py`, `ui/raw_images_dialog.py`)
- **การตั้งค่าทั่วไป:** Full Screen, เวลานับถอยหลัง (1–10 วินาที), โฟลเดอร์ Export รูป, ปุ่มดูรูปดิบทั้งหมด (`RawImagesDialog`), และปุ่มล้างแคช (ลบรูปชั่วคราว, Crash Dumps, และเคลียร์ Logs)
- **Google Drive:** กรอก Folder ID หรือวางลิงก์ Google Drive เต็มรูปแบบ (ระบบตัดเอาเฉพาะ Folder ID ให้อัตโนมัติ) พร้อมปุ่มคลิกคัดลอกอีเมลระบบ `photobooth.numedia@gmail.com`
- **เครื่องปริ้นเตอร์:** เลือกปริ้นเตอร์, ขนาดกระดาษ, ชนิดกระดาษ, จำนวนสำเนา และปุ่ม **ทดสอบพิมพ์ (Test Print)**
- **กล้องถ่ายภาพ:** เลือกกล้องพร้อมหน้าต่าง Live Video Preview ทดสอบในหน้าตั้งค่า
- **Template Editor (`TemplateEditorDialog`):**
  - ลากวาง, ยืดหด 8 ทิศทาง, และหมุนกล่องช่องรูป (Slot) ด้วยเมาส์
  - รองรับ **Linked Slots** (คลิกขวาเชื่อม/ตัดการเชื่อมช่องให้ใช้รูปถ่ายช็อตเดียวกัน)
  - รองรับ **Chroma Key (ลบพื้นหลังสี)** แบบหลายเลเยอร์ (ดูดสี, กำหนดโซน ROI, ปรับ Tolerance และ Edge Crop)
  - โหมด **Dummy Preview** (แสดงภาพตัวอย่าง `dummy.jpg` ในช่องรูป), Copy/Paste/Duplicate ช่อง และ Undo/Redo
  - บันทึกไฟล์ภาพ Template และสร้างไฟล์ `.json` Layout ให้อัตโนมัติ
- **ความปลอดภัย:** เปิด/ปิดรหัสผ่านเข้าหน้าตั้งค่า และเปลี่ยนรหัสผ่านได้
- **ตั้งค่าคีย์ลัด (Key Bindings):** ตั้งปุ่ม `confirm`, `back`, `left`, `right` สำหรับควบคุมแบบตู้ Arcade

### 1.8 ระบบอัปเดตอัตโนมัติ (`auto_updater.py`)
- ตรวจสอบเวอร์ชันใหม่จาก GitHub Releases (`Thianrawit/NUMediaBooth`) อัตโนมัติหลังเปิดโปรแกรม 1 วินาที (มี Retry 3 ครั้งพร้อม exponential backoff)
- ตรวจสอบพื้นที่ว่างดิสก์ (เผื่อ Buffer 200 MB), สิทธิ์การเขียนไฟล์, ขนาดไฟล์, และ SHA-256 (ถ้ามีแนบมาใน Release) ก่อนรันตัวติดตั้งใหม่

---

## 2. ส่วนประกอบของโปรแกรม (Architecture & Modules)

| ไฟล์ / โฟลเดอร์ | หน้าที่หลัก |
| :--- | :--- |
| `main.py` | Entry point: บังคับ Locale เลขอารบิก, สร้างโฟลเดอร์ระบบ, โหลด Font (`Google Sans`), แสดง Splash Screen, เปิด `MainWindow` และสั่งเช็คอัปเดต |
| `path_manager.py` | จัดการ Path 3 แบบ: `get_resource_path()` (ไฟล์ฝังใน build), `get_dynamic_path()` (ไฟล์ข้าง `.exe`), `get_documents_path()` (โฟลเดอร์ Documents) |
| `config_manager.py` | อ่าน/เขียนไฟล์ตั้งค่า `saveSetting/config.json` และจัดการ Key Bindings |
| `logger_setup.py` | ตั้งค่า Logging ลง `app.log` และ `appError.log` รวมถึงฟังก์ชัน `save_crash_dump()` |
| `image_composer.py` | รวมภาพถ่ายลง Slot (cover/contain/stretch + หมุน) ซ้อนกรอบ PNG และปรับขนาดส่งออก |
| `chroma_key_module.py` | ลบสีพื้นหลัง Template แบบ Single/Multi-layer ด้วย NumPy + SciPy (`binary_dilation` สำหรับกัดขอบ) |
| `printer_module.py` | สั่งพิมพ์แบบ Silent Print ผ่าน `QPrinter`/`QPainter` และพยายามตั้งค่า Media Type ผ่าน `win32print` |
| `printer_monitor.py` | ตรวจสอบสถานะปริ้นเตอร์ (Paper Jam, Paper Out, Low Ink, Offline ฯลฯ) ผ่าน `win32print` และ `QPrinterInfo` |
| `gdrive_module.py` | `GoogleDriveUploadThread` เข้ารหัสภาพเป็น Base64 แล้วส่ง HTTP POST ไปยัง GAS Web App |
| `GAS/Code.gs` | โค้ด Google Apps Script ฝั่งเซิร์ฟเวอร์สำหรับรับ Base64 แล้วสร้างไฟล์ลง Google Drive Folder |
| `auto_updater.py` | ตรวจสอบและดาวน์โหลด Installer เวอร์ชันใหม่จาก GitHub Releases |
| `ui/main_window.py` | หน้าต่างหลัก (`QStackedWidget`) เชื่อมทุกหน้าจอ, จัดการ Thread รวมภาพ, พิมพ์, อัปโหลด และ QR Cache |
| `ui/home_widget.py` | หน้า Home |
| `ui/template_select_widget.py` | หน้าเลือกและจัดเรียง Template |
| `ui/capture_widget.py` | หน้าถ่ายภาพ Live Preview + Countdown |
| `ui/finish_widget.py` | หน้าเสร็จสิ้นและแสดง QR Code |
| `ui/setting_widget.py` | หน้าตั้งค่าทั้งหมด |
| `ui/template_editor_dialog.py` | หน้าต่างแก้ไข Slot และลบพื้นหลัง Chroma Key ของ Template |
| `ui/raw_images_dialog.py` | หน้าต่างดูรูปดิบในโฟลเดอร์ชั่วคราว |
| `ui/printer_alert_dialog.py` | หน้าต่างแจ้งเตือนปัญหาเครื่องปริ้นขนาดใหญ่ |
| `ui/styles.py` | ธีมสี (Dark/Orange), QSS กลาง และโหลดฟอนต์ `Google Sans` |
| `Photobooth_Numedia.spec` | ไฟล์ตั้งค่า Build ของ PyInstaller (โหมด `--onedir`) |
| `setup.iss` | สคริปต์สร้างตัวติดตั้ง Windows ของ Inno Setup |

**ไลบรารีหลักที่ใช้:** `PyQt6`, `Pillow`, `requests`, `pywin32`, `qrcode`, `numpy`, `scipy`, `packaging`

---

## 3. ที่อยู่จัดเก็บไฟล์ทั้งหมด (File & Directory Locations)

> **หมายเหตุ:** เมื่อติดตั้งผ่าน Installer (`setup.iss`) โปรแกรมจะถูกติดตั้งที่  
> `C:\Users\<Username>\Documents\NumediaBooth\` (ใช้ `PrivilegesRequired=lowest` เพื่อเลี่ยงปัญหาสิทธิ์และ Antivirus)

| ประเภทไฟล์ | โหมดพัฒนา (รัน `python main.py`) | โหมดติดตั้งเป็น `.exe` (PyInstaller `--onedir`) | หมายเหตุ |
| :--- | :--- | :--- | :--- |
| **ไฟล์ตั้งค่า (`config.json`)** | `<ProjectRoot>\saveSetting\config.json` | `<AppDir>\saveSetting\config.json` | สร้างผ่าน `get_dynamic_path()` |
| **รูปถ่ายดิบชั่วคราว** | `<ProjectRoot>\.NUMediaBooth_Temp\capture_<ts>.jpg` | `<AppDir>\.NUMediaBooth_Temp\capture_<ts>.jpg` | ลบได้จากปุ่มล้างแคชในหน้า Setting |
| **Log การทำงาน** | `<ProjectRoot>\logs\app.log` | `<AppDir>\logs\app.log` | เขียนทับใหม่ทุกครั้งที่เปิดโปรแกรม (`mode='w'`) |
| **Log ข้อผิดพลาด** | `<ProjectRoot>\logs\appError.log` | `<AppDir>\logs\appError.log` | เก็บสะสมต่อท้าย (`mode='a'`) เฉพาะระดับ `ERROR` |
| **Crash Dumps (ภาพที่พิมพ์/อัปโหลดพลาด)** | `<ProjectRoot>\logs\crash_dumps\` | `<AppDir>\logs\crash_dumps\` | เก็บสำเนาภาพที่เกิดปัญหา |
| **Template กรอบรูปและ Layout** | `<ProjectRoot>\assets\templates\` (`*.png`, `*.json`, `template_order.json`) | `<AppDir>\_internal\assets\templates\` | อ้างอิงผ่าน `get_resource_path()` (`sys._MEIPASS`) |
| **ไฟล์ภาพ UI / ไอคอน / ฟอนต์** | `<ProjectRoot>\image\`, `<ProjectRoot>\Font\` | `<AppDir>\_internal\image\`, `<AppDir>\_internal\Font\` | ฝังมากับชุด Build |
| **ไฟล์แคช QR Code** | `C:\Users\<User>\Documents\NUMediaBooth\saveSetting\qr_cache.png` | `C:\Users\<User>\Documents\NUMediaBooth\saveSetting\qr_cache.png` | สร้างผ่าน `get_documents_path()` |
| **รูปที่รวมเสร็จแล้ว (Export)** | ตามค่า `export_path` ในหน้า Setting (ค่าเริ่มต้น: `C:\Users\<User>\Pictures\NUMediaBooth_Export\`) | ตามค่า `export_path` ในหน้า Setting (ค่าเริ่มต้น: `C:\Users\<User>\Pictures\NUMediaBooth_Export\`) | รูปแบบ `photobooth_<timestamp>.png` |
| **ไฟล์ Installer ที่โหลดจาก Auto-Update** | `C:\Users\<User>\Documents\NumediaBooth\*.exe` | `C:\Users\<User>\Documents\NumediaBooth\*.exe` | ลบไฟล์ `.exe` เก่าค้างทิ้งอัตโนมัติรอบถัดไป |

---

## 4. ข้อจำกัดของโปรแกรม (Limitations)

1. **กล้องและการถ่ายภาพ (Camera & DSLR):**
   - ใช้ `QCamera` และ `QImageCapture` ของ PyQt6 ซึ่งดึงภาพจาก **วิดีโอสตรีม (Webcam / HDMI Capture Card / Webcam Utility)** เท่านั้น **ไม่รองรับ Tethered Capture** เพื่อสั่งลั่นชัตเตอร์และดึงไฟล์ความละเอียดเต็มจากเซนเซอร์ DSLR โดยตรง
   - ปัจจุบันยังไม่มีการตั้งค่า `setCameraFormat()` หรือ `setResolution()` ให้เลือกความละเอียดสูงสุดของกล้อง ทำให้บางกล้อง/การ์ดแคปเจอร์อาจรันที่ความละเอียดต่ำ (เช่น 640×480 หรือ 720p) และภาพอาจแตกเมื่อนำไปขยายใส่กรอบ
2. **ขนาดภาพผลลัพธ์ถูกจำกัดตายตัว:**
   - `merge_photobooth()` บังคับ Resize ภาพสุดท้ายให้เป็น **`1200×1800 px` (แนวตั้ง)** หรือ **`1800×1200 px` (แนวนอน)** เสมอ ไม่รองรับการส่งออกความละเอียดสูงกว่านี้หรือสัดส่วนอื่นโดยไม่ถูกยืด/บีบให้เข้าสัดส่วน 2:3
3. **การพิมพ์ (Printing):**
   - บังคับการพิมพ์เป็น **แนวตั้ง (Portrait)** เสมอใน `printer_module.py` (`setPageOrientation(Portrait)`)
   - การเปลี่ยนชนิดกระดาษ (`MediaType`) ผ่าน `win32print` อาจไม่ได้ผลกับปริ้นเตอร์บางรุ่นที่ใช้ไดรเวอร์เฉพาะทาง หรือเมื่อไม่มีสิทธิ์ระดับ `PRINTER_ALL_ACCESS`
   - การเช็คสถานะปริ้นเตอร์เชิงลึก (กระดาษหมด/ติด/หมึกหมด) พึ่งพา `win32print` จึงทำงานเต็มประสิทธิภาพเฉพาะบน **Windows**
4. **การอัปโหลด Google Drive:**
   - ผูกติดกับ URL ของ Google Apps Script กลางที่กำหนดไว้ใน `gdrive_module.py` และมี **Timeout 60 วินาที** ต่อไฟล์
   - ส่งภาพแบบ Base64 ผ่าน JSON payload ซึ่งขนาดไฟล์จะโตขึ้น ~33% และติดข้อจำกัดขนาด/โควตาของ Google Apps Script (ไม่เหมาะกับไฟล์ภาพขนาดใหญ่มากหรือเน็ตช้า)
   - QR Code ชี้ไปที่ **โฟลเดอร์รวม** ของงาน ไม่ใช่ลิงก์เฉพาะรูปของแต่ละคน
5. **ระบบอัปเดตอัตโนมัติ:**
   - ดึงข้อมูลผ่าน GitHub REST API แบบไม่ใช้ Token จึงอาจติด **Rate Limit (HTTP 403)** หากมีหลายเครื่องในเครือข่ายเดียวกันเรียกพร้อมกัน
   - หาก Release ไม่ได้แนบไฟล์ checksum (`.sha256`) ระบบจะข้ามการตรวจความถูกต้องของแฮช
6. **ระบบปฏิบัติการและการรองรับหน้าจอ:**
   - รองรับเฉพาะ **Windows** (พึ่งพา `pywin32`, `os.startfile`, และ Inno Setup)
   - หน้าต่างหลักกำหนดขนาดขั้นต่ำ `1024×700 px`
7. **ระบบ Log:**
   - `logs/app.log` เปิดด้วยโหมดเขียนทับ (`mode='w'`) ทำให้ประวัติการทำงานรอบก่อนหน้าหายทันทีเมื่อเปิดโปรแกรมใหม่ (มีเพียง `appError.log` ที่เก็บสะสม)

---

## 5. ข้อห้ามและข้อควรระวัง (Prohibitions & Warnings)

1. **ห้ามใช้งาน Google Drive โดยไม่แชร์สิทธิ์โฟลเดอร์ก่อน:**
   - ต้องแชร์โฟลเดอร์ Google Drive ปลายทางให้บัญชี **`photobooth.numedia@gmail.com`** เป็นสิทธิ์ **Editor (ผู้แก้ไข)** เท่านั้น มิฉะนั้นการอัปโหลดจะล้มเหลวทุกครั้ง
2. **ห้ามใส่ไฟล์ Template โดยไม่มีไฟล์ `.json` คู่กัน หรือแก้ไข `.json` ผิดโครงสร้าง:**
   - ไฟล์ `.json` ต้องชื่อตรงกับไฟล์ภาพและมี `total_photos >= 1` พร้อม `slots` ที่มีครบทั้ง `x`, `y`, `width > 0`, `height > 0` หากผิดพลาดการรวมภาพจะ Error ทันที
3. **ระวังข้อมูล Template หายเมื่ออัปเดต/ติดตั้งทับ:**
   - เนื่องจากโปรแกรมอ้างอิง `assets/templates` ผ่าน `get_resource_path()` (ซึ่งอยู่ในโฟลเดอร์ `_internal` ของตัวติดตั้ง) **ห้ามอัปเดตหรือถอนการติดตั้งโดยไม่สำรองโฟลเดอร์ `assets/templates` ไว้ก่อน**
4. **ห้ามกดปุ่ม "ล้างแคช" หากยังต้องการเก็บรูปดิบหรือ Crash Dumps:**
   - ปุ่มล้างแคชในหน้า Setting จะลบไฟล์ทั้งหมดใน `.NUMediaBooth_Temp` และ `logs/crash_dumps` แบบถาวร (ไม่ลง Recycle Bin) และล้างข้อมูลในไฟล์ Log
5. **ห้ามเปลี่ยนชื่อ ลบ หรือย้ายโฟลเดอร์ระบบ (`saveSetting`, `logs`, `.NUMediaBooth_Temp`, `assets/templates`) ขณะโปรแกรมกำลังทำงาน:**
   - จะทำให้การเซฟรูป, บันทึก Config, หรือเขียน Log ล้มเหลว
6. **ห้ามเปิดโปรแกรมอื่นแย่งใช้งานกล้องพร้อมกัน:**
   - กล้อง Webcam / Capture Card บน Windows มักล็อกการใช้งานได้ทีละ 1 โปรแกรม หากเปิด OBS หรือโปรแกรมกล้องอื่นค้างไว้ หน้าถ่ายภาพจะเปิดกล้องไม่ติดหรือจอดำ
7. **ห้ามตั้งชื่อไฟล์ Template ซ้ำกันหรือมีอักขระต้องห้ามของ Windows (`\ / : * ? " < > |`):**
   - การเปลี่ยนชื่อในโหมดจัดเรียงจะไปเปลี่ยนชื่อไฟล์จริงบนดิสก์โดยตรง
8. **ห้ามปล่อยพื้นที่ดิสก์เหลือน้อยกว่า 200 MB + ขนาดไฟล์อัปเดต:**
   - ระบบ Auto-Update จะปฏิเสธการดาวน์โหลด และอาจทำให้เซฟรูปถ่ายไม่ได้กลางงาน
9. **ห้ามแก้ไขไฟล์ `GAS_WEBAPP_URL` ใน `gdrive_module.py` เป็น URL ที่ไม่ขึ้นต้นด้วย `http` หรือไม่ได้ Deploy แบบเข้าถึงได้:**
   - จะทำให้ระบบอัปโหลด Google Drive ใช้งานไม่ได้ทั้งระบบ
