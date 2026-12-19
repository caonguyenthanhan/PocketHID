# 🖱️🎙️ PocketHID — AI One-Mouse PC Control (Điều khiển Máy tính bằng 1 Con Chuột, Không Cần Bàn Phím)

<p align="center">
  <img src="https://img.shields.io/badge/Version-v2.3.1-00E5FF?style=for-the-badge" alt="PocketHID v2.3.1" />
  <img src="https://img.shields.io/badge/Windows-Desktop_Companion_(Offline_AI)-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows Desktop Companion" />
  <img src="https://img.shields.io/badge/Android-9.0%2B_(BT_HID_%2B_RFCOMM)-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="Android Version" />
  <img src="https://img.shields.io/badge/iPhone-Safari_PWA_(0%C4%91)-A855F7?style=for-the-badge&logo=apple&logoColor=white" alt="iPhone Safari PWA" />
  <img src="https://img.shields.io/badge/Privacy-100%25_Offline_%26_Local-10B981?style=for-the-badge" alt="100% Offline" />
  <img src="https://img.shields.io/badge/Tests-494%2F494_PASS-brightgreen?style=for-the-badge" alt="Tests Passing" />
  <img src="https://img.shields.io/badge/License-Apache_2.0-orange?style=for-the-badge" alt="License" />
</p>

> **Một tay cầm chuột. Một chiếc điện thoại đặt bên cạnh (kể cả khi đã khóa màn hình). Không cần chạm vào bàn phím.**
>
> **PocketHID** là hệ sinh thái **Android + iPhone Safari PWA + Windows Desktop AI** cho phép bạn **gõ văn bản tiếng Việt/Anh trực tiếp ngay tại vị trí con trỏ chuột (True In-Place Live-Type)** và **ra lệnh AI bấm tổ hợp phím / thao tác bàn phím mà chuột thường không làm được** — miễn phí 100%, cục bộ (local-first) và không cần bàn phím vật lý.

<p align="center">
  <img src="image/screenshot_onehand_portrait.jpg" alt="PocketHID One-Hand AI Voice Control" width="32%" />
  <img src="image/screenshot_keyboard_landscape.jpg" alt="PocketHID Landscape Command Deck" width="64%" />
</p>

---

## 🎯 Triết Lý Sản Phẩm: Chỉ Cần 1 Con Chuột + Giọng Nói AI

Hầu hết thao tác trên máy tính rơi vào 2 nhóm:
1. **Di chuyển & chọn điểm:** 1 con chuột đã làm rất tốt.
2. **Gõ chữ & bấm phím tắt (`Win+V`, `Ctrl+C/V/Z`, `Enter`, `Shift+Enter`, `Space`, `Tab`, `Backspace`, `Alt+Tab`, `Win+Shift+S`...):** bình thường **bắt buộc phải dùng tay còn lại với lên bàn phím**.

**PocketHID giải phóng hoàn toàn bàn phím** bằng kiến trúc **2 nút tách biệt** ngay trên thanh nổi Windows, ứng dụng Android và iPhone Safari PWA:

| Chế độ | Kích hoạt | Nhiệm vụ |
| :--- | :--- | :--- |
| **🎙 Gõ văn bản (In-Place Live-Type)** | Nút **`Ghi âm`** trên thanh nổi PC / `Ctrl+Alt+Space` / nút **`Gõ ĐT`** trên Android / iPhone PWA | Nói tới đâu chữ hiện **trực tiếp ngay tại con trỏ chuột đang nhấp nháy** (chọn/sửa được ngay), tự áp dụng Từ điển 0 ms, dấu câu giọng nói & tùy chọn **Tiny LLM Offline**. |
| **⚡ AI Control / Agent (`Lệnh AI`)** | Nút **`⚡`** trên thanh nổi PC / `Ctrl+Alt+A` / nút **`⚡ Lệnh AI`** trên Android / iPhone PWA | Thực thi tức thì tổ hợp phím, chuỗi nhiều bước & bộ lệnh "Keyboard-Only Gaps" có đếm số lần lặp (`1..10`) mà chuột thường không làm được, kèm **hàng rào an toàn 3 vùng**. |

