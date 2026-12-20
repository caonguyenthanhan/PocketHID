# Contextual Homophone AI — Định hướng Tiny AI cho PocketHID

Chuyển trọng tâm Tiny AI từ **viết lại cả câu (`polish`)** sang **phân biệt từ đồng âm, gần âm theo ngữ cảnh** (constrained candidate selection).

## 1. Vì sao đổi hướng?
Thực đo trên máy người dùng (`desktop.log`, 2026-12-20):
- `Qwen2.5-1.5B-Instruct-ct2-int8` chế độ `polish` mất **`10–23 giây/câu`**, tự rút gọn/cắt nội dung (`523 → 306` ký tự), và từng in ngược `Context Window` (`Ứng dụng: ... | Từ khóa chuyên ngành: ...`).
- Vấn đề thực tế là **chọn đúng từ theo ngữ cảnh** chứ không phải nhờ LLM viết lại văn phong.

## 2. Tập ví dụ chuẩn (seed benchmark)

| STT nhận được | Ngữ cảnh | Kết quả mong muốn |
|---|---|---|
| `ai ai` | Công nghệ, mô hình ngôn ngữ | `AI` |
| `ai ai` | Ai ai cũng biết | Giữ nguyên |
| `áp` | Lập trình, cài đặt phần mềm | `app` |
| `áp` | Điện áp, sụt áp, quá áp | Giữ nguyên |
| `ét táp` | Phân tích hệ thống điện | `ETAP` |
| `chắc list` | Quản lý công việc | `Checklist` |
| `mang đi chờ` | AI Master, phân công công việc | `Manager` |
| `sếp inter` | Chế độ Agent, thao tác bàn phím | `Shift + Enter` |
| `sếp` | Trao đổi công việc với cấp trên | Giữ nguyên |
| `ship enter` | Chế độ Agent, khung chat | `Shift + Enter` |

## 3. Kiến trúc 3 tầng

```mermaid
flowchart TD
    A[Giọng nói] --> B[STT nguyên bản]
    B --> C[Phát hiện từ nghi ngờ]
    C --> D[Đánh giá ngữ cảnh]
    E[Từ điển cá nhân] --> D
    F[Ứng dụng đang mở] --> D
    G[Các câu trước] --> D
    H[Thuật ngữ chuyên ngành] --> D
    D --> I{Đủ tin cậy?}
    I -->|Có| J[Chỉ thay từ sai]
    I -->|Không| K[Giữ nguyên]
    J --> L[Văn bản đầu ra]
    K --> L
```

- **Câu không chứa từ nghi ngờ:** bỏ qua AI hoàn toàn (không độ trễ cộng thêm, không rủi ro sửa sai).
- **Câu có từ nghi ngờ:** cho Tiny AI **chọn giữa các ứng viên (`A`/`B`/giữ nguyên)** bằng log-probability hoặc 1-token output — không sinh lại cả đoạn văn.
- **Không đủ tin cậy:** mặc định giữ nguyên để kéo **tỷ lệ sửa sai (`false-correction rate`)** xuống thấp nhất.

## 4. Lộ trình phiên bản
- **`v3.1.3`** — Ổn định Live-Type (`no-duplicate` / `window_switched`), chặn đủ nhãn rò rỉ ngữ cảnh (`mạch câu trước:`, `ngữ cảnh hiện tại:`), nút `Copy` dùng `latest_transcript`, `ship enter → Shift+Enter` (đã xong mã nguồn tại `275c9ad`, chờ đóng gói).
- **`v3.2.0`** — Ghi log đối chiếu 4 chặng (`STT raw → sau từ điển → sau AI → người dùng sửa`) và xây bộ kiểm thử theo ngữ cảnh (kèm benchmark `off / 0.5B / 1.5B`).
- **`v3.3.0`** — Bộ giải nghĩa đồng âm / gần âm theo ngữ cảnh (chọn ứng viên, ngưỡng tin cậy bảo thủ).
- **`v3.4.0`** — Cá nhân hóa theo thói quen phát âm và lĩnh vực làm việc của từng người dùng.

## 5. Yêu cầu bảo vệ bắt buộc (bổ sung từ Manager Review)
- **Phân biệt nhiều nghĩa trong cùng một câu:** ví dụ `"Mở app tính toán sụt áp"` → giữ nguyên `app` và `sụt áp` đúng theo vị trí từng từ.
- **Bảo vệ số liệu, đơn vị và mã thiết bị:** tuyệt đối không tự sửa `110 kV`, `50 Hz`, `87T`, `IEC 60909`, số hiệu thiết bị/tiêu chuẩn.
- **Tách biệt Dictation và Agent:** đọc hướng dẫn `"nhấn Shift Enter"` trong chế độ Dictation không được thực thi phím tắt.
- **Cho phép sửa sai và hoàn tác:** luôn lưu câu STT ban đầu để người dùng khôi phục chỉ với 1 thao tác.

## 6. KPI nghiệm thu đề xuất cho `v3.2.0` (Shadow Mode)

> **Nguyên tắc sản phẩm:** *PocketHID được phép bỏ sót một từ nghe nhầm, nhưng không được tự ý thay đổi ý định của người dùng.*

| Chỉ số | Mục tiêu ban đầu |
|---|---|
| Sửa sai trên câu vốn đúng (*false-correction rate*) | `≤ 0,5%` |
| Sửa đúng trường hợp nghe nhầm | `≥ 85%` |
| Thay đổi ngoài cụm từ được phép | `0` |
| Thực thi nhầm lệnh trong bộ kiểm thử | `0` |
| Độ trễ bổ sung P95 | `≤ 500 ms` |
| Bộ kiểm thử độc lập | `≥ 1.000` câu |

- **`v3.2.0` chạy Shadow Mode:** AI chỉ dự đoán & ghi log đối chiếu, **chưa** can thiệp vào văn bản thực tế.
- **`v3.3.0`:** chỉ bật tự động sửa khi đạt đủ các ngưỡng KPI trên thực đo cục bộ.

## 7. Quyền riêng tư
- Xử lý cục bộ mặc định; chỉ lưu log đối chiếu local khi người dùng chủ động bật đánh giá, không gửi nội dung ra ngoài.
