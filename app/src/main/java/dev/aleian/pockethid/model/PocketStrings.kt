package dev.aleian.pockethid.model

/**
 * Supported UI display languages.
 */
enum class AppLanguage {
    ENGLISH,
    VIETNAMESE;

    companion object {
        fun fromString(value: String): AppLanguage {
            return entries.firstOrNull { it.name.equals(value, ignoreCase = true) } ?: ENGLISH
        }
    }
}

/**
 * Centralized string resources for PocketHID.
 * Guarantees zero language mixing across screens and provides instant EN/VI switching.
 */
object PocketStrings {

    // --- Navigation Labels ---
    fun navKeyboard(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Keyboard"
        AppLanguage.VIETNAMESE -> "Bàn phím"
    }

    fun navMouse(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Mouse"
        AppLanguage.VIETNAMESE -> "Chuột"
    }

    fun navGamepad(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Gamepad"
        AppLanguage.VIETNAMESE -> "Tay cầm"
    }

    fun navPresenter(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Presenter"
        AppLanguage.VIETNAMESE -> "Thuyết trình"
    }

    fun navOneHand(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "1-Hand"
        AppLanguage.VIETNAMESE -> "1-Tay"
    }

    fun navDraw(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Draw"
        AppLanguage.VIETNAMESE -> "Bảng vẽ"
    }

    // --- Connection Status ---
    fun statusConnected(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "CONNECTED"
        AppLanguage.VIETNAMESE -> "ĐÃ KẾT NỐI"
    }

    fun statusConnecting(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "CONNECTING..."
        AppLanguage.VIETNAMESE -> "ĐANG KẾT NỐI..."
    }

    fun statusDisconnected(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "DISCONNECTED"
        AppLanguage.VIETNAMESE -> "CHƯA KẾT NỐI"
    }

    fun noHostConnectedPrompt(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "No host connected. Tap to select a host."
        AppLanguage.VIETNAMESE -> "Chưa kết nối máy tính. Chạm để chọn máy."
    }

    fun btnConnect(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Connect"
        AppLanguage.VIETNAMESE -> "Kết nối"
    }

    // --- Presenter Safety ---
    fun presenterStart(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "START F5"
        AppLanguage.VIETNAMESE -> "BẮT ĐẦU F5"
    }

    fun presenterResume(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "RESUME ⇧F5"
        AppLanguage.VIETNAMESE -> "TIẾP TỤC ⇧F5"
    }

    fun presenterExitSafe(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "HOLD 1.5s EXIT"
        AppLanguage.VIETNAMESE -> "GIỮ 1.5s THOÁT"
    }

    fun presenterExitHolding(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "RELEASE TO CANCEL"
        AppLanguage.VIETNAMESE -> "THẢ ĐỂ HỦY"
    }

    fun presenterBlack(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "BLACK (B)"
        AppLanguage.VIETNAMESE -> "MÀN ĐEN (B)"
    }

    fun presenterWhite(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "WHITE (W)"
        AppLanguage.VIETNAMESE -> "MÀN TRẮNG (W)"
    }

    fun presenterPointer(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "POINTER"
        AppLanguage.VIETNAMESE -> "CON TRỎ"
    }

    fun presenterPointerOn(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "POINTER ON"
        AppLanguage.VIETNAMESE -> "CON TRỎ BẬT"
    }