---

## ✨ Tính Năng Nổi Bật (`v2.3.1`)

### 1. ⚡ Gõ Trực Tiếp Ngay Tại Con Trỏ Chuột (True In-Place Live-Type)
- **Không dùng popup chỉ để đọc:** Bộ máy `InPlaceLiveTyper` dùng thuật toán **Unicode NFC Longest-Common-Prefix (LCP) Diff** gõ trực tiếp ngay tại con trỏ chuột trên **mọi ứng dụng Windows** (Chrome, Zalo, Word, VS Code, Notepad, khung chat AI...) — `0` Backspace khi nối từ mới, 1 batch Win32 `SendInput` nguyên tử khi chỉnh từ/chốt câu.
- **Bảo vệ an toàn đa lớp:** Theo dõi `GetForegroundWindow()` (không bao giờ xóa nhầm nếu bạn chuyển sang cửa sổ khác), giới hạn trần Backspace, tự xóa phần nháp khi bấm **`✕ Hủy`** hoặc khi gọi lệnh độc lập, và lọc sạch chuỗi trạng thái khóa màn hình.
- **Tối ưu Google STT & Gõ liên tục theo câu:** Active Silence Watchdog (`SystemMonotonicClock`) + tự chốt từng câu mượt mà trong chế độ gõ liên tục.

### 2. ⚡ AI Control & Agent 2 Tầng + Bộ Lệnh "Keyboard-Only Gaps" (`×1..10`)
- **Tầng 1 — Instant Hotkey, Đồng âm VI/EN & Chuỗi lệnh (< 5 ms, 0 MB RAM):**
  - Tổ hợp phím & điều hướng: `Win+V`, `Ctrl+C/V/X/Z/Y/A/S/W/T`, `Ctrl+Shift+T`, `Alt+Tab`, `Win+Shift+S`, `Win+D`, âm lượng & media.
  - **Keyboard-Only Gaps (có đếm số lần lặp `1..10`):** `xuống hàng` / `xuống 2 hàng` (`Enter ×N`), `xuống hàng không gửi` / `shift enter` (`Shift+Enter`), `khoảng cách` / `cách 3 cái` (`Space ×N`), `thụt lề` / `lùi lề` (`Tab` / `Shift+Tab`), `xóa 3 ký tự`, `xóa 2 từ`, `xóa tới đầu/cuối dòng`, `xóa nguyên dòng`, `đầu dòng` (`Home`), `cuối dòng` (`End`), `trái/phải/lên/xuống ×N`, chọn từ/dòng, `đổi bộ gõ` (`Ctrl+Shift`), và ký tự đặc biệt (`@ # / \ _ * =`).
  - **Chuỗi nhiều bước & Macro cá nhân:** *"chọn tất cả rồi sao chép rồi chuyển cửa sổ rồi dán"*.
- **Tầng 2 — Local Tiny AI Agent Fallback (100% Offline):** Dùng chung **Qwen2.5-Instruct INT8 (CTranslate2)** để suy luận lệnh phức tạp.
- **Hàng rào An toàn 3 Vùng:** 🟢 Chạy ngay • 🟡 Xác nhận 1 click `[✓ Chạy]` (`Alt+F4`, `Shift+Delete`, `Win+L`, `Win+R`) • 🔴 Chặn tuyệt đối (`shutdown`, `restart`, `format`, `powershell`, `cmd`, `regedit`).

### 3. 📖 Từ Điển Cá Nhân (0 ms) & Bộ Nhớ Ngữ Cảnh (`DomainContextWindow`)
- **`PersonalGlossary` (0 ms, 0 MB RAM):** Tự sửa chuẩn xác từ chuyên ngành hay nghe nhầm (*`Tiny LLM`, `Context Window`, `Live Caption`, `Google Speech-to-Text`, `README`, `repo`, `Agent`, `PWA`, `PocketHID`...*) kèm **bộ lọc bảo vệ từ ghép tiếng Việt** (không bao giờ làm hỏng *`áp lực`, `huyết áp`, `áp dụng`, `điện áp`, `biến áp`*).
- **`DomainContextWindow` (~250–400 token):** Lưu cục bộ tên cửa sổ ứng dụng đang mở (không chụp màn hình) + 3 câu gần nhất + danh sách Keywords cá nhân, bơm đồng bộ vào cả **Whisper** lẫn **Tiny LLM**. Quản lý nhanh qua **`📖 Từ điển & Ngữ cảnh`**.

