# EMS Management Pro — Python Edition

โปรแกรมจัดการประวัติการส่ง EMS แยกตามบริษัท ทำเป็น Web App + PWA ใช้งานจาก PC และมือถือ ผ่านเบราว์เซอร์ โดยใช้ Python/FastAPI เป็น Backend

## ระบบหลัก

- Dashboard: จำนวนพัสดุวันนี้ / สัปดาห์นี้ / เดือนนี้ / ปีนี้, จำนวนบริษัท, ค่าส่งรายเดือนและยอดสะสม, รายการเตือน
- บริษัทซ้ำ: รวมบริษัทด้วยชื่อที่ปรับรูปแบบแล้ว เช่น `บริษัท B.R.A. Trading จำกัด` และ `BRA Trading` แต่ละ shipment ยังคงเป็นคนละรายการและมีเลข EMS ของตัวเอง
- ประวัติ EMS: วันที่ส่ง, บริษัท, เลขติดตาม, ผู้รับ, โทรศัพท์, ที่อยู่, ราคา, ประเภทบริการ, สถานะ, เลขอ้างอิงและหมายเหตุ
- ค้นหา/กรอง: ชื่อบริษัท เลข EMS ผู้รับ ช่วงวันที่ และรายการที่มีคำเตือน
- นำเข้า: XLSX, XLS, XLSM, CSV, DOCX, PDF, TXT, TSV และภาพ PNG/JPG/WEBP/TIFF (OCR)
- อ่านทุกชีต Excel, เก็บข้อความต้นฉบับและตำแหน่งแถว, แสดงตัวอย่างก่อนยืนยันบันทึก
- เลข EMS ซ้ำไม่ถูกลบหรือข้าม แต่จะติดคำเตือนให้ผู้ใช้ตรวจสอบ
- วันที่ พ.ศ. แปลงเป็น ค.ศ.; เบอร์โทร 10 หลักจะไม่ถูกจับเป็นเลข EMS แบบตัวเลขล้วน
- พิมพ์รายงานจากเบราว์เซอร์และส่งออก Excel
- Backup/Restore JSON และ Google Drive (Service Account)
- GitHub Actions: pytest, compileall, import FastAPI, Docker build และตัวเลือก Deploy ไป Render
- Workflow สำรอง Google Drive อัตโนมัติทุกวันเวลา 08:00 น. เวลาไทย (ต้องตั้งค่า GitHub Secrets)

## โครงสร้างโปรเจกต์

```text
EMS-MANAGEMENT-PRO-PYTHON/
├── app/
│   ├── main.py              # FastAPI routes, CRUD, dashboard, backups
│   ├── database.py          # SQLAlchemy models, SQLite/PostgreSQL
│   ├── parsing.py           # Thai date, EMS, company normalization, table/text parsing
│   ├── importers.py         # Excel, CSV, Word, PDF, image OCR
│   ├── drive_backup.py      # Google Drive service-account backup
│   └── static/              # Web app, CSS, PWA manifest/service worker
├── tests/                   # pytest parser tests
├── .github/workflows/       # Python CI/Deploy + daily backup
├── Dockerfile
├── render.yaml
└── requirements.txt
```

## รันบน PC (Windows)

ต้องติดตั้ง Python 3.12 หรือใหม่กว่า

1. แตก ZIP แล้วเปิด PowerShell ในโฟลเดอร์โปรเจกต์
2. สร้าง virtual environment และติดตั้ง dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

3. คัดลอก `.env.example` เป็น `.env` และแก้ `ADMIN_PASSWORD` ให้เป็นรหัสผ่านที่คาดเดายาก
4. รันทดสอบและเปิดเว็บ

```powershell
python -m pytest -q
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

เปิด `http://127.0.0.1:8000` เบราว์เซอร์จะถาม Username/Password เมื่อกำหนด `ADMIN_USER` และ `ADMIN_PASSWORD` ไว้ใน `.env`

## Google Drive Backup

ระบบนี้ใช้ Google Service Account ฝั่งเซิร์ฟเวอร์ ไม่เก็บรหัสผ่านหรือ Service Account key ไว้ใน JavaScript

1. สร้าง Google Cloud Project และเปิด Google Drive API
2. สร้าง Service Account และดาวน์โหลด JSON key
3. สร้างโฟลเดอร์ใน Google Drive แล้วแชร์โฟลเดอร์ให้ `client_email` ของ Service Account เป็น Editor
4. ตั้งค่า Environment Variables บนเซิร์ฟเวอร์:
   - `GOOGLE_SERVICE_ACCOUNT_JSON` = เนื้อหา JSON key ทั้งก้อน (เก็บเป็น Secret)
   - `GOOGLE_DRIVE_FOLDER_ID` = ID ของโฟลเดอร์ปลายทาง
