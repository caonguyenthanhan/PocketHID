# 🖱️🎙️ PocketHID — AI One-Mouse PC Control (Điều khiển Máy tính bằng 1 Con Chuột, Không Cần Bàn Phím)

<p align="center">
  <img src="https://img.shields.io/badge/Version-v2.1.0-00E5FF?style=for-the-badge" alt="PocketHID v2.1.0" />
  <img src="https://img.shields.io/badge/Windows-Desktop_Companion_(Offline_AI)-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows Desktop Companion" />
  <img src="https://img.shields.io/badge/Android-9.0%2B_(Bluetooth_HID_%2B_RFCOMM)-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="Android Version" />
  <img src="https://img.shields.io/badge/Privacy-100%25_Offline_%26_Local-10B981?style=for-the-badge" alt="100% Offline" />
  <img src="https://img.shields.io/badge/Tests-412%2F412_PASS-brightgreen?style=for-the-badge" alt="Tests Passing" />
  <img src="https://img.shields.io/badge/License-Apache_2.0-orange?style=for-the-badge" alt="License" />
</p>

> **Một tay cầm chuột. Một chiếc điện thoại đặt bên cạnh (kể cả khi đã khóa màn hình). Không cần chạm vào bàn phím.**
>
> **PocketHID** là hệ sinh thái **Android + Windows Desktop AI** cho phép bạn **soạn thảo văn bản tiếng Việt/Anh bằng giọng nói** và **ra lệnh AI bấm tổ hợp phím / thao tác hệ thống mà chuột thông thường không làm được** — hoàn toàn cục bộ (100% offline), riêng tư và siêu nhẹ.

<p align="center">
  <img src="image/screenshot_onehand_portrait.jpg" alt="PocketHID One-Hand AI Voice Control" width="32%" />
  <img src="image/screenshot_keyboard_landscape.jpg" alt="PocketHID Landscape Command Deck" width="64%" />
</p>

---

## 🎯 Triết Lý Sản Phẩm: Chỉ Cần 1 Con Chuột + Giọng Nói AI

Hầu hết thao tác trên máy tính rơi vào 2 nhóm:
1. **Di chuyển & chọn điểm:** 1 con chuột đã làm rất tốt.
2. **Gõ chữ & bấm phím tắt (`Win+V`, `Ctrl+C/V`, `Enter`, `Space`, `Tab`, `Backspace`, `Alt+Tab`, `Win+Shift+S`...):** bình thường **bắt buộc phải dùng tay còn lại với lên bàn phím**.

**PocketHID giải phóng hoàn toàn bàn phím** bằng kiến trúc **2 nút tách biệt** ngay trên thanh nổi Windows và trên điện thoại Android:

| Chế độ | Kích hoạt | Nhiệm vụ |
| :--- | :--- | :--- |
| **🎙 Gõ văn bản (Dictation)** | Nút **`Ghi âm`** trên thanh nổi PC / `Ctrl+Alt+Space` / nút **`Gõ ĐT`** trên Android | Nói ra văn bản tiếng Việt/Anh chuẩn xác, tự chuyển dấu câu & xuống hàng bằng giọng nói, tùy chọn **Tiny LLM Offline** biên soạn & ngắt dòng sạch sẽ. |
| **⚡ AI Control / Agent (`Lệnh AI`)** | Nút **`⚡`** trên thanh nổi PC / `Ctrl+Alt+A` / nút **`⚡ Lệnh AI`** trên Android | Thực thi tức thì các tổ hợp phím & chuỗi thao tác bàn phím mà chuột không làm được (`Win+V`, `Ctrl+C/V/Z/A/S/W/T`, `Alt+Tab`, `Win+Shift+S`, `Enter`, `Tab`, chuỗi nhiều bước...) với **hàng rào an toàn 3 vùng**. |

---

## ✨ Tính Năng Cốt Lõi (v2.1.0)

### 1. ⚡ AI Control & Agent 2 Tầng (Chuột Không Làm Được → Agent Làm)
- **Tầng 1 — Instant Hotkey, Đồng âm VI/EN & Chuỗi lệnh (< 5 ms, 0 MB RAM):**
  - Hiểu tự nhiên cả tiếng Việt lẫn phát âm đồng âm STT: `"mở windows v"` / `"windows về"` → **`Win+V`**, `"control c"` / `"căn trôn xê"` → **`Ctrl+C`**, `"control v"` → **`Ctrl+V`**, `"mở lại tab vừa đóng"` → **`Ctrl+Shift+T`**, `"chuyển cửa sổ"` → **`Alt+Tab`**, `"chụp màn hình"` → **`Win+Shift+S`**, `"về màn hình chính"` → **`Win+D`**, âm lượng & media...
  - **Chuỗi nhiều bước:** nói *"chọn tất cả rồi sao chép rồi chuyển cửa sổ rồi dán"* → tự động thực thi `Ctrl+A → Ctrl+C → Alt+Tab → Ctrl+V`.
  - **Macro cá nhân:** tùy biến câu nói → tổ hợp phím trong `desktop_config.json`.