### 4. 🍎 Chế Độ iPhone Safari PWA (0đ — Không Cần \$99/năm Apple Developer)
- Quét mã QR tại tab **`🍎 iPhone (Safari PWA)`** trên PC bằng **Camera mặc định của iPhone** → mở Safari → bấm **Chia sẻ (↑) → Thêm vào Màn hình chính** để xài lâu dài không giới hạn 90 ngày.
- Tích hợp 3 tab mượt mà: **🎙 Giọng nói & ⚡ Agent** (Live-Type thẳng vào con trỏ PC), **🖱 Chuột Touchpad đa điểm** (1 ngón di/click trái, 2 ngón cuộn/click phải, kéo giữ → Win32 `SendInput`), và **⌨ Phím nhanh**.
- Token nằm trong `#token=` (URL fragment — không gửi lên dòng request hay log mạng); mọi API điều khiển đều xác thực `X-PocketHID-Token`.

### 5. 🔒 Mic Khóa Màn Hình Android + 🧠 Offline Tiny LLM + 📊 Thống Kê RAM/Pin/ROI
- **2-Tier Lock-Screen Mic (`HidDeviceService`):** Mở khóa dùng `SpeechRecognizer` (Live-Type tức thì); khóa màn hình tự chuyển sang thu âm **16 kHz nén IMA-ADPCM 4:1 nối tiếp `adpcmStepIndex` + lọc ồn phần cứng `NoiseSuppressor`** truyền qua Bluetooth RFCOMM về PC giải mã bằng `PhoWhisper` / `Whisper`.
- **Offline Tiny LLM (`Qwen2.5-0.5B/1.5B-Instruct-ct2-int8`):** Biên soạn, ngắt dòng & Agent fallback 100% trên CPU Windows, có nút **`🧹 Giải phóng RAM AI`**.
- **Giao diện Android tối ưu 3 tab (`Cơ bản` · `Điều khiển` · `Hệ thống`):** Nút **Lưu** cố định trên thanh tiêu đề, mục nâng cao thu gọn dạng accordion, thống kê RAM/Pin thực & ROI, quét QR offline và tự cập nhật GitHub có xác minh SHA-256 + chữ ký chứng chỉ.

---

## 📊 Đánh Giá Khách Quan & So Sánh Với Thị Trường

Để người dùng và nhà phát triển nhìn rõ **PocketHID mạnh ở đâu** và **còn giới hạn gì**, dưới đây là bảng đối chiếu thực tế với các công cụ phổ biến nhất hiện nay (kể cả nút ghi âm tích hợp sẵn trong khung chat AI Agent như Antigravity / Cursor / ChatGPT):

