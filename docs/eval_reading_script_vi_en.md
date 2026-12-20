# Bộ câu đọc mẫu thu âm STT (38 câu · ~4–5 phút)

Mục tiêu: so sánh công bằng `pho-whisper-small`, `faster-whisper-small`, và `faster-whisper-large-v3-turbo` trên **cùng một tập âm thanh** (lưu ngoài repo tại `~/.pockethid/eval_audio/`).

## Cách thu & benchmark ít thao tác nhất (1 lệnh duy nhất)
```powershell
powershell -ExecutionPolicy Bypass -File desktop-companion\scripts\run_stt_eval.ps1
```
- **Chế độ `auto-silence` mặc định:** chỉ bấm **`Enter` 1 lần** để bắt đầu cả phiên; mỗi câu tự nghe, tự dừng sau `1.6s` im lặng, lưu `16kHz mono .wav` ngoài repo tại `~/.pockethid/eval_audio/` và tự chuyển câu tiếp theo.
- Thu xong, script tự sinh `manifest.jsonl` và chạy benchmark cả 3 model offline (chốt RAM trống `>= 1.8 GB`), xuất `~/.pockethid/eval_audio/stt_bench_report.json`.
- Tùy chọn hữu ích: `-Manual` (tự bấm Enter mỗi câu), `-SkipRecord` (chỉ chạy lại benchmark), hoặc thu lại 1 câu bằng `record_eval_corpus.py --redo <id>`.

## Cách chạy benchmark 3 mô hình (offline 100%, có chốt an toàn RAM)
```powershell
& "$env:USERPROFILE\.pockethid\build_venv\Scripts\python.exe" desktop-companion\scripts\benchmark_stt_eval.py `
  --manifest "$env:USERPROFILE\.pockethid\eval_audio\manifest.jsonl" `
  --min-free-ram-mb 1800 `
  --out "$env:USERPROFILE\.pockethid\eval_audio\stt_bench_report.json"
```
*(Nếu `large-v3-turbo` bị bỏ qua vì RAM trống < 1.8 GB, đóng bớt tab trình duyệt rồi chạy lại riêng `--models mobiuslabsgmbh/faster-whisper-large-v3-turbo`.)*

## Nhóm câu đọc (từ `docs/eval_seed_context.json`)
- **Thuần Việt (`vi_01`–`vi_06`, 6 câu):** sinh hoạt, `chơi game`, `ai ai`, `xuống hàng ở kho`, `sếp`, `lốc máy`.
- **Việt–Anh (`vien_01`–`vien_06`, 6 câu):** `README`, `repo`, `summary`, `Tiny AI`, `Context Window`, `Live Caption`, `AI`, `clip`, `AI Manager`, `I like option B`.
- **Kỹ thuật điện (`elec_01`–`elec_05`, 5 câu):** `mất áp`, `sụt áp`, `220kV`, `14h`, `50Hz`, `ETAP`, `PSCAD`, `TRV`, `40kA`, `500kV`, `0.9 pu`, `kém áp`.
- **Lập trình (`dev_01`–`dev_05`, 5 câu):** `pytest`, `API`, `APK`, `Android`, `Bluetooth`, `app`, `3000 ms`, `LAN`, `ghim`, `taskbar`, `RAM`, `1.5 GB`, `1.5B`.
- **Đồng âm / gần âm (`hom_01`–`hom_05`, 5 câu):** `checklist`, `nút Lưu / chưa được lưu`, `độ chính xác`, `Agent`, `clip 1080p 60`.
- **Phủ định (`neg_01`–`neg_04`, 4 câu):** `Đừng gửi... chưa kiểm tra`, `đừng xuống hàng`, `không dấu phẩy`, `không nói xuống dòng`.
- **Agent & chống bắn nhầm (`ag_01`–`ag_07`, 7 câu):** `Shift Enter`, `ship enter`, `Sếp`, câu kể có `sếp`, `đừng đóng tab`, chuỗi 6 bước, `chọn tất cả rồi đừng xóa`.