- **Tầng 2 — Local Tiny AI Agent Fallback (100% Offline):**
  - Khi gặp câu ra lệnh tự nhiên phức tạp không khớp Tầng 1, tự dùng chung model **Qwen2.5-Instruct INT8 (CTranslate2)** đã tải (0 MB RAM trùng lặp) để lập kế hoạch phím tắt JSON có kiểm duyệt.
- **Hàng rào An toàn 3 Vùng:**
  - 🟢 **Vùng Xanh (chạy ngay):** `Win+V`, `Ctrl+C/V/X/Z/Y/A/S/F/W/T`, `Alt+Tab`, `Win+Shift+S`, `Win+D`, Media/Volume...
  - 🟡 **Vùng Vàng (xác nhận 1 click `[✓ Chạy]` `[✕]` trên thanh nổi, tự hủy sau 8s):** `Alt+F4`, `Shift+Delete`, `Win+L`, `Win+R`, `Win+X`.
  - 🔴 **Vùng Đỏ (chặn tuyệt đối):** `shutdown`, `restart`, `format`, `powershell`, `cmd`, `regedit`...

### 2. 🎙️ Gõ Giọng Nói 1 Tay + Chốt Câu Tức Thì + Dấu Câu Nội Tuyến
- **Chốt câu & Xuất văn bản ngay (Finish vs Cancel):** Bấm dừng trên PC (`⏹`) hoặc **`✓ Chốt & Xuất`** trên Android để xuất chữ ngay lập tức (kèm cứu hộ partial 1.2s), tách biệt hoàn toàn với nút **`✕ Hủy`** (hủy câu nói nhầm không gõ ra PC).
- **Dấu câu & xuống hàng nội tuyến:** Đọc tự nhiên `phẩy`, `chấm`, `hỏi chấm`, `chấm than`, `hai chấm`, `xuống hàng`, `đoạn mới`, `gạch đầu dòng`, `mở/đóng ngoặc` + tự viết hoa sau dấu câu. Có bộ lọc bảo vệ từ ghép tiếng Việt (`chấm công`, `chấm điểm`, `nước chấm`, `phẩy tay`, `xuống hàng hóa`...).
- **Linh hoạt 2 nguồn Mic (Tự động ĐT ↔ PC):**
  - **Mic Điện thoại (ưu tiên, Zero-Setup Bluetooth RFCOMM):** Đặt điện thoại gần miệng để lọc nhiễu tối đa, bấm ghi âm ngay từ thanh nổi PC mà không cần Wi-Fi/cấu hình IP.
  - **Mic PC Offline (VinAI PhoWhisper / Whisper + Audio DSP Pro):** Tự mở WASAPI 48 kHz + lọc thông cao 80 Hz + chống đỉnh tiếng click chuột + nhận diện 100% offline.

### 3. 🧠 Offline Tiny LLM Biên Soạn & Ngắt Dòng (Zero Bloat)
- Chạy hoàn toàn trên CPU Windows qua `ctranslate2.Generator` + `tokenizers` có sẵn trong bộ cài:
  - `jncraton/Qwen2.5-0.5B-Instruct-ct2-int8` (~483 MB, nhanh & nhẹ)
  - `jncraton/Qwen2.5-1.5B-Instruct-ct2-int8` (~1.48 GB, thông minh hơn cho biên soạn & Agent)
- 3 chế độ (`Tắt 0 MB RAM` / `Chuẩn hóa dấu câu & ngắt dòng` / `Biên soạn mượt & gạch đầu dòng`), chống bịa chữ fail-open, và nút **`🧹 Giải phóng RAM AI`** theo nhu cầu.

### 4. 🔒 Chạy Ngầm & Thu Âm Khi Khóa Màn Hình Điện Thoại (2-Tier Mic)
- `HidDeviceService` duy trì kết nối Bluetooth RFCOMM ổn định ngay cả khi tắt/khóa màn hình điện thoại (`foregroundServiceType="connectedDevice|microphone"`).
- **Tự động 2 tầng:** mở khóa dùng Android `SpeechRecognizer`; khi khóa/tắt màn hình tự chuyển sang thu âm **16 kHz mono nén IMA-ADPCM 4:1 (~8 KB/s)** truyền qua Bluetooth RFCOMM về PC giải mã.
- Điều khiển trực tiếp từ **thông báo màn hình khóa** (`🎙 Ghi âm`, `⚡ Lệnh`, `⏹ Chốt & Xuất`, `✕ Hủy`) + Checklist 3 quyền chạy ngầm 1 chạm trong Cài đặt Android.