| Tiêu chí | **PocketHID (`v2.3.1`)** | **Windows Voice Typing (`Win+H`)** | **Wispr Flow / Superwhisper** | **Voice trong khung chat AI Agent** |
| :--- | :--- | :--- | :--- | :--- |
| **Chi phí** | **0đ (Mã nguồn mở)** | 0đ (có sẵn Windows) | Trả phí (\$8–\$15/tháng cho bản Pro/Cloud) | Đi kèm app chat |
| **Gõ ở mọi ứng dụng Windows** | ✅ **Mọi app** (Chrome, Zalo, Word, IDE...) | ✅ Mọi app | ✅ Mọi app | ❌ **Chỉ gõ trong duy nhất 1 ô chat** |
| **Gõ trực tiếp tại con trỏ (Live-Type)** | ✅ **Có** (khi mở khóa ĐT & iPhone PWA) | ✅ Có | ⚠️ Chủ yếu chốt sau khi nhả phím | ⚠️ Chờ dịch xong mới đổ vào ô chat |
| **Biến điện thoại thành Mic gần miệng** | ✅ **Có (Bluetooth không cần Wi-Fi + khóa màn hình)** | ❌ Phụ thuộc mic laptop xa/ồn quạt | ❌ Chủ yếu dùng mic laptop | ❌ Phụ thuộc mic máy tính |
| **Điều khiển PC bằng giọng nói (Agent `⚡` + Phím tắt + Chuột)** | ✅ **Mạnh nhất:** bấm `Win+V`, `Ctrl+C/V/Z`, `Shift+Enter`, xóa ×N, Touchpad & BT HID | ❌ Rất hạn chế | ❌ Chỉ tập trung soạn thảo chữ | ❌ Không bấm phím tắt hệ thống |
| **Quyền riêng tư (Offline)** | ✅ **100% cục bộ** (chế độ Mic PC / Khóa màn hình / Tiny LLM) | ❌ Đẩy audio lên Microsoft Cloud | ⚠️ Cloud mặc định (Superwhisper có local trên Mac) | ❌ Đẩy audio lên Cloud |
| **Tiếng Việt pha tiếng Anh (VI+EN code-switching)** | ⚠️ **Khá → Tốt** (Google STT + Từ điển 0 ms; `PhoWhisper` thuần Việt dễ phiên âm từ Anh) | ⚠️ Khá (hay ngắt câu sớm, yếu ngữ cảnh chuyên ngành) | ✅ **Rất tốt** (dùng model cloud lớn) | ✅ **Rất tốt** (dùng model cloud lớn) |
| **Độ trễ khi nói đoạn dài 30s (không GPU)** | ⚠️ Mở khóa: **tức thì** • Khóa màn hình (CPU): **~7–12s** | ✅ Nhanh (Cloud) | ✅ Rất nhanh (~0.5–1.5s, Cloud) | ✅ Nhanh (~1–2s, Cloud) |

### ✅ Điểm Mạnh Cốt Lõi Của PocketHID
1. **Hệ sinh thái "1 Con Chuột + Không Bàn Phím" duy nhất ở mức 0đ:** Kết hợp cả **gõ giọng nói hệ thống**, **Agent bấm tổ hợp phím & Keyboard-Only Gaps**, **Touchpad/BT HID dự phòng**, và **chạy được trên cả Android lẫn iPhone (0đ)**.
2. **Chất lượng thu âm vượt trội mic laptop nhờ đặt điện thoại gần miệng:** Không cần mua micro rời đắt tiền, chạy thẳng qua Bluetooth RFCOMM không phụ thuộc Wi-Fi và hoạt động được cả khi khóa màn hình Android.
3. **Kiểm soát quyền riêng tư & tùy biến sâu:** Từ điển cá nhân 0 ms (có bảo vệ từ ghép tiếng Việt), Tiny LLM offline, đo thực tế RAM/Pin/ROI, không khóa hệ sinh thái và không thu phí thuê bao.

---

## ⚠️ Hạn Chế Khách Quan & Giới Hạn Nền Tảng (Công Khai Minh Bạch)

Đây là những giới hạn mang tính **hệ điều hành / phần cứng / kiến trúc** mà người dùng cần biết trước khi sử dụng:

1. **Giới hạn của iOS (Apple):**
   - Apple khóa hoàn toàn API giả lập Bluetooth HID (`BluetoothHidDevice`) và Bluetooth Classic RFCOMM trên iPhone.
   - Chế độ **iPhone Safari PWA (0đ)** hoạt động qua Wi-Fi LAN nội bộ và **không thể thu âm ngầm khi khóa màn hình iPhone** (iOS Safari tự ngắt microphone khi khóa máy). Để có thu âm khóa màn hình & BLE trên iPhone bắt buộc phải phát triển ứng dụng Native SwiftUI ký bằng chứng chỉ Apple (\$99/năm cho TestFlight/App Store, hoặc sideload qua SideStore gia hạn mỗi 7 ngày).
2. **Giới hạn tốc độ CPU Offline & mô hình thuần Việt (`PhoWhisper`):**
   - Khi chạy chế độ offline 100% trên CPU laptop (không có GPU NVIDIA CUDA), `PhoWhisper-small` cần khoảng **~1–3 giây** cho câu ngắn và **~7–12 giây** cho đoạn thu dài 25–35 giây.
   - `PhoWhisper` tối ưu sâu cho tiếng Việt thuần nên thường **phiên âm từ tiếng Anh chuyên ngành sang âm tiếng Việt** (khác với các model đa ngôn ngữ cỡ lớn trên cloud vốn mất phí API và phải gửi âm thanh ra Internet).