5. ทดสอบปุ่ม “สำรองขึ้น Google Drive ตอนนี้” ในหน้า Backup

ไฟล์สำรองจะมีทั้งไฟล์รายวันและไฟล์ Latest Backup โดยไฟล์ของวันเดิมจะถูกอัปเดต ไม่สร้างไฟล์ซ้ำทุกครั้ง

### สำรองอัตโนมัติผ่าน GitHub Actions

เพิ่ม GitHub Repository Secrets:

- `EMS_APP_URL` = URL ของเว็บที่ Deploy แล้ว เช่น `https://your-app.onrender.com`
- `ADMIN_USER` = Username สำหรับ Basic Auth
- `ADMIN_PASSWORD` = Password สำหรับ Basic Auth

Workflow `.github/workflows/daily-drive-backup.yml` จะเรียก API สำรองข้อมูลทุกวันเวลา 08:00 น. เวลาไทย และยังรันเองได้จาก Actions → Run workflow

## Deploy เป็นเว็บใช้งานจริง

FastAPI เป็น Python Server จึงไม่สามารถ Deploy backend ไป GitHub Pages แบบ static-only ได้ ใช้ GitHub Actions ทดสอบและ Build แล้ว Deploy ไปบริการที่รองรับ Docker เช่น Render หรือ Railway

### Render

1. Push โปรเจกต์นี้ขึ้น Repository ใหม่บน GitHub
2. ใน Render เลือก New → Blueprint แล้วเลือก Repository
3. ตั้งค่า Environment Variables ตามที่ `render.yaml` ขอ:
   - `DATABASE_URL` = PostgreSQL connection string
   - `ADMIN_USER` และ `ADMIN_PASSWORD`
   - `GOOGLE_SERVICE_ACCOUNT_JSON` และ `GOOGLE_DRIVE_FOLDER_ID`
4. ตั้งค่า GitHub Secret `RENDER_DEPLOY_HOOK` หากต้องการให้ GitHub Actions trigger deploy หลัง CI ผ่าน

**สำคัญ:** อย่าใช้ SQLite บนพื้นที่ Container ชั่วคราวสำหรับข้อมูลจริงระยะยาว ควรใช้ PostgreSQL ที่มี backup หรือ Persistent Disk ที่ตั้งค่าไว้ชัดเจน

## ความปลอดภัยและข้อจำกัด

- ก่อนเปิดให้ใช้งานจริง ต้องตั้ง `ADMIN_USER` และ `ADMIN_PASSWORD` บนเซิร์ฟเวอร์เสมอ
- ใช้ HTTPS เท่านั้นเมื่อเปิดจากอินเทอร์เน็ต
- จำกัดสิทธิ์ Repository และ Google Drive folder ตามนโยบายบริษัท เพราะข้อมูลอาจมีชื่อ เบอร์โทร และที่อยู่ผู้รับ
- Google Drive Backup เป็นไฟล์สำรอง ไม่ใช่การซิงก์ข้อมูลสดระหว่างเครื่อง
- PWA cache เฉพาะหน้าเว็บและไฟล์ static; การอ่าน/เขียนฐานข้อมูลต้องเชื่อมต่อเซิร์ฟเวอร์
- OCR ภาพ/PDF สแกนต้องมี Tesseract binary พร้อม language pack ไทย (`tha`) และอังกฤษ (`eng`); Dockerfile ติดตั้งไว้ให้
- OCR อาจอ่านตัวอักษรผิดได้เสมอ ผู้ใช้จึงต้องตรวจตัวอย่างก่อนกดยืนยันบันทึก
- โปรแกรมเริ่มต้นด้วย `create_all` สำหรับฐานข้อมูลใหม่; หากเปลี่ยน schema ในอนาคตต้องทำ migration ก่อน Deploy

## GitHub Actions

Workflow `EMS Management Pro - Python CI and Deploy` จะ:

1. ติดตั้ง Python 3.12 และ dependencies
2. compile Python files
3. รัน `pytest`
4. Import FastAPI app เพื่อเช็ก startup imports
5. Build Docker image
6. Trigger Render deploy เมื่อมี `RENDER_DEPLOY_HOOK`

Workflow `EMS Daily Google Drive Backup` จะขอให้เซิร์ฟเวอร์สำรองข้อมูลตามกำหนดเวลารายวัน
