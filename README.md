# PocketHID

<p align="center">
  <img src="https://img.shields.io/badge/Version-v2.4.1-00E5FF?style=for-the-badge" alt="PocketHID v2.4.1" />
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
| Windows 10/11 | [PocketHID-Desktop-Setup-v2.4.1.exe](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.1/PocketHID-Desktop-Setup-v2.4.1.exe) | Khuyên dùng — cài đầy đủ, hỗ trợ tự khởi động |
| Windows Portable | [PocketHID-Desktop-v2.4.1-win64.exe](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.1/PocketHID-Desktop-v2.4.1-win64.exe) | 1 tệp chạy ngay, không cần cài |
| Android 9+ | [PocketHID-v2.4.0-android-release.apk](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.0/PocketHID-v2.4.0-android-release.apk) | Tương thích Desktop v2.4.1, tự cập nhật trong app |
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
  <img src="image/screenshot_onehand_portrait.jpg" alt="Điều khiển một tay" width="30%" />
  <img src="image/screenshot_keyboard_landscape.jpg" alt="Bàn phím ngang" width="66%" />
</p>

<details>
<summary>Xem thêm 5 ảnh chế độ Android</summary>

<p align="center">
  <img src="image/screenshot_mouse_trackpad.jpg" alt="Trackpad" width="48%" />
  <img src="image/screenshot_gamepad.jpg" alt="Gamepad" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_presenter_landscape.jpg" alt="Trình chiếu ngang" width="48%" />
  <img src="image/screenshot_presenter_portrait.jpg" alt="Trình chiếu dọc" width="28%" />
  <img src="image/screenshot_onehand_landscape.jpg" alt="Một tay ngang" width="48%" />
</p>

> Chưa có ảnh mới cho Cài đặt Desktop 4 tab, Cài đặt Android 3 tab và iPhone Safari.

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

# Windows Desktop (Python 3.11 + Inno Setup 6)
cd desktop-companion
python -m pip install -e ".[dev]"
python -m pytest
.\scripts\build_installer.ps1
```

Android dùng Bluetooth HID + RFCOMM; Desktop đóng gói bằng PyInstaller và Inno Setup 6. Kiểm thử: Android 271/271 PASS (`v2.4.0`), Desktop 387/387 pytest + `--self-test` + UI smoke 4 tab (`v2.4.1`).

Quyền riêng tư: `allowBackup="false"`, token LAN qua `#token=`. Xử lý cục bộ theo mặc định; chỉ gửi âm thanh ra ngoài nếu bạn tự cấu hình `openai_compatible` API (hoặc dùng nhận diện hệ thống Google khi mở khóa trên Android).

</details>

---

Cao Nguyễn Thành An · Apache License 2.0