3. **Hành vi khác biệt của Google Speech-to-Text theo từng hãng OEM Android:**
   - Một số bản ROM Android (MIUI/HyperOS, Samsung OneUI) đôi khi bỏ qua cấu hình `SILENCE_LENGTH_MILLIS` hoặc tự ngắt phiên thu dài của Google App. PocketHID đã bổ sung Watchdog và cơ chế tự nối mạch để giảm thiểu, nhưng vẫn cần cài gói tiếng Việt offline trong Google App nếu muốn dùng chế độ mở khóa khi mất mạng.
4. **Chế độ Bluetooth HID thuần (không mở PocketHID Desktop trên PC):**
   - Nhập tiếng Việt qua chuyển đổi reverse-Telex nên bắt buộc máy tính đích phải đang bật bộ gõ **Telex** (UniKey / EVKey). *(Khi dùng cùng PocketHID Desktop trên Windows thì không cần UniKey vì dùng thẳng Win32 `KEYEVENTF_UNICODE`.)*
5. **Phạm vi AI Agent:**
   - Agent hiện tập trung vào **phím tắt, điều hướng và chuỗi thao tác bàn phím tốc độ cao (< 5 ms)** — chưa hỗ trợ Computer-Use dạng nhìn màn hình (Vision) để AI tự tìm và click vào các nút UI bất kỳ.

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

| Thiết bị | File tải về / Cách mở | Ghi chú |
| :--- | :--- | :--- |
| **Windows PC (Khuyên dùng)** | `PocketHID-Desktop-Setup-v2.3.1.exe` | Bộ cài chuẩn Inno Setup 6, kèm sẵn In-Place Live-Type & máy chủ iPhone Safari PWA |
| **Windows PC (Portable)** | `PocketHID-Desktop-v2.3.1-win64.exe` | 1 file `.exe` chạy ngay không cần cài đặt |
| **Android (9.0+ / API 28+)** | `PocketHID-v2.3.1-android-release.apk` | Đã ký khóa chính thức — hỗ trợ cập nhật trực tiếp từ trong app |
| **iPhone / iPad (0đ)** | Quét QR tại tab **`🍎 iPhone (Safari PWA)`** trên PC | Mở bằng Safari → *Chia sẻ (↑) → Thêm vào Màn hình chính* |

### 3 bước thiết lập:
1. **Cài PocketHID Desktop** trên Windows và **PocketHID APK** trên Android (hoặc quét QR trên iPhone Safari).
2. **Ghép Bluetooth** điện thoại với máy tính 1 lần (hoặc mở `⚙ Mã QR & Cài đặt` trên PC rồi quét QR).
3. **Đặt điện thoại gần bạn & dùng 1 tay cầm chuột:**
   - Bấm nút **Ghi âm** trên thanh nổi (hoặc `Ctrl+Alt+Space`) để nói — chữ chảy trực tiếp vào vị trí con trỏ chuột!
   - Bấm nút **`⚡`** (hoặc `Ctrl+Alt+A`) để ra lệnh bấm tổ hợp phím & thao tác bàn phím (`Win+V`, `Ctrl+C/V/Z`, `Shift+Enter`, `cách 3 cái`, `xóa 2 từ`...).

---

## 🏗️ Kiến Trúc & Công Nghệ

