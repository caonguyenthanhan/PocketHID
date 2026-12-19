# PocketHID

**Gõ văn bản và dùng phím tắt trên Windows bằng giọng nói.** Bạn có thể nói vào mic máy tính hoặc dùng điện thoại làm mic và bàn di chuột từ xa.

**Tải v2.3.1** · [Windows 10/11](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.3.1/PocketHID-Desktop-Setup-v2.3.1.exe) · [Windows không cần cài](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.3.1/PocketHID-Desktop-v2.3.1-win64.exe) · [Android 9 trở lên](https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.3.1/PocketHID-v2.3.1-android-release.apk)

[Dùng iPhone hoặc iPad qua Safari](#kết-nối-điện-thoại) · [Xem bản mới nhất](https://github.com/caonguyenthanhan/PocketHID/releases/latest)

## Thử ngay trên Windows

1. Mở **PocketHID Desktop**, rồi bấm vào trang trống trong **Notepad**.
2. Trên thanh nổi, bấm **Ghi âm PC**, nói “Hẹn gặp bạn lúc ba giờ” rồi bấm **⏹**. Câu vừa đọc sẽ hiện trong Notepad.
3. Bấm **⚡**, nói “chọn tất cả” rồi bấm **⏹**. Notepad sẽ bôi đen cả câu.

Phím tắt mặc định là `Ctrl+Alt+Space` để đọc văn bản và `Ctrl+Alt+A` để ra lệnh.

> **Dùng ngoại tuyến** · Lần đầu dùng mic PC, bạn có thể cần mạng để tải bộ nhận dạng giọng nói. Sau đó, máy tính mặc định xử lý giọng nói tại chỗ. Đọc chính tả trên điện thoại có thể cần Internet.

## Kết nối điện thoại

Mở **Mã QR & Cài đặt** trong PocketHID Desktop. Không chia sẻ mã QR hoặc liên kết điều khiển máy tính.

### Android

1. Bật Bluetooth trên cả hai thiết bị. Chọn **Android App** trên PC.
2. Trong PocketHID trên điện thoại, chọn **Quét QR ghép đôi PC** và quét mã.
3. Dùng **Mic ĐT** để đọc văn bản hoặc **Lệnh AI** để ra lệnh.

### iPhone và iPad

1. Kết nối cùng mạng Wi-Fi với PC. Trên PC, bật **LAN Bridge** và chọn **iPhone (Safari PWA)**.
2. Dùng Camera quét mã, rồi mở liên kết trong Safari. Không cần cài ứng dụng.
3. Chạm vào ô nhập và bấm mic trên bàn phím. Giữ màn hình mở khi đọc.

## Dùng Android làm chuột hoặc bàn phím

Nếu điện thoại hỗ trợ giả lập chuột và bàn phím Bluetooth, hãy ghép đôi hai thiết bị rồi chọn máy tính trong PocketHID. Bạn có thể di chuột, gõ chữ, chuyển slide và chơi game mà không cần cài PocketHID Desktop. Muốn gõ tiếng Việt, hãy bật Telex trên máy tính.

<details>
<summary>Xem giao diện Android</summary>

<p align="center">
  <img src="image/screenshot_onehand_portrait.jpg" alt="Điều khiển bằng một tay" width="32%" />
  <img src="image/screenshot_keyboard_landscape.jpg" alt="Bàn phím ngang và phím tắt" width="64%" />
</p>
<p align="center">
  <img src="image/screenshot_mouse_trackpad.jpg" alt="Bàn di chuột" width="48%" />
  <img src="image/screenshot_gamepad.jpg" alt="Tay cầm chơi game" width="48%" />
</p>
<p align="center">
  <img src="image/screenshot_presenter_landscape.jpg" alt="Điều khiển trình chiếu" width="48%" />
  <img src="image/screenshot_onehand_landscape.jpg" alt="Điều khiển một tay khi xoay ngang" width="48%" />
</p>

</details>

<details>
<summary>Dành cho lập trình viên</summary>

Chạy các lệnh sau bằng PowerShell từ thư mục gốc của dự án.

**Android** cần JDK 17 và Android SDK 35.

```powershell
.\gradlew.bat testDebugUnitTest assembleDebug
```

**Windows** cần Python 3.11 và Inno Setup 6 để tạo bộ cài. Xem thêm [tài liệu PocketHID Desktop](desktop-companion/README.md).

```powershell
cd desktop-companion
python -m pip install -e ".[dev]"
python -m pytest
.\scripts\build_installer.ps1
```

</details>

---

Cao Nguyễn Thành An · Apache License 2.0
