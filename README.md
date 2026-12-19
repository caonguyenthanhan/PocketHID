# PocketHID

<p align="center">
  <img src="https://img.shields.io/badge/Version-v3.0.0-00E5FF?style=for-the-badge" alt="PocketHID v3.0.0" />
  <img src="https://img.shields.io/badge/Windows-10%2F11-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Android-9.0%2B-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="Android 9+" />
  <img src="https://img.shields.io/badge/iPhone-Safari_PWA-A855F7?style=for-the-badge&logo=apple&logoColor=white" alt="iPhone Safari PWA" />
</p>

> Một tay cầm chuột. Mọi thao tác còn lại bằng giọng nói.
>
> Biến điện thoại thành micro, bàn phím và chuột không dây cho máy tính. Đọc văn bản, ra lệnh và sử dụng phím tắt ngay trong ứng dụng bạn đang làm việc.
>
> Miễn phí · Không cần tài khoản · Xử lý cục bộ theo mặc định

| Chế độ | Kích hoạt | Nhiệm vụ |
| :--- | :--- | :--- |
| Gõ văn bản | Ghi âm · Ctrl+Alt+Space · Mic ĐT | Gõ tại con trỏ chuột; tùy chọn tự dừng 1.5s, 3s, 5s hoặc thủ công; tự lưu 30 đoạn văn bản đã phiên âm gần nhất. |
| Ra lệnh AI | ⚡ · Ctrl+Alt+A · Lệnh AI | Bấm phím tắt (Win+V, Ctrl+C/V/Z/A, Shift+Enter, cách/xóa nhiều lần), hiểu cả lệnh không dấu hoặc nghe lệch âm như "hân đu", "thu hồi". |

---

## Tải về