    fun presenterPointerTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "LASER POINTER TRACKPAD"
        AppLanguage.VIETNAMESE -> "BÀN RÊ CON TRỎ LASER"
    }

    fun presenterPointerHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Glide thumb to guide laser cursor on slide"
        AppLanguage.VIETNAMESE -> "Vuốt nhẹ để điều khiển con trỏ trên slide"
    }

    fun presenterPrevious(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PREVIOUS"
        AppLanguage.VIETNAMESE -> "TRANG TRƯỚC"
    }

    fun presenterNext(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "NEXT"
        AppLanguage.VIETNAMESE -> "TRANG TIẾP"
    }

    fun presenterModeFooter(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PRESENTER REMOTE MODE"
        AppLanguage.VIETNAMESE -> "CHẾ ĐỘ THUYẾT TRÌNH"
    }

    fun presenterExitHoldHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "HOLD 1.5s!"
        AppLanguage.VIETNAMESE -> "GIỮ 1.5s!"
    }

    // --- Gamepad Guidance ---
    fun gamepadLandscapeHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "GAMEPAD works best in landscape"
        AppLanguage.VIETNAMESE -> "GAMEPAD tối ưu nhất khi xoay ngang"
    }

    fun gamepadRotate(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Rotate"
        AppLanguage.VIETNAMESE -> "Xoay"
    }

    // --- One-Hand Remote Strings ---
    fun oneHandRightHand(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Right Hand"
        AppLanguage.VIETNAMESE -> "Tay Phải"
    }

    fun oneHandLeftHand(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Left Hand"
        AppLanguage.VIETNAMESE -> "Tay Trái"
    }

    fun oneHandWebMode(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Web Browsing"
        AppLanguage.VIETNAMESE -> "Duyệt Web"
    }

    fun oneHandVideoMode(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Video Player"
        AppLanguage.VIETNAMESE -> "Xem Video"
    }

    fun oneHandSwipeUpScroll(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "▲ Swipe: Scroll Page"
        AppLanguage.VIETNAMESE -> "▲ Vuốt: Cuộn trang"
    }

    fun oneHandSwipeUpVolume(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "▲ Swipe: Volume"
        AppLanguage.VIETNAMESE -> "▲ Vuốt: Âm lượng"
    }

    fun oneHandTapClick(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "TAP\nCLICK"
        AppLanguage.VIETNAMESE -> "CHẠM\nCLICK"
    }

    fun oneHandTapPlay(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "TAP\nPLAY"
        AppLanguage.VIETNAMESE -> "CHẠM\nPLAY"
    }

    fun oneHandBack(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "◀ Back"
        AppLanguage.VIETNAMESE -> "◀ Lùi"
    }

    fun oneHandForward(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Forward ▶"
        AppLanguage.VIETNAMESE -> "Tiến ▶"
    }

    fun oneHandSeekBack(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "◀ Seek -10s"
        AppLanguage.VIETNAMESE -> "◀ Tua -10s"
    }

    fun oneHandSeekForward(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Seek +10s ▶"
        AppLanguage.VIETNAMESE -> "Tua +10s ▶"
    }

    fun oneHandFeedbackScrollUp(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Scroll Up ↑"
        AppLanguage.VIETNAMESE -> "Cuộn lên ↑"
    }

    fun oneHandFeedbackScrollDown(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Scroll Down ↓"
        AppLanguage.VIETNAMESE -> "Cuộn xuống ↓"
    }

    fun oneHandFeedbackBack(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "← Back"
        AppLanguage.VIETNAMESE -> "← Quay lại"
    }

    fun oneHandFeedbackForward(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Forward →"
        AppLanguage.VIETNAMESE -> "Tiến tới →"
    }

    fun oneHandFeedbackVolumeUp(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Volume Up ▲"
        AppLanguage.VIETNAMESE -> "Âm lượng ▲"
    }

    fun oneHandFeedbackVolumeDown(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Volume Down ▼"
        AppLanguage.VIETNAMESE -> "Âm lượng ▼"
    }

    fun oneHandFeedbackLeftClick(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Left Click"
        AppLanguage.VIETNAMESE -> "Chuột Trái"
    }

    fun oneHandFeedbackPlayPause(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Play / Pause"
        AppLanguage.VIETNAMESE -> "Phát / Tạm dừng"
    }

    fun oneHandSwipeDownScroll(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "▼ Swipe: Scroll Page"
        AppLanguage.VIETNAMESE -> "▼ Vuốt: Cuộn trang"
    }

    fun oneHandSwipeDownVolume(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "▼ Swipe: Volume"
        AppLanguage.VIETNAMESE -> "▼ Vuốt: Âm lượng"
    }

    fun oneHandWebReload(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Reload"
        AppLanguage.VIETNAMESE -> "Tải lại"
    }

    fun oneHandWebHome(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Home"
        AppLanguage.VIETNAMESE -> "Trang chủ"
    }

    fun oneHandVideoPrev(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Prev"
        AppLanguage.VIETNAMESE -> "Trước"
    }

    fun oneHandVideoPlayPause(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Play/Pause"
        AppLanguage.VIETNAMESE -> "Phát/Dừng"
    }

    fun oneHandVideoNext(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Next"
        AppLanguage.VIETNAMESE -> "Tiếp"
    }

    fun oneHandVideoMute(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Mute"
        AppLanguage.VIETNAMESE -> "Tắt tiếng"
    }

    // --- Settings Labels ---
    fun settingsTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Settings"
        AppLanguage.VIETNAMESE -> "Cài đặt"
    }

    fun settingsLanguage(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Language / Ngôn ngữ"
        AppLanguage.VIETNAMESE -> "Ngôn ngữ / Language"
    }

    fun settingsSave(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Save Settings"
        AppLanguage.VIETNAMESE -> "Lưu cài đặt"
    }

    fun settingsReset(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Reset Defaults"
        AppLanguage.VIETNAMESE -> "Khôi phục mặc định"
    }

    // --- Service Notifications ---
    fun notifInitializing(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Initializing PocketHID..."
        AppLanguage.VIETNAMESE -> "Đang khởi tạo PocketHID..."
    }

    fun notifConnected(lang: AppLanguage, deviceName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connected to $deviceName"
        AppLanguage.VIETNAMESE -> "Đã kết nối tới $deviceName"
    }

    fun notifConnecting(lang: AppLanguage, target: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connecting to $target..."
        AppLanguage.VIETNAMESE -> "Đang kết nối tới $target..."
    }

    fun notifReady(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Ready for Bluetooth connection"
        AppLanguage.VIETNAMESE -> "Sẵn sàng kết nối Bluetooth"
    }

    fun notifDisconnecting(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Disconnecting…"
        AppLanguage.VIETNAMESE -> "Đang ngắt kết nối…"
    }

    fun notifError(lang: AppLanguage, message: String) = when (lang) {
        AppLanguage.ENGLISH -> "Error: $message"
        AppLanguage.VIETNAMESE -> "Lỗi: $message"
    }

    // --- MainActivity Bluetooth Toasts ---
    fun toastEnableBluetooth(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Please turn on Bluetooth on your phone!"
        AppLanguage.VIETNAMESE -> "Vui lòng bật Bluetooth trên điện thoại!"
    }

    fun toastConnectRequestFailed(lang: AppLanguage, deviceName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Could not send connection request to $deviceName"
        AppLanguage.VIETNAMESE -> "Không thể gửi yêu cầu kết nối tới $deviceName"
    }

    // --- MainScreen Snackbars & Banners ---
    fun snackbarConnected(lang: AppLanguage, deviceName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connected to $deviceName. Ready to control."
        AppLanguage.VIETNAMESE -> "Đã kết nối tới $deviceName. Sẵn sàng điều khiển."
    }

    fun snackbarDisconnected(lang: AppLanguage, deviceName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Disconnected from $deviceName."
        AppLanguage.VIETNAMESE -> "Đã ngắt kết nối khỏi $deviceName."
    }

    fun snackbarConnectFailed(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Could not connect. Please check host Bluetooth."
        AppLanguage.VIETNAMESE -> "Không thể kết nối. Vui lòng kiểm tra Bluetooth máy tính."
    }

    fun snackbarConnecting(lang: AppLanguage, deviceName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connecting to $deviceName…"
        AppLanguage.VIETNAMESE -> "Đang kết nối tới $deviceName…"
    }

    fun snackbarError(lang: AppLanguage, message: String) = when (lang) {
        AppLanguage.ENGLISH -> "Error: $message"
        AppLanguage.VIETNAMESE -> "Lỗi: $message"
    }

    fun bannerConnecting(lang: AppLanguage, deviceName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connecting to $deviceName…"
        AppLanguage.VIETNAMESE -> "Đang kết nối tới $deviceName…"
    }

    fun btnRetry(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Retry"
        AppLanguage.VIETNAMESE -> "Thử lại"
    }

    // --- Common Screen Toasts ---
    fun toastConnectHostFirst(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Connect to a host first."
        AppLanguage.VIETNAMESE -> "Vui lòng kết nối với máy tính trước."
    }

    fun toastPingSent(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Sent Ping Keystroke (Space)"
        AppLanguage.VIETNAMESE -> "Đã gửi tín hiệu kiểm tra (Space)"
    }

    fun toastActionTriggered(lang: AppLanguage, actionTitle: String) = when (lang) {
        AppLanguage.ENGLISH -> "$actionTitle triggered"
        AppLanguage.VIETNAMESE -> "Đã kích hoạt $actionTitle"
    }

    // --- Permission Screen ---
    fun permTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Bluetooth Permissions"
        AppLanguage.VIETNAMESE -> "Quyền Bluetooth"
    }

    fun permDescription(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PocketHID emulates a physical Bluetooth Keyboard and Mouse. Android requires permissions to advertise as a device and connect to your PC, Mac, or TV."
        AppLanguage.VIETNAMESE -> "PocketHID giả lập Bàn phím và Chuột Bluetooth vật lý. Android yêu cầu quyền để phát tín hiệu thiết bị và kết nối với PC, Mac hoặc TV của bạn."
    }

    fun permAdvertiseTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Bluetooth Advertise"
        AppLanguage.VIETNAMESE -> "Phát tín hiệu Bluetooth"
    }

    fun permAdvertiseDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Allows PC/Mac to discover this phone as HID"
        AppLanguage.VIETNAMESE -> "Cho phép PC/Mac tìm thấy điện thoại như thiết bị HID"
    }

    fun permConnectTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Bluetooth Connect"
        AppLanguage.VIETNAMESE -> "Kết nối Bluetooth"
    }

    fun permConnectDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Sends keystrokes & mouse reports to host"
        AppLanguage.VIETNAMESE -> "Gửi tín hiệu bàn phím và chuột tới máy tính"
    }

    fun permGrantButton(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Grant Permissions"
        AppLanguage.VIETNAMESE -> "Cấp quyền"
    }

    fun permOpenSettingsButton(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Open System Settings"
        AppLanguage.VIETNAMESE -> "Mở Cài đặt hệ thống"
    }

    // --- Unsupported Device Screen ---
    fun unsupportedTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "HID Device Role Not Supported"
        AppLanguage.VIETNAMESE -> "Không hỗ trợ chế độ thiết bị HID"
    }

    fun unsupportedDefaultReason(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Your device firmware does not support the Bluetooth HID Device role."
        AppLanguage.VIETNAMESE -> "Firmware thiết bị của bạn không hỗ trợ vai trò Bluetooth HID Device."
    }

    fun unsupportedDetail(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PocketHID requires the Android Bluetooth HID Device profile (API 28+). The manufacturer's firmware must have this profile enabled."
        AppLanguage.VIETNAMESE -> "PocketHID yêu cầu cấu hình Android Bluetooth HID Device (API 28+). Firmware của nhà sản xuất cần bật cấu hình này."
    }

    fun unsupportedRetryButton(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Check Again"
        AppLanguage.VIETNAMESE -> "Kiểm tra lại"
    }

    // --- One-Hand Voice & Desktop Companion Bridge ---
    fun oneHandVoiceMic(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PC Mic"
        AppLanguage.VIETNAMESE -> "Mic PC"
    }

    fun oneHandVoicePhone(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Phone Mic"
        AppLanguage.VIETNAMESE -> "Mic ĐT"
    }

    fun oneHandVoiceTriggered(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PC Recording Toggled"
        AppLanguage.VIETNAMESE -> "Đã bật/tắt ghi âm PC"
    }

    fun oneHandVoiceLanSent(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Sent Unicode to PC"
        AppLanguage.VIETNAMESE -> "Đã gửi chữ sang PC"
    }

    fun oneHandVoiceLanFailed(lang: AppLanguage, reason: String) = when (lang) {
        AppLanguage.ENGLISH -> "Desktop bridge error: $reason"
        AppLanguage.VIETNAMESE -> "Lỗi cầu nối Desktop: $reason"
    }

    fun settingsDesktopBridgeTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Desktop Voice Companion (LAN)"
        AppLanguage.VIETNAMESE -> "App phụ Desktop (Giọng nói LAN)"
    }

    fun settingsDesktopBridgeSubtitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Optional local Wi-Fi bridge to inject Vietnamese Unicode text or toggle PC recording. Off by default (pure Bluetooth HID)."
        AppLanguage.VIETNAMESE -> "Cầu nối Wi-Fi nội bộ tùy chọn để gửi chữ tiếng Việt có dấu hoặc bật/tắt ghi âm PC. Tắt mặc định (chỉ dùng Bluetooth HID)."
    }

    fun settingsDesktopBridgeEnable(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Enable Desktop LAN Bridge"
        AppLanguage.VIETNAMESE -> "Bật cầu nối LAN Desktop"
    }

    fun settingsDesktopBridgeHost(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Desktop Local IP / .local Host"
        AppLanguage.VIETNAMESE -> "IP nội bộ / tên miền .local của PC"
    }

    fun settingsDesktopBridgePort(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Bridge Port (1024–65535)"
        AppLanguage.VIETNAMESE -> "Cổng kết nối (1024–65535)"
    }

    fun settingsDesktopBridgeToken(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Shared Pairing Token"
        AppLanguage.VIETNAMESE -> "Mã ghép nối bảo mật"
    }

    fun settingsDesktopBridgeTest(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Test Connection"
        AppLanguage.VIETNAMESE -> "Kiểm tra kết nối"
    }

    fun settingsDesktopBridgeTestOk(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Desktop companion connected"
        AppLanguage.VIETNAMESE -> "Đã kết nối App phụ Desktop"
    }

    fun settingsDesktopBridgeTestFail(lang: AppLanguage, reason: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connection failed: $reason"
        AppLanguage.VIETNAMESE -> "Kết nối thất bại: $reason"
    }

    fun settingsDesktopBridgeHotkeyHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Without LAN bridge, PC Mic sends Ctrl+Alt+Space (Win/Linux) or Cmd+Option+Space (macOS) over Bluetooth HID."
        AppLanguage.VIETNAMESE -> "Khi tắt cầu nối LAN, Mic PC gửi phím tắt Ctrl+Alt+Space (Win/Linux) hoặc Cmd+Option+Space (macOS) qua Bluetooth HID."
    }

    // --- Hands-Free Desk Mic & PC Auto-Discovery ---
    fun oneHandDeskMicTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Desk Mic (Click on PC)"
        AppLanguage.VIETNAMESE -> "Mic Đặt Cạnh Miệng (Bấm trên PC)"
    }

    fun oneHandDeskMicArmed(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Ready — Click PC floating icon & speak"
        AppLanguage.VIETNAMESE -> "Sẵn sàng — Click icon nổi trên PC rồi nói"
    }

    fun oneHandDeskMicListening(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Listening from PC trigger..."
        AppLanguage.VIETNAMESE -> "Đang nghe theo lệnh từ PC..."
    }

    fun oneHandDeskMicSetupNeeded(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Configure PC LAN Bridge in Settings first"
        AppLanguage.VIETNAMESE -> "Cài IP & Token PC trong Cài đặt trước"
    }

    fun oneHandDeskMicTapToArm(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Tap to arm phone next to your mouth"
        AppLanguage.VIETNAMESE -> "Chạm để bật chế độ đặt ĐT cạnh miệng"
    }

    fun oneHandBtDeskMicReady(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Bluetooth Mic Ready — Click 'Record' on PC & speak"
        AppLanguage.VIETNAMESE -> "Bluetooth Mic sẵn sàng — Bấm 'Ghi âm' trên PC rồi nói"
    }

    fun oneHandBtDeskMicWaiting(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Open PocketHID-Desktop on PC + connect Bluetooth (auto-connects, no Wi-Fi/IP needed)"
        AppLanguage.VIETNAMESE -> "Mở PocketHID-Desktop trên PC + kết nối Bluetooth (tự kết nối, không cần Wi-Fi/IP)"
    }

    fun settingsVoiceTrailingSpace(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Append space after voice dictation"
        AppLanguage.VIETNAMESE -> "Tự thêm dấu cách cuối câu khi nói"
    }

    fun settingsVoiceTrailingSpaceDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Adds a trailing space so consecutive spoken sentences never stick together"
        AppLanguage.VIETNAMESE -> "Tự thêm khoảng trắng cuối câu để các câu nói liên tiếp không bị dính chữ"
    }

    fun settingsDesktopBridgeBtHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Bluetooth auto-connects with zero setup when PocketHID-Desktop is open on PC. LAN below is only an optional Wi-Fi fallback."
        AppLanguage.VIETNAMESE -> "Bluetooth kết nối tự động không cần cài LAN khi mở PocketHID-Desktop trên PC. Cầu nối LAN bên dưới chỉ là tùy chọn dự phòng qua Wi-Fi."
    }

    fun settingsDiscoverPc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Auto-Find PC on Wi-Fi"
        AppLanguage.VIETNAMESE -> "Tìm PC tự động (Wi-Fi)"
    }

    fun settingsDiscoveringPc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Scanning Wi-Fi..."
        AppLanguage.VIETNAMESE -> "Đang tìm PC trong Wi-Fi..."
    }

    fun settingsDiscoverPcFound(lang: AppLanguage, name: String, ip: String) = when (lang) {
        AppLanguage.ENGLISH -> "Found $name ($ip)"
        AppLanguage.VIETNAMESE -> "Đã tìm thấy $name ($ip)"
    }

    fun settingsDiscoverPcNone(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "No PC found on Wi-Fi. Check Desktop Companion is running."
        AppLanguage.VIETNAMESE -> "Không tìm thấy PC trong Wi-Fi. Kiểm tra App phụ PC đang mở."
    }

    // --- Accessibility Labels ---
    fun a11yOpenHostPairing(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Open host pairing"
        AppLanguage.VIETNAMESE -> "Mở ghép nối máy tính"
    }

    fun a11yToggleFocusLock(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Toggle focus lock"
        AppLanguage.VIETNAMESE -> "Bật hoặc tắt khóa tập trung"
    }

    fun a11yRotateScreen(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Rotate screen"
        AppLanguage.VIETNAMESE -> "Xoay màn hình"
    }

    fun a11yOpenSettings(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Open settings"
        AppLanguage.VIETNAMESE -> "Mở cài đặt"
    }

    fun a11ySwitchMode(lang: AppLanguage, modeLabel: String) = when (lang) {
        AppLanguage.ENGLISH -> "Switch to $modeLabel mode"
        AppLanguage.VIETNAMESE -> "Chuyển sang chế độ $modeLabel"
    }

    fun a11yTriggerVoice(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Trigger voice input"
        AppLanguage.VIETNAMESE -> "Kích hoạt nhập giọng nói"
    }

    fun a11ySelectLanguage(lang: AppLanguage, target: String) = when (lang) {
        AppLanguage.ENGLISH -> "Select language $target"
        AppLanguage.VIETNAMESE -> "Chọn ngôn ngữ $target"
    }

    // --- In-App Auto-Update (GitHub Releases) ---
    fun settingsUpdateTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "App Updates (GitHub)"
        AppLanguage.VIETNAMESE -> "Cập nhật ứng dụng (GitHub)"
    }

    fun settingsUpdateSubtitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Downloads official APK releases from GitHub with SHA-256 and release-key signature verification."
        AppLanguage.VIETNAMESE -> "Tải bản phát hành APK chính thức từ GitHub với xác minh SHA-256 và chữ ký phát hành."
    }

    fun settingsUpdateCurrentVersion(lang: AppLanguage, versionName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Installed version: v$versionName"
        AppLanguage.VIETNAMESE -> "Phiên bản hiện tại: v$versionName"
    }

    fun settingsUpdateAutoCheck(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Auto-check updates on launch"
        AppLanguage.VIETNAMESE -> "Tự kiểm tra cập nhật khi mở app"
    }

    fun settingsUpdateCheckButton(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Check for Updates"
        AppLanguage.VIETNAMESE -> "Kiểm tra cập nhật"
    }

    fun settingsUpdateChecking(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Checking GitHub Releases..."
        AppLanguage.VIETNAMESE -> "Đang kiểm tra GitHub Releases..."
    }

    fun settingsUpdateUpToDate(lang: AppLanguage, versionName: String) = when (lang) {
        AppLanguage.ENGLISH -> "You're up to date (v$versionName)"
        AppLanguage.VIETNAMESE -> "Bạn đang dùng bản mới nhất (v$versionName)"
    }

    fun settingsUpdateAvailable(lang: AppLanguage, tagName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Update available: $tagName"
        AppLanguage.VIETNAMESE -> "Có bản cập nhật mới: $tagName"
    }

    fun settingsUpdateDownloadInstall(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Download & Install"
        AppLanguage.VIETNAMESE -> "Tải & Cài đặt"
    }

    fun settingsUpdateDownloading(lang: AppLanguage, percent: Int) = when (lang) {
        AppLanguage.ENGLISH -> "Downloading update... $percent%"
        AppLanguage.VIETNAMESE -> "Đang tải bản cập nhật... $percent%"
    }

    fun settingsUpdateVerifying(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Verifying SHA-256 & signature..."
        AppLanguage.VIETNAMESE -> "Đang xác minh SHA-256 & chữ ký..."
    }

    fun settingsUpdateInstallNow(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Install Update Now"
        AppLanguage.VIETNAMESE -> "Cài đặt ngay"
    }

    fun settingsUpdateNeedPermission(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Allow 'Install unknown apps' for PocketHID, then tap Install again."
        AppLanguage.VIETNAMESE -> "Hãy bật quyền 'Cài đặt ứng dụng không xác định' cho PocketHID rồi bấm Cài đặt lại."
    }

    fun settingsUpdateError(lang: AppLanguage, reason: String) = when (lang) {
        AppLanguage.ENGLISH -> "Update failed: $reason"
        AppLanguage.VIETNAMESE -> "Cập nhật thất bại: $reason"
    }

    fun bannerUpdateAvailable(lang: AppLanguage, tagName: String) = when (lang) {
        AppLanguage.ENGLISH -> "New version $tagName available — Tap to update"
        AppLanguage.VIETNAMESE -> "Có bản mới $tagName — Chạm để cập nhật"
    }

    fun a11yDismissUpdateBanner(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Dismiss update notice"
        AppLanguage.VIETNAMESE -> "Ẩn thông báo cập nhật"
    }

    // --- Offline PC QR Pairing & Sync (v1.7.0) ---
    fun qrScanButton(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Scan PC Pairing QR"
        AppLanguage.VIETNAMESE -> "Quét QR ghép đôi PC"
    }

    fun qrScanButtonSubtitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Instant offline sync for Bluetooth & LAN — no IP typing"
        AppLanguage.VIETNAMESE -> "Đồng bộ nhanh Bluetooth & LAN ngoại tuyến — không cần nhập IP"
    }

    fun qrScannerTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Scan PocketHID PC QR"
        AppLanguage.VIETNAMESE -> "Quét mã QR ghép đôi PC"
    }

    fun qrScannerInstruction(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Point your camera at the QR code in PocketHID Desktop Companion on your PC."
        AppLanguage.VIETNAMESE -> "Hướng camera vào mã QR hiển thị trên PocketHID Desktop Companion ở máy tính."
    }

    fun qrClose(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Close QR scanner"
        AppLanguage.VIETNAMESE -> "Đóng máy quét QR"
    }

    fun qrCameraPermissionTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Camera Permission Required"
        AppLanguage.VIETNAMESE -> "Cần cấp quyền Camera"
    }

    fun qrCameraPermissionDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PocketHID uses your camera strictly offline on this device to decode your PC's pairing QR code. No frames are stored or uploaded."
        AppLanguage.VIETNAMESE -> "PocketHID chỉ dùng camera ngoại tuyến ngay trên máy để giải mã QR ghép đôi PC. Không lưu trữ hay tải ảnh lên mạng."
    }

    fun qrCameraPermissionRetry(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Allow Camera"
        AppLanguage.VIETNAMESE -> "Cấp quyền Camera"
    }

    fun qrCameraOpenSettings(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Open App Settings"
        AppLanguage.VIETNAMESE -> "Mở Cài đặt ứng dụng"
    }

    fun qrCameraInitError(lang: AppLanguage, reason: String) = when (lang) {
        AppLanguage.ENGLISH -> "Camera unavailable: $reason"
        AppLanguage.VIETNAMESE -> "Không thể mở camera: $reason"
    }

    fun qrInvalidBanner(lang: AppLanguage, reason: String) = when (lang) {
        AppLanguage.ENGLISH -> "Invalid PocketHID QR: $reason"
        AppLanguage.VIETNAMESE -> "Mã QR PocketHID không hợp lệ: $reason"
    }

    fun qrSyncedBtAndLan(lang: AppLanguage, pcName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Synced with $pcName (Bluetooth + LAN)"
        AppLanguage.VIETNAMESE -> "Đã đồng bộ với $pcName (Bluetooth + LAN)"
    }

    fun qrSyncedLanNeedBt(lang: AppLanguage, pcName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Synced LAN with $pcName! Pair Bluetooth to use without Wi-Fi."
        AppLanguage.VIETNAMESE -> "Đã đồng bộ LAN với $pcName! Ghép Bluetooth để dùng không cần Wi-Fi."
    }

    fun qrConnectingBtOnly(lang: AppLanguage, pcName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Connecting Bluetooth to $pcName..."
        AppLanguage.VIETNAMESE -> "Đang kết nối Bluetooth với $pcName..."
    }

    fun qrBtNotPairedYet(lang: AppLanguage, pcName: String) = when (lang) {
        AppLanguage.ENGLISH -> "Recognized $pcName QR. Pair Bluetooth in system settings first."
        AppLanguage.VIETNAMESE -> "Đã nhận QR của $pcName. Hãy ghép Bluetooth trong cài đặt hệ thống trước."
    }

    fun qrLanVerifyWarning(lang: AppLanguage, pcName: String, reason: String) = when (lang) {
        AppLanguage.ENGLISH -> "Saved LAN settings for $pcName, but PC unreachable: $reason"
        AppLanguage.VIETNAMESE -> "Đã lưu cấu hình LAN cho $pcName, nhưng chưa kết nối được PC: $reason"
    }

    // --- v2.0.0 Voice Finish/Cancel, Lock-Screen Notifications & Telemetry ---
    fun notifActionRecord(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Record"
        AppLanguage.VIETNAMESE -> "Ghi âm"
    }

    fun notifActionFinishCommit(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Finish & Send"
        AppLanguage.VIETNAMESE -> "Chốt & Xuất"
    }

    fun notifActionCancel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Cancel"
        AppLanguage.VIETNAMESE -> "Hủy"
    }

    fun notifVoiceListening(lang: AppLanguage, lockScreenStream: Boolean) = when (lang) {
        AppLanguage.ENGLISH -> if (lockScreenStream) "Lock-screen mic streaming to PC..." else "Listening for voice..."
        AppLanguage.VIETNAMESE -> if (lockScreenStream) "Đang thu âm khóa màn hình gửi PC..." else "Đang nghe giọng nói..."
    }

    fun notifVoiceProcessing(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Committing voice transcript..."
        AppLanguage.VIETNAMESE -> "Đang chốt và xuất văn bản..."
    }

    fun voiceBtnFinishCommit(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Finish & Send"
        AppLanguage.VIETNAMESE -> "Chốt & Xuất"
    }

    fun voiceBtnCancel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Cancel"
        AppLanguage.VIETNAMESE -> "Hủy"
    }

    fun settingsInlinePunctuationTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Spoken Punctuation & Line Breaks"
        AppLanguage.VIETNAMESE -> "Dấu câu & Xuống hàng bằng giọng nói"
    }

    fun settingsInlinePunctuationDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Convert spoken comma, period, question mark, and new line automatically"
        AppLanguage.VIETNAMESE -> "Tự chuyển 'phẩy', 'chấm', 'hỏi chấm', 'xuống hàng', 'đoạn mới' ngay trong câu"
    }

    fun settingsLockScreenSectionTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Lock-Screen & Background Mic"
        AppLanguage.VIETNAMESE -> "Chế độ Khóa Màn Hình & Chạy Ngầm"
    }

    fun settingsLockScreenShowToggleTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Show PocketHID on Lock Screen"
        AppLanguage.VIETNAMESE -> "Hiện PocketHID trên màn hình khóa"
    }

    fun settingsLockScreenShowToggleDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Keep quick voice buttons accessible without unlocking"
        AppLanguage.VIETNAMESE -> "Cho phép mở nhanh nút ghi âm ngay trên màn hình khóa"
    }

    fun settingsPermMicLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Microphone Permission"
        AppLanguage.VIETNAMESE -> "Quyền Micro (Thu âm nền)"
    }

    fun settingsPermBatteryLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Unrestricted Battery (No Doze Kill)"
        AppLanguage.VIETNAMESE -> "Tắt tối ưu pin (Không bị tắt ngầm)"
    }

    fun settingsPermNotifLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Lock-Screen Notification Controls"
        AppLanguage.VIETNAMESE -> "Thông báo điều khiển màn hình khóa"
    }

    fun settingsPermReady(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Ready"
        AppLanguage.VIETNAMESE -> "Đã bật"
    }

    fun settingsPermGrantBtn(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Grant"
        AppLanguage.VIETNAMESE -> "Cấp ngay"
    }

    fun settingsHyperOsTip(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Xiaomi / OEM tip: Enable Autostart & 'No restrictions' in Battery Saver so Bluetooth Mic stays alive when locked."
        AppLanguage.VIETNAMESE -> "Mẹo Xiaomi / HyperOS: Bật Tự khởi chạy (Autostart) & chọn 'Không hạn chế' pin để Mic Bluetooth luôn chạy mượt khi khóa màn hình."
    }

    fun settingsStatsSectionTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "RAM, Battery & Productivity ROI"
        AppLanguage.VIETNAMESE -> "Thống Kê RAM, Pin & Giá Trị Sử Dụng"
    }

    fun settingsStatsPhoneLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "PHONE (LIVE)"
        AppLanguage.VIETNAMESE -> "ĐIỆN THOẠI (TRỰC TIẾP)"
    }

    fun settingsStatsLaptopLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "LAPTOP / PC (CONNECTED)"
        AppLanguage.VIETNAMESE -> "LAPTOP / PC (ĐÃ KẾT NỐI)"
    }

    fun settingsStatsResetBtn(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Reset Usage Stats"
        AppLanguage.VIETNAMESE -> "Đặt lại thống kê sử dụng"
    }

    // --- v2.1.0 AI Control / Agent Mode ---
    fun oneHandAgentButton(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Agent"
        AppLanguage.VIETNAMESE -> "Lệnh AI"
    }

    fun voiceBtnRunAgent(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Run Command"
        AppLanguage.VIETNAMESE -> "Chạy lệnh"
    }

    fun notifActionAgent(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Agent"
        AppLanguage.VIETNAMESE -> "Lệnh"
    }

    fun notifAgentListening(lang: AppLanguage, lockScreenStream: Boolean) = when (lang) {
        AppLanguage.ENGLISH -> if (lockScreenStream) "Streaming Agent command (locked)..." else "Listening for Agent command..."
        AppLanguage.VIETNAMESE -> if (lockScreenStream) "Đang thu lệnh Agent (khóa màn hình)..." else "Đang nghe lệnh Agent..."
    }

    fun agentCommandSent(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Sent command to PC Agent"
        AppLanguage.VIETNAMESE -> "Đã gửi lệnh tới Agent PC"
    }

    fun agentHidExecuted(lang: AppLanguage, summary: String) = when (lang) {
        AppLanguage.ENGLISH -> "Pressed $summary"
        AppLanguage.VIETNAMESE -> "Đã bấm $summary"
    }

    fun agentUnmatched(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Command not recognized"
        AppLanguage.VIETNAMESE -> "Chưa nhận diện được lệnh"
    }

    // --- v2.2.0 Voice Silence Timeout & Continuous Dictation ---
    fun settingsVoiceSilenceTimeoutTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Auto-Finish Pause Timeout"
        AppLanguage.VIETNAMESE -> "Thời gian chờ chốt câu (Im lặng)"
    }

    fun settingsVoiceSilenceTimeoutDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Commits your spoken clause immediately after this pause without waiting for Google STT"
        AppLanguage.VIETNAMESE -> "Tự chốt và xuất câu ngay khi bạn ngừng nói đủ thời gian này, không đợi Google STT bị trễ"
    }

    fun settingsVoiceSilenceFast(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Fast"
        AppLanguage.VIETNAMESE -> "Nhanh"
    }

    fun settingsVoiceSilenceStandard(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Standard"
        AppLanguage.VIETNAMESE -> "Chuẩn"
    }

    fun settingsVoiceSilenceLong(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Long"
        AppLanguage.VIETNAMESE -> "Câu dài"
    }

    fun settingsVoiceSilenceManual(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Manual"
        AppLanguage.VIETNAMESE -> "Thủ công"
    }

    fun settingsVoiceSilenceManualSub(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Never auto"
        AppLanguage.VIETNAMESE -> "Không tự dừng"
    }

    fun settingsVoiceSilenceManualHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Manual mode: never auto-stops — tap Finish or Cancel when you are done"
        AppLanguage.VIETNAMESE -> "Chế độ thủ công: không bao giờ tự dừng — chỉ dừng khi bạn bấm Chốt hoặc Hủy"
    }

    // --- v2.4.0 Personal Glossary & Domain Context Sync ---
    fun settingsGlossaryCardTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Personal Glossary & Context"
        AppLanguage.VIETNAMESE -> "Từ điển & Ngữ cảnh cá nhân"
    }

    fun settingsGlossarySummary(lang: AppLanguage, keywordCount: Int, aliasCount: Int) = when (lang) {
        AppLanguage.ENGLISH -> "$keywordCount keywords • $aliasCount aliases"
        AppLanguage.VIETNAMESE -> "$keywordCount từ khóa • $aliasCount từ sửa"
    }

    fun settingsGlossaryEnableTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Instant phonetic fix (0 ms)"
        AppLanguage.VIETNAMESE -> "Tự sửa từ nghe nhầm 0 ms"
    }

    fun settingsGlossaryEnableDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Replaces misheard words using your personal alias list before typing"
        AppLanguage.VIETNAMESE -> "Tự thay từ nghe nhầm theo bảng từ điển cá nhân trước khi gõ"
    }

    fun settingsDomainContextEnableTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Window & 3-sentence context"
        AppLanguage.VIETNAMESE -> "Nhớ ngữ cảnh cửa sổ & 3 câu"
    }

    fun settingsDomainContextEnableDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Shares recent sentences and active app topic with Desktop STT"
        AppLanguage.VIETNAMESE -> "Giữ chủ đề ứng dụng đang mở và 3 câu gần nhất cho STT trên PC"
    }

    fun settingsGlossaryKeywordsLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Keywords (comma-separated, max 80)"
        AppLanguage.VIETNAMESE -> "Từ khóa chuyên ngành (cách dấu phẩy, tối đa 80)"
    }

    fun settingsGlossaryKeywordsPlaceholder(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Tiny LLM, Context Window, PSCAD, TRV"
        AppLanguage.VIETNAMESE -> "Tiny LLM, Context Window, PSCAD, TRV"
    }

    fun settingsGlossaryAliasesLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Aliases (wrong = right, one per line, max 150)"
        AppLanguage.VIETNAMESE -> "Từ sửa nhanh (nghe nhầm = từ đúng, mỗi dòng 1 cặp, tối đa 150)"
    }

    fun settingsGlossaryAliasesPlaceholder(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "concert = context\ntia libya = Tiny LLM"
        AppLanguage.VIETNAMESE -> "concert = context\ntia libya = Tiny LLM"
    }

    fun settingsGlossarySyncHint(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "2-way auto-sync over BT/LAN with every PC (Last-Write-Wins)"
        AppLanguage.VIETNAMESE -> "Tự đồng bộ 2 chiều BT/LAN với mọi PC (Bản mới hơn thắng)"
    }

    fun settingsGlossaryLastUpdated(lang: AppLanguage, formattedTime: String) = when (lang) {
        AppLanguage.ENGLISH -> "Last updated: $formattedTime"
        AppLanguage.VIETNAMESE -> "Cập nhật gần nhất: $formattedTime"
    }

    fun settingsVoiceContinuousTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Continuous Dictation (Auto-Commit)"
        AppLanguage.VIETNAMESE -> "Nói liên tục (Tự chốt từng vế câu)"
    }

    fun settingsVoiceContinuousDesc(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Auto-commits each clause as you pause and keeps listening seamlessly until you stop"
        AppLanguage.VIETNAMESE -> "Tự chốt từng vế câu khi ngắt nhịp và tiếp tục nghe liền mạch cho tới khi bạn dừng"
    }

    // --- v2.3.0 Streamlined 3-Tab Settings UI ---
    fun settingsSaveShort(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Save"
        AppLanguage.VIETNAMESE -> "Lưu"
    }

    fun settingsSavedToast(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Settings saved!"
        AppLanguage.VIETNAMESE -> "Đã lưu cài đặt!"
    }

    fun settingsResetToast(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Reset to default settings."
        AppLanguage.VIETNAMESE -> "Đã khôi phục cài đặt mặc định."
    }

    fun settingsMinModesToast(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "At least 3 modes must be visible!"
        AppLanguage.VIETNAMESE -> "Cần ít nhất 3 chế độ!"
    }

    fun settingsTabEssentials(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Essentials"
        AppLanguage.VIETNAMESE -> "Cơ bản"
    }

    fun settingsTabControls(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Controls"
        AppLanguage.VIETNAMESE -> "Điều khiển"
    }

    fun settingsTabSystem(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "System"
        AppLanguage.VIETNAMESE -> "Hệ thống"
    }

    fun settingsLanguageCardTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Language & Speech"
        AppLanguage.VIETNAMESE -> "Ngôn ngữ & Giọng nói"
    }

    fun settingsAppLanguageLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "App Language"
        AppLanguage.VIETNAMESE -> "Ngôn ngữ ứng dụng"
    }

    fun settingsVoiceLanguageLabel(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Voice Recognition"
        AppLanguage.VIETNAMESE -> "Ngôn ngữ giọng nói"
    }

    fun settingsVoiceDictationTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Voice Dictation"
        AppLanguage.VIETNAMESE -> "Nhập liệu Giọng nói"
    }

    fun settingsPermSummaryTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Background Permissions"
        AppLanguage.VIETNAMESE -> "Quyền chạy ngầm"
    }

    fun settingsPermSummaryReady(lang: AppLanguage, granted: Int, total: Int) = when (lang) {
        AppLanguage.ENGLISH -> "$granted/$total Ready"
        AppLanguage.VIETNAMESE -> "$granted/$total Đã bật"
    }

    fun settingsPermSummaryAction(lang: AppLanguage, granted: Int, total: Int) = when (lang) {
        AppLanguage.ENGLISH -> "$granted/$total • Tap to grant"
        AppLanguage.VIETNAMESE -> "$granted/$total • Cần cấp quyền"
    }

    fun settingsManualConfigTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Manual Configuration"
        AppLanguage.VIETNAMESE -> "Cấu hình thủ công"
    }

    fun settingsManualConfigEmpty(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Host IP, port & pairing token"
        AppLanguage.VIETNAMESE -> "Nhập IP máy tính, cổng & mã ghép nối"
    }

    fun settingsSectionMouseTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Mouse & Trackpad"
        AppLanguage.VIETNAMESE -> "Chuột & Trackpad"
    }

    fun settingsSectionKeyboardTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Keyboard & Audio"
        AppLanguage.VIETNAMESE -> "Bàn phím & Âm thanh"
    }

    fun settingsSectionOneHandTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "One-Hand Control"
        AppLanguage.VIETNAMESE -> "Điều khiển 1-Tay"
    }

    fun settingsSectionGamepadTitle(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Gamepad Controller"
        AppLanguage.VIETNAMESE -> "Tay cầm Gamepad"
    }

    fun a11yBack(lang: AppLanguage) = when (lang) {
        AppLanguage.ENGLISH -> "Back"
        AppLanguage.VIETNAMESE -> "Quay lại"
    }

    fun a11ySelectSettingsTab(lang: AppLanguage, tabLabel: String) = when (lang) {
        AppLanguage.ENGLISH -> "Open $tabLabel settings tab"
        AppLanguage.VIETNAMESE -> "Mở mục cài đặt $tabLabel"
    }

    fun a11yToggleSection(lang: AppLanguage, sectionTitle: String, expanded: Boolean) = when (lang) {
        AppLanguage.ENGLISH -> if (expanded) "Collapse $sectionTitle" else "Expand $sectionTitle"
        AppLanguage.VIETNAMESE -> if (expanded) "Thu gọn $sectionTitle" else "Mở rộng $sectionTitle"
    }
}
