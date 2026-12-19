# PocketHID Desktop v3.0.0 — Local Service API Contract (`v1`)

Frozen contract between **Python Service** (`service_api.py`, bound strictly to `127.0.0.1:<ephemeral_port>`), **Tauri v2 Shell** (`shell/`), and **React 18 Web UI** (`web/`).

## 1. Startup Handshake & Auth
- Shell generates random hex token (`>= 32` chars / 128+ bits).
- Shell launches service with: `--service --port 0 --token <TOKEN> [--lan|--no-lan]`
- Service binds `127.0.0.1` port `0`, immediately prints to `stdout` and flushes:
  ```
  PORT=<port>
  ```
- Every `/api/*` request MUST include header: `X-PocketHID-Service-Token: <TOKEN>`.
- Missing/invalid token → HTTP `401 {"ok": false, "error": "unauthorized"}`.
- Timeout: Shell waits up to `30s` for `PORT=<n>`. On failure/timeout, shell records log path and exposes `{ port: null, token: "", version, error, log_dir, log_path }` to `web/`.

## 2. REST Endpoints (`/api/*`)

| Method | Path | Body | Response |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | — | `{ ok, version, service_pid, uptime_s }` |
| `GET` | `/api/state` | — | Full snapshot: `{ status, config, lan, pairing, stats, glossary, history, log_path, log_dir, audio_devices, models }` |
| `GET` | `/api/pairing?mode=android\|iphone` | — | `{ mode, pc_name, bt_mac, lan_ip, lan_port, lan_running, lan_token, uri, qr_png_base64, hint }` |
| `POST` | `/api/pairing/rotate-token` | — | Rotates LAN token, persists, restarts auth token on live LAN server; returns updated pairing payload |
| `POST` | `/api/lan` | `{ enabled: boolean }` | Starts/stops Wi-Fi LAN HTTP bridge; returns `{ ok, lan_running, lan_ip, lan_port }` |
| `POST` | `/api/action/toggle-record` | — | Toggles dictation recording |
| `POST` | `/api/action/toggle-agent` | — | Toggles AI Agent command recording |
| `POST` | `/api/action/cancel` | — | Cancels active recording (discards draft) |
| `POST` | `/api/action/switch-source` | — | Cycles quick mic source (`phone` ↔ `pc`) |
| `POST` | `/api/action/confirm-agent` | — | Confirms pending Yellow safety action |
| `POST` | `/api/action/dismiss-agent` | — | Dismisses pending Yellow safety action |
| `POST` | `/api/action/unload-ai` | — | Frees Tiny AI / STT RAM; returns `{ ok, stats }` |
| `POST` | `/api/settings` | Partial config fields (`mic_source`, `language`, `live_type_enabled`, `inline_voice_punctuation`, `append_trailing_space`, `whisper_model`, `audio_input_device`, `whisper_initial_prompt`, `tiny_ai_mode`, `tiny_ai_model`, `agent_ai_fallback`, `startup_enabled`) | Persists & returns `{ ok, config, startup_enabled }` |
| `GET` | `/api/audio-devices` | — | `{ ok, devices: string[] }` |
| `GET` | `/api/glossary` | — | Current glossary & domain context state (`glossary_enabled`, `domain_context_enabled`, `user_keywords`, `user_aliases`, `window_title`, `recent_sentences`, `updated_at`) |
| `POST` | `/api/glossary` | `{ glossary_enabled, domain_context_enabled, user_keywords, user_aliases }` | Saves, syncs live to connected phone, returns updated glossary state |
| `POST` | `/api/glossary/restore-defaults` | — | Returns `{ ok, user_keywords, user_aliases }` (does not overwrite until saved) |
| `GET` | `/api/history` | — | `{ ok, items: TranscriptEntry[] }` |
| `DELETE` | `/api/history` | — | Clears local history; returns `{ ok }` |
| `GET` | `/api/stats` | — | Returns `controller.get_usage_summary()` |
| `POST` | `/api/stats/export-csv` | — | Exports CSV to `~/.pockethid/pockethid_usage_stats.csv`; returns `{ ok, path }` |
| `POST` | `/api/stats/reset` | — | Resets usage stats; returns `{ ok, stats }` |
| `POST` | `/api/system/open-log` | — | Opens `desktop.log` in default Windows viewer; returns `{ ok }` |
| `POST` | `/api/system/open-log-dir` | — | Opens `~/.pockethid/` folder in Explorer; returns `{ ok }` |
| `GET` | `/api/events?from=<seq>` | — | Server-Sent Events (`text/event-stream`), numbered `id: <seq>` (`fetch()` readable stream with token header — never `EventSource`). Event types: `controller_event`, `audio_level`, `status_snapshot`, `heartbeat`. |

## 3. Phone ↔ Desktop `mic_busy` Protocol Addition
- Android sends `status` frame: `{"type":"status","state":"mic_busy","partial":"","error":"call_active"|"mic_muted"|"silenced_by_os"}` (and `audio_end(commit=false)` if Tier-2 stream was open).
- Desktop `bt_server.py` forwards `state="mic_busy"` to `controller.update_phone_status(state="mic_busy", error=reason)`.
- Controller aborts phone capture cleanly (without persisting a change to `config.mic_source`), emits `"📵 Mic ĐT đang bận cuộc gọi → Tự chuyển sang Mic PC"`, and immediately starts PC Mic capture in the same `capture_mode` (`dictation` / `agent`).