Tải tại [GitHub Releases](https://github.com/caonguyenthanhan/PocketHID/releases/latest):

| Nền tảng | Tệp tải | Ghi chú |
| :--- | :--- | :--- |
| Windows 10/11 | [PocketHID-Desktop-Setup-v3.0.0.exe](https://github.com/caonguyenthanhan/PocketHID/releases/download/v3.0.0/PocketHID-Desktop-Setup-v3.0.0.exe) | Khuyên dùng — giao diện mới, tự chuyển Mic PC khi ĐT bận cuộc gọi |
| Android 9+ | [PocketHID-v2.4.2-android-release.apk](https://github.com/caonguyenthanhan/PocketHID/releases/download/v3.0.0/PocketHID-v2.4.2-android-release.apk) | Tự phát hiện khi mic bận cuộc gọi, tự cập nhật trong app |
| iPhone / iPad | Quét QR mục iPhone trên PC | Mở Safari → Chia sẻ → Thêm vào Màn hình chính |

### Dùng thử nhanh
1. Mở PocketHID Desktop, đặt con trỏ vào Notepad hoặc khung chat.
2. Bấm Ghi âm (Ctrl+Alt+Space), nói một câu rồi dừng — chữ hiện tại con trỏ.
3. Bấm ⚡ (Ctrl+Alt+A), nói "chọn tất cả" hoặc "thu hồi".

Lần đầu dùng micro PC có thể cần tải mô hình nhận diện giọng nói.

### Kết nối điện thoại
- **Android:** Bật Bluetooth, mở Cài đặt → Kết nối trên PC rồi quét QR từ app. Hỗ trợ thu âm khi khóa màn hình (chỉ Android). Vẫn dùng được chế độ Bluetooth thuần không cần app PC (cần bộ gõ Telex khi gõ tiếng Việt).
- **iPhone:** Dùng chung Wi-Fi, bật LAN Bridge và quét QR mục iPhone bằng Camera. Có đọc văn bản, lệnh AI, bàn di chuột và từ điển; micro dừng khi khóa màn hình.

---

## Hình ảnh thực tế

<p align="center">
  <img src="image/screenshot_desktop_hub_connect.png" alt="PocketHID Desktop v3.0.0 — Kết nối" width="88%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_pill.png" alt="Thanh micro nổi không cướp focus" width="46%" />
</p>

<details>
<summary>Xem thêm giao diện Desktop (Light, Dark, INS Mode & các tab)</summary>

<p align="center">
  <img src="image/screenshot_desktop_hub_connect_ins.png" alt="Desktop INS Mode — Kết nối" width="48%" />
  <img src="image/screenshot_desktop_hub_connect_dark.png" alt="Desktop Dark Mode — Kết nối nâng cao" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_hub_voice.png" alt="Giọng nói và AI" width="48%" />
  <img src="image/screenshot_desktop_hub_glossary.png" alt="Từ điển cá nhân" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_hub_history.png" alt="Lịch sử văn bản" width="48%" />
  <img src="image/screenshot_desktop_hub_system_ins.png" alt="Hệ thống và thống kê (INS Mode)" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_desktop_hub_system.png" alt="Hệ thống và thống kê (Light Mode)" width="48%" />
  <img src="image/screenshot_desktop_hub_connect_iphone.png" alt="Ghép nối iPhone Safari" width="48%" />
</p>

</details>

<details>
<summary>Xem ảnh Android & iPhone Safari</summary>

<p align="center">
  <img src="image/screenshot_onehand_portrait.jpg" alt="Điều khiển một tay" width="28%" />
  <img src="image/screenshot_iphone_pwa.png" alt="Giao diện iPhone Safari" width="28%" />
</p>
<p align="center">
  <img src="image/screenshot_keyboard_landscape.jpg" alt="Bàn phím ngang" width="62%" />
</p>
<p align="center">
  <img src="image/screenshot_mouse_trackpad.jpg" alt="Trackpad" width="48%" />
  <img src="image/screenshot_gamepad.jpg" alt="Gamepad" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_presenter_landscape.jpg" alt="Trình chiếu ngang" width="48%" />
  <img src="image/screenshot_presenter_portrait.jpg" alt="Trình chiếu dọc" width="28%" />
  <img src="image/screenshot_onehand_landscape.jpg" alt="Một tay ngang" width="48%" />
</p>

> Chưa có ảnh mới cho màn hình Cài đặt Android 3 tab (chạy `--target android` khi cắm điện thoại qua USB).

</details>

---

## Đánh giá & giới hạn

- **Điểm mạnh:** Hoạt động ở mọi app Windows, thu âm rõ nhờ điện thoại gần miệng, đồng bộ từ điển giữa điện thoại và nhiều PC, giữ an toàn 30 đoạn văn bản đã phiên âm.
- **Giới hạn:** iPhone chỉ chạy qua Wi-Fi và dừng khi khóa máy; nhận diện bằng CPU laptop chậm vài giây với đoạn dài và dễ phiên âm từ tiếng Anh; một số máy Android tự ngắt phiên nghe dài.

Chi tiết so sánh (Win+H, Wispr Flow, chat AI): [docs/BENCHMARK_AND_LIMITATIONS.md](docs/BENCHMARK_AND_LIMITATIONS.md) · Lộ trình: [docs/ROADMAP.md](docs/ROADMAP.md)

---

<details>
<summary>Dành cho lập trình viên</summary>

```powershell
# Android (JDK 17 + SDK 35)
.\gradlew.bat testDebugUnitTest assembleDebug

# Windows Desktop v3.0.0 (3 lớp: Python FastAPI --onedir + React/Tailwind + Tauri v2)
cd desktop-companion
python -m pip install -e ".[dev]"
python -m pytest
cd web; npm ci; npm test; npm run build
cd ..\shell; npm ci; npm run build
```

```powershell
# Chụp lại ảnh giao diện (dữ liệu demo cô lập, tự nhận Edge/Chrome; hỗ trợ --target android)
python desktop-companion\scripts\capture_snapshots.py --list
python desktop-companion\scripts\capture_snapshots.py
```

Android dùng Bluetooth HID + RFCOMM; Desktop `v3.0.0` theo kiến trúc 3 lớp (Tauri v2 + WebView2, FastAPI `--onedir` bind `127.0.0.1:0` có token, React 18 + Tailwind 3). Kiểm thử: Android **276/276** PASS (`v2.4.2`), Desktop **403/403** pytest + frozen service smoke PASS, Web UI **0 vi phạm contract** (`v3.0.0`).

Quyền riêng tư: `allowBackup="false"`, token LAN qua `#token=`. Xử lý cục bộ theo mặc định; chỉ gửi âm thanh ra ngoài nếu bạn tự cấu hình `openai_compatible` API (hoặc dùng nhận diện hệ thống Google khi mở khóa trên Android).

</details>

---

Cao Nguyễn Thành An · Apache License 2.0