### 5. 📊 Thống Kê RAM, Pin (Điện Thoại & Laptop) & Giá Trị Thời Gian (ROI)
- Đo thực tế 100% cục bộ (RAM app/hệ thống, % pin, nhiệt độ, tốc độ hao pin thực `%/giờ` chỉ tính sau ≥ 2 phút không sạc), đồng bộ 2 chiều Laptop ↔ Điện thoại.
- Tính thời gian tiết kiệm so với gõ tay 40 WPM theo Hôm nay / 7 ngày / Tổng cộng, kèm biểu đồ 7 ngày và xuất CSV.

### 6. 📷 Ghép Đôi QR 100% Offline & Tự Động Cập Nhật Có Chữ Ký
- Quét mã QR hiển thị trên PocketHID Desktop (`pockethid://pair?v=1&...`) để đồng bộ tức thì Bluetooth + Wi-Fi LAN (CameraX + ZXing nội bộ, không cần Google Play Services).
- **In-App Auto-Update 3 lớp bảo mật:** kiểm tra HTTPS allowlist GitHub Releases, đối chiếu SHA-256 và chứng chỉ ký phát hành ghim cứng (`21b4dd3c...961a9`).

---

## 🕹️ Chế Độ Bluetooth HID Chuẩn Phần Cứng (Không Cần Cài Gì Lên Máy Đích)

Bên cạnh hệ sinh thái **Desktop AI Companion**, ứng dụng Android vẫn giữ trọn vẹn sức mạnh **Bluetooth HID Composite Device (SDP `0xC8`)** hoạt động độc lập 100% driverless trên Windows, macOS, Linux, ChromeOS, Android TV (kể cả màn hình đăng nhập & BIOS):

1. **⌨️ Smart Landscape Command Deck:** Bàn phím ngang 3 vùng công thái học (Left Deck / QWERTY + hàng số / Right Nav) với 6 layer (`TYPE`, `SHORTCUTS`, `MEDIA`, `SYSTEM`, `F-KEYS`, `NUMPAD`) + reverse-Telex tiếng Việt.
2. **🖱️ Precision Multi-Touch Trackpad:** Cử chỉ 1–4 ngón, Pinch Zoom, dải cuộn nhanh mép phải (Fast Scroll 2.5x–5.0x) và cụm phím chuột vật lý.
3. **🎮 Driverless Bluetooth Gamepad (`joy.cpl`):** Chuẩn DirectInput 13-byte Report ID 4 (11 nút, D-Pad 8 hướng, 2 cần analog 16-bit, 2 cò analog).
4. **📽️ Presenter & Laser Remote:** Chuyển slide, F5, màn hình đen/trắng, hỗ trợ ngang & dọc.
5. **📱 One-Hand Web & Video Remote:** Vuốt cuộn web/tua video 1 ngón cái + thanh giọng nói 3 nút (`Mic PC` / `Gõ ĐT` / `⚡ Lệnh AI`).
6. **🎨 Electronic Drawing Board & 🔒 Focus Mode:** Bảng vẽ Bezier cục bộ + khóa chuyển chế độ chống chạm nhầm.

<details>
<summary>📸 Xem ảnh chụp các chế độ Bluetooth HID trên Android</summary>

<p align="center">
  <img src="image/screenshot_mouse_trackpad.jpg" alt="PocketHID Precision Trackpad" width="48%" />
  <img src="image/screenshot_gamepad.jpg" alt="PocketHID Gamepad Controller" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_presenter_landscape.jpg" alt="PocketHID Presenter Landscape" width="48%" />
  <img src="image/screenshot_onehand_landscape.jpg" alt="PocketHID One-Hand Landscape" width="48%" />
</p>

</details>

---

## 📦 Tải Về & Bắt Đầu Nhanh (30 Giây)