```text
┌─────────────────────────────────────────────────────────────────────────┐
│    ANDROID (Kotlin/Compose)           │    iPHONE / iPAD (Safari PWA)   │
│  BT HID + HidDeviceService (2-Tier)   │  0đ Web App (Voice/Agent/Mouse) │
│  3-Tab Settings + IMA-ADPCM + DSP     │  URL #token Fragment Auth       │
└──────────────────┬────────────────────┴───────────────┬─────────────────┘
                   │ BT RFCOMM / HID                    │ Local Wi-Fi LAN
                   ▼                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             WINDOWS (PocketHID Desktop Companion — Python/Win32)        │
│  Floating No-Activate Pill ([● Ghi âm] [⚡] [ĐT/PC] [⚙]) + Global Keys   │
│  InPlaceLiveTyper (NFC LCP Diff)     │  PersonalGlossary (0ms) + Context│
│  PhoWhisper/Whisper STT + Tiny LLM   │  2-Tier Agent + Win32 SendInput  │
└─────────────────────────────────────────────────────────────────────────┘
```

| Thành phần | Công nghệ & Kiểm thử |
| :--- | :--- |
| **Android App (`app/`)** | Kotlin 2.0, Jetpack Compose Material 3, Bluetooth HID Device API + Classic RFCOMM, CameraX + ZXing (100% offline), **262/262 JUnit 4 + Security/UI Contract Tests PASS (35 suites)** |
| **Desktop Companion (`desktop-companion/`)** | Python 3.11, Win32 `SendInput` (UTF-16 + Multi-Key VK + Mouse), `faster-whisper` + `ctranslate2` + `tokenizers`, `sounddevice` WASAPI DSP, iPhone Safari PWA server, PyInstaller + Inno Setup 6, **232/232 pytest PASS + frozen `--self-test` PASS** |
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

## 🗺️ Lộ Trình Cải Thiện Chủ Động (`v2.4.0` → `v2.5.0`)

Các khiếm khuyết hiện tại có thể khắc phục trực tiếp trong các bản kế tiếp:

### `v2.4.0` — Agent Ngữ Âm Không Dấu, Human Control & Từ Điển Di Động (1 ĐT ↔ Nhiều PC)
- **Tone-Insensitive Phonetic Agent (< 1 ms):** So khớp không dấu thanh tiếng Việt + mở rộng từ đồng nghĩa tự nhiên để bắt chính xác các lỗi phiên âm của `PhoWhisper` (`cần cho dắt` / `hân đu` / `thu hồi` → `Ctrl+Z`, `cân trôn cơ` → `Ctrl+C`, `cân trôn a` / `chọn hát` → `Ctrl+A`, `cân trôn i` → `Ctrl+I`/`Y`...).
- **Trả quyền dừng ghi âm về cho người dùng (Human Control):** Nâng cấp tùy chọn dừng ghi âm lên **`1.5s` / `3.0s` / `5.0s` / `Thủ công (Không bao giờ tự dừng — chỉ dừng khi bấm nút ⏹/✕)`** kết hợp liền mạch với In-Place Live-Type.
- **Từ điển cá nhân di động (1 Điện thoại ↔ Nhiều PC):** Lưu bản gọn trên điện thoại kèm mốc thời gian đồng bộ Last-Write-Wins sang bất kỳ PC nào kết nối (PC ở nhà & PC công ty), cho phép chỉnh trực tiếp trên Android & iPhone PWA.

### `v2.5.0` — Lock-Screen Streaming Live-Type, Hybrid BYOK STT & Nút Hông Chuột
- **Lock-Screen Streaming Live-Type:** Giải mã trượt theo cửa sổ lăn (~1.5s + VAD + prefix-commit) ngay trên luồng Bluetooth IMA-ADPCM để **khóa màn hình điện thoại vẫn hiện chữ trực tiếp tại con trỏ PC**.
- **Hybrid Cloud STT tùy chọn (Opt-in BYOK):** Giữ mặc định 100% offline miễn phí, nhưng cho phép tự dán API key cá nhân (như Groq `whisper-large-v3-turbo` ~0.3s hoặc Gemini Audio) cho người cần tốc độ tức thì & song ngữ VI+EN cực chuẩn.
- **Nút hông chuột Push-to-Talk (`XBUTTON1`/`XBUTTON2`)** + phát hiện click đổi vị trí con trỏ trong cùng 1 cửa sổ để Live-Type an toàn tuyệt đối.

---

## 📄 Bản Quyền (License)

Dự án được phát hành theo giấy phép **Apache License 2.0**.

<p align="center">
  Phát triển bởi <b>Cao Nguyễn Thành An</b>
</p>
