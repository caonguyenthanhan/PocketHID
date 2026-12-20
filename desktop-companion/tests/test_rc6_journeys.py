"""RC6 end-to-end journey regressions (real PWA JS + real LAN loopback + selection-aware editor)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.iphone_pwa import render_iphone_pwa_html
from pockethid_desktop.lan_server import DesktopLanServer
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.voice_commands import VoiceCommand


class SelectionAwareEditor:
    def __init__(self, tok: list[int], initial_a: str = "") -> None:
        self.tok = tok
        self.buffers: dict[int, str] = {100: initial_a, 200: ""}
        self.selected_all: dict[int, bool] = {100: False, 200: False}
        self.clipboard = "CLIP"
        self.hotkeys: list[tuple[int, tuple[str, ...]]] = []

    def _replace_sel(self, w: int, text: str) -> None:
        if self.selected_all.get(w):
            self.buffers[w] = text
            self.selected_all[w] = False
        else:
            self.buffers[w] = self.buffers.get(w, "") + text

    def inject_text(self, text: str) -> None:
        self._replace_sel(self.tok[0], text)

    def replace_text(self, backspaces: int, text: str) -> None:
        w = self.tok[0]
        if self.selected_all.get(w):
            self.buffers[w] = ""
            self.selected_all[w] = False
        else:
            cur = self.buffers.get(w, "")
            self.buffers[w] = cur[:-backspaces] if 0 < backspaces <= len(cur) else ("" if backspaces > 0 else cur)
        self.buffers[w] = self.buffers[w] + text

    def execute_command(self, cmd: VoiceCommand) -> None:
        w = self.tok[0]
        if cmd == VoiceCommand.ENTER:
            self._replace_sel(w, "\n")
        elif cmd == VoiceCommand.BACKSPACE:
            if self.selected_all.get(w):
                self.buffers[w] = ""
                self.selected_all[w] = False
            else:
                self.buffers[w] = self.buffers.get(w, "")[:-1]

    def inject_hotkey(self, keys: tuple[str, ...] | list[str]) -> None:
        w = self.tok[0]
        norm = tuple(k.lower() for k in keys)
        self.hotkeys.append((w, norm))
        if norm == ("ctrl", "a"):
            self.selected_all[w] = True
        elif norm == ("ctrl", "v"):
            self._replace_sel(w, self.clipboard)


def _make_ctrl(
    base_config: DesktopConfig,
    tok: list[int],
    monkeypatch: pytest.MonkeyPatch,
    *,
    initial_a: str = "",
    live_type: bool = True,
    shell: bool = False,
) -> tuple[DesktopCompanionController, SelectionAwareEditor]:
    base_config.live_type_enabled = live_type
    base_config.audio_duck_mode = "keep"
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: shell)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: tok[0])
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: tuple(tok))
    inj = SelectionAwareEditor(tok, initial_a=initial_a)
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=inj,
    )
    ctrl.live_typer = InPlaceLiveTyper(get_focus_token=lambda: tuple(tok), max_backspaces=120)  # type: ignore[return-value]
    return ctrl, inj


def _run_pwa_node(tmp_path: Path, port: int, token: str, scenario: str) -> dict[str, Any]:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    html = render_iphone_pwa_html(pc_name="TEST-PC", version="3.1.3-rc.6").decode("utf-8")
    m = re.search(r"<script>([\s\S]*?)</script>", html)
    assert m is not None
    script_body = m.group(1)

    harness = r"""