Tải bản phát hành mới nhất tại **[GitHub Releases](https://github.com/caonguyenthanhan/PocketHID/releases/latest)**:

| Thiết bị | File tải về | Ghi chú |
| :--- | :--- | :--- |
| **Windows PC (Khuyên dùng)** | `PocketHID-Desktop-Setup-v2.1.0.exe` | Bộ cài chuẩn Inno Setup 6, khởi chạy nhanh, tích hợp icon & tùy chọn tự chạy cùng Windows |
| **Windows PC (Portable)** | `PocketHID-Desktop-v2.1.0-win64.exe` | 1 file `.exe` chạy ngay không cần cài đặt |
| **Android (9.0+ / API 28+)** | `PocketHID-v2.1.0-android-release.apk` | Đã ký khóa chính thức — hỗ trợ cập nhật trực tiếp từ trong app |

### 3 bước thiết lập:
1. **Cài PocketHID Desktop** trên Windows và **PocketHID APK** trên Android.
2. **Ghép Bluetooth** điện thoại với máy tính 1 lần (hoặc mở `⚙ Mã QR & Cài đặt` trên PC rồi quét QR từ app Android).
3. **Đặt điện thoại gần bạn & dùng 1 tay cầm chuột:**
   - Bấm nút **Ghi âm** trên thanh nổi (hoặc `Ctrl+Alt+Space`) để nói ra văn bản.
   - Bấm nút **`⚡`** (hoặc `Ctrl+Alt+A`) để ra lệnh bấm tổ hợp phím Windows (`Win+V`, `Ctrl+C`, `Ctrl+V`...).

---

## 🏗️ Kiến Trúc & Công Nghệ

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    ANDROID (PocketHID App — Kotlin/Compose)             │
│  BT HID Composite (ID 1..5)  │  HidDeviceService (2-Tier Lock-Screen)   │
│  One-Hand UI (Gõ ĐT / ⚡Lệnh) │  IMA-ADPCM 4:1 Audio Stream + Telemetry  │
└──────────────┬─────────────────────────────────────────┬────────────────┘
               │ Standard Bluetooth HID (Driverless)     │ BT RFCOMM / Local LAN
               ▼                                         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             WINDOWS (PocketHID Desktop Companion — Python/Win32)        │
│  Floating No-Activate Pill ([● Ghi âm] [⚡] [ĐT/PC] [⚙]) + Global Keys   │
│  Audio DSP Pro + PhoWhisper/Whisper STT  │  2-Tier Agent + 3-Zone Guard │
│  Offline Tiny LLM (Qwen2.5 CT2 INT8)     │  Win32 SendInput UTF-16 & VK │
└─────────────────────────────────────────────────────────────────────────┘
```

| Thành phần | Công nghệ & Kiểm thử |
| :--- | :--- |
| **Android App (`app/`)** | Kotlin 2.0, Jetpack Compose Material 3, Bluetooth HID Device API + Classic RFCOMM, CameraX + ZXing (100% offline), **256/256 JUnit 4 + Security/UI Contract Tests PASS (35 suites)** |
| **Desktop Companion (`desktop-companion/`)** | Python 3.11, Win32 `SendInput` (UTF-16 + Multi-Key VK), `faster-whisper` + `ctranslate2` + `tokenizers`, `sounddevice` WASAPI DSP, PyInstaller + Inno Setup 6, **156/156 pytest PASS + frozen `--self-test` PASS** |
| **Quyền riêng tư** | 100% xử lý cục bộ trên thiết bị của bạn; `allowBackup="false"`; không gửi dữ liệu giọng nói hay telemetry lên máy chủ ngoài |

---

## 🛠️ Biên Dịch Từ Mã Nguồn (Developers)

```bash
# 1. Clone repository
git clone https://github.com/caonguyenthanhan/PocketHID.git
cd PocketHID

# 2. Android — Unit tests & Debug APK (yêu cầu JDK 17 + Android SDK 35)
.\gradlew.bat testDebugUnitTest assembleDebug

# 3. Windows Desktop Companion — Tests & Installer (Python 3.11 + Inno Setup 6)
cd desktop-companion
pip install -e ".[dev]"
pytest -v
.\scripts\build_installer.ps1
```

---

## 🗺️ Lộ Trình Tiếp Theo (Roadmap v2.2+)

- **Live Caption & Continuous Auto-Commit:** Giảm thời gian chờ tự dừng khi ghi âm điện thoại, hiển thị trực tiếp và tự chốt từng câu ngay khi ngừng hơi mà không phải đợi hết cả đoạn dài.
- **Domain Context Window & Personal Vocabulary:** Bộ nhớ ngữ cảnh gọn nhẹ + từ điển từ khóa/thuật ngữ chuyên ngành theo từng người dùng (bơm đồng bộ vào STT, Auto-Correct 0 ms và Tiny LLM).
- **Mở rộng lệnh Agent cho khoảng trống bàn phím:** Các thao tác cơ bản chuột không làm được (`xuống hàng`, `khoảng cách`, `Shift+Enter`, `Tab`, `Backspace/Delete` theo số lần, phím mũi tên, `Home/End`, ký tự đặc biệt...).
- **Trigger bằng nút hông chuột (Push-to-Talk):** Giữ nút hông chuột để nói, thả ra để tự chốt.

---

## 📄 Bản Quyền (License)

Dự án được phát hành theo giấy phép **Apache License 2.0**.

<p align="center">
  Phát triển bởi <b>Cao Nguyễn Thành An</b>
</p>