const [port, token, scenario] = process.argv.slice(2);
const base = `http://127.0.0.1:${port}`;
const els = new Map();
const classes = new WeakMap();
function makeEl(id) {
  const el = {
    id, value: "", textContent: "", innerHTML: "", checked: false, disabled: false,
    className: "", dataset: { pc: "TEST-PC", version: "3.1.3-rc.6" },
    style: {}, selectionStart: 0, selectionEnd: 0,
    listeners: {}, attrs: {},
    classList: {
      add(c) { if (!classes.has(el)) classes.set(el, new Set()); classes.get(el).add(c); },
      remove(c) { if (classes.has(el)) classes.get(el).delete(c); },
      contains(c) { return classes.has(el) && classes.get(el).has(c); },
    },
    addEventListener(type, fn) { (el.listeners[type] ||= []).push(fn); },
    async click() { for (const fn of (el.listeners.click || [])) await fn({ currentTarget: el, preventDefault(){} }); },
    getAttribute(k) { return el.attrs[k] || ""; },
    setAttribute(k, v) { el.attrs[k] = v; },
    appendChild() {}, querySelectorAll() { return []; },
  };
  return el;
}
function getEl(id) { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); }
const macroBtn = makeEl("macroCloseBtn");
macroBtn.attrs["data-agent"] = "đóng cửa sổ";
global.window = {
  location: { hash: `#token=${token}`, search: "" },
  navigator: { standalone: true },
  matchMedia: () => ({ matches: false }),
  addEventListener() {},
};
global.history = { replaceState() {} };
global.localStorage = { _m: {}, getItem(k) { return this._m[k] || null; }, setItem(k, v) { this._m[k] = String(v); } };
const confirmLog = [];
const realFetch = global.fetch;
global.fetch = async (url, opts) => {
  const full = url.startsWith("/") ? base + url : url;
  const resp = await realFetch(full, opts);
  if (url === "/agent/confirm") {
    confirmLog.push({ status: resp.status, body: opts && opts.body ? JSON.parse(opts.body) : null });
  }
  return resp;
};
global.document = {
  getElementById: getEl,
  querySelectorAll(sel) { return sel === "[data-agent]" ? [macroBtn] : []; },
  addEventListener() {},
};
const toasts = [];
const origSetTimeout = global.setTimeout;
global.setTimeout = (fn, ms) => origSetTimeout(fn, Math.min(ms || 0, 50));
""" + script_body + r"""
(async () => {
  const toastEl = getEl("toast");
  let lastText = "";
  Object.defineProperty(toastEl, "textContent", {
    get() { return lastText; },
    set(v) { lastText = String(v); if (lastText) toasts.push(lastText); },
  });
  await new Promise((r) => origSetTimeout(r, 80));
  if (scenario === "confirm_manual") {
    await getEl("modeAgentBtn").click();
    getEl("voiceInput").value = "đóng cửa sổ";
    await getEl("sendNowBtn").click();
    await new Promise((r) => origSetTimeout(r, 30));
    await getEl("confirmYesBtn").click();
    await new Promise((r) => origSetTimeout(r, 30));
  } else if (scenario === "confirm_macro") {
    await macroBtn.click();
    await new Promise((r) => origSetTimeout(r, 30));
    await getEl("confirmYesBtn").click();
    await new Promise((r) => origSetTimeout(r, 30));
  } else if (scenario === "saved_fallback") {
    getEl("voiceInput").value = "Câu fallback";
    await getEl("sendNowBtn").click();
    await new Promise((r) => origSetTimeout(r, 30));
  } else if (scenario === "http_409_msg") {
    getEl("voiceInput").value = "Nháp PWA 409";
    await getEl("sendNowBtn").click();
    await new Promise((r) => origSetTimeout(r, 30));
  }
  console.log("RESULT_JSON:" + JSON.stringify({ toasts, draft: getEl("voiceInput").value, confirmLog }));
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
"""
    js_path = tmp_path / f"pwa_{scenario}.mjs"
    js_path.write_text(harness, encoding="utf-8")
    proc = subprocess.run(
        [node, str(js_path), str(port), token, scenario],
        capture_output=True, text=True, timeout=15, encoding="utf-8",
    )
    assert proc.returncode == 0, f"{proc.stderr}\n{proc.stdout}"
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT_JSON:"):
            return json.loads(line[len("RESULT_JSON:"):])
    raise AssertionError(f"Missing RESULT_JSON: {proc.stdout}")


def test_rc6_p0_05_pending_partial_blocks_interleaved_pwa_manual_send(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj = _make_ctrl(base_config, tok, monkeypatch, live_type=True)

    ctrl.update_phone_status("listening", partial_text="bản nháp", session_id="a1")
    ctrl.update_phone_status("idle", session_id="a1")
    r_pwa = ctrl.inject_remote_text("PWA", manual=True)
    assert r_pwa["ok"] is False
    assert r_pwa["action"] == "deferred_recording_active"
    assert r_pwa["kept_draft"] is True
    assert inj.buffers[100] == "bản nháp"

    r_fin = ctrl.inject_remote_text("bản chính", session_id="a1")
    assert r_fin["action"] == "text"
    assert inj.buffers[100] == "bản chính "

    r_pwa2 = ctrl.inject_remote_text("PWA", manual=True)
    assert r_pwa2["action"] == "text"
    assert inj.buffers[100] == "bản chính PWA "


def test_rc6_p0_05_ctrl_a_during_live_type_preserves_existing_text(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj = _make_ctrl(base_config, tok, monkeypatch, initial_a="Có sẵn. ", live_type=True)

    ctrl.update_phone_status("listening", partial_text="nháp", session_id="a2")
    r_ca = ctrl.execute_agent_utterance("control a", source="phone", manual=True)
    assert r_ca["ok"] is False
    assert r_ca["action"] == "deferred_recording_active"
    assert inj.hotkeys == []

    r_fin = ctrl.inject_remote_text("chốt", session_id="a2")
    assert r_fin["action"] == "text"
    assert inj.buffers[100] == "Có sẵn. chốt "


@pytest.mark.parametrize("mode", ["dictation", "agent"])
def test_rc6_p0_07_fast_sync_android_callback_during_desktop_start(
    mode: str,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj = _make_ctrl(base_config, tok, monkeypatch, live_type=(mode == "dictation"))
    sid = f"fast-{mode}"

    def _sync_cb(_cmd: str, _lang: str) -> bool:
        ctrl.update_phone_status(
            "listening",
            partial_text="nhanh" if mode == "dictation" else "",
            session_id=sid,
        )
        return True

    ctrl.register_phone("Fast", transport="bluetooth", send_command_fn=_sync_cb)
    start_res = ctrl.toggle_agent_recording() if mode == "agent" else ctrl.toggle_recording()
    assert start_res == "recording"

    if mode == "dictation":
        res = ctrl.inject_remote_text("nhanh xong", session_id=sid)
        assert res["action"] == "text"
        assert inj.buffers[100] == "nhanh xong "
    else:
        res = ctrl.execute_agent_utterance("control v", source="phone", session_id=sid)
        assert res["action"] == "agent_executed"
        assert inj.buffers[100] == "CLIP"
    assert ctrl.state == AppState.IDLE


def test_rc6_p1_p2_real_pwa_js_over_loopback_lan(
    tmp_path: Path, base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    lan_tok = "p" * 32

    ctrl, inj = _make_ctrl(base_config, tok, monkeypatch, live_type=False)
    with DesktopLanServer(host="127.0.0.1", port=0, token=lan_tok, target=ctrl) as lan:
        rm = _run_pwa_node(tmp_path, lan.port, lan_tok, "confirm_manual")
        cm = rm["confirmLog"][0]
        assert cm["status"] == 200 and cm["body"]["source"] == "phone" and cm["body"]["plan_id"]
        assert (100, ("alt", "f4")) in inj.hotkeys

        inj.hotkeys.clear()
        rq = _run_pwa_node(tmp_path, lan.port, lan_tok, "confirm_macro")
        cq = rq["confirmLog"][0]
        assert cq["status"] == 200 and cq["body"]["source"] == "phone" and cq["body"]["plan_id"]
        assert (100, ("alt", "f4")) in inj.hotkeys

    ctrl2, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=False, shell=True)
    with DesktopLanServer(host="127.0.0.1", port=0, token=lan_tok, target=ctrl2) as lan:
        rfb = _run_pwa_node(tmp_path, lan.port, lan_tok, "saved_fallback")
        assert any("Chưa chèn" in t for t in rfb["toasts"])
        assert not any("Đã gửi đến máy tính" in t for t in rfb["toasts"])

    ctrl3, inj3 = _make_ctrl(base_config, tok, monkeypatch, live_type=True)
    ctrl3.update_phone_status("listening", partial_text="Android đang thu", session_id="live-409")
    with DesktopLanServer(host="127.0.0.1", port=0, token=lan_tok, target=ctrl3) as lan:
        r409 = _run_pwa_node(tmp_path, lan.port, lan_tok, "http_409_msg")
        assert r409["draft"] == "Nháp PWA 409"
        assert any("Đang ghi âm trực tiếp" in t for t in r409["toasts"])
        assert inj3.buffers[100] == "Android đang thu"
