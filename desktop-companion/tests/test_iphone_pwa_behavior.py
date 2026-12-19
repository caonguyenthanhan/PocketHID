"""Behavioral & state-transition regression tests for iPhone Safari PWA (`iphone_pwa.py`).

Executes the real inline `<script>` extracted from ``render_iphone_pwa_html()``
inside Node.js with mocked DOM + fetch + fake timers covering:
1. Draft preserved on network failure, send disabled while disconnected, zero extra fetches.
2. Double-click while in flight sends exactly 1 request; draft cleared ONLY on 2xx.
3. Agent mode respects exact selected pause delay (1.5s, 3.0s, 5.0s); manual (0) schedules none.
4. P1-01: Changing pauseSelect during countdown cancels old timer and arms the new delay.
5. P1-02: Switching from Dictation -> Agent after HTTP 500 keeps Retry bound to `/inject/text`.
6. P1-03a: Typing sentence B while A is slow keeps B after A succeeds AND re-arms B's auto-send timer.
7. P1-03b: Typing sentence B while A returns HTTP 500 does NOT auto-send A+B; Retry sends ONLY A
   and preserves B in the textarea once A succeeds.
8. P2-01: Clear/Cancel button is disabled while in flight and never emits "Đã hủy" / wipes draft.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from pockethid_desktop.iphone_pwa import render_iphone_pwa_html


def _extract_inline_script() -> str:
    html_text = render_iphone_pwa_html(pc_name="DEMO-PC", version="3.0.0").decode("utf-8")
    match = re.search(r"<script>([\s\S]*?)</script>", html_text)
    assert match is not None, "Could not find inline <script> in iPhone PWA HTML"
    return match.group(1)


_HARNESS_JS = r"""
const fs = require('fs');
const vm = require('vm');
const scriptSrc = fs.readFileSync(process.argv[2], 'utf8');

function createHarness(initialPause = '0', hash = '#token=testtok1234567890') {
  const elements = new Map();
  const makeEl = (id) => ({
    id,
    value: '',
    textContent: '',
    placeholder: '',
    disabled: false,
    className: '',
    checked: false,
    dataset: { pc: 'DEMO-PC', version: '3.0.0' },
    _listeners: {},
    classList: {
      _set: new Set(),
      add(c) { this._set.add(c); },
      remove(c) { this._set.delete(c); },
      contains(c) { return this._set.has(c); },
    },
    attributes: {},
    setAttribute(k, v) { this.attributes[k] = v; },
    addEventListener(type, fn) {
      (this._listeners[type] = this._listeners[type] || []).push(fn);
    },
    dispatch(type, extra = {}) {
      const list = this._listeners[type] || [];
      return Promise.all(list.map((fn) => fn(Object.assign({ target: this, preventDefault() {} }, extra))));
    },
    querySelectorAll() { return []; },
    setPointerCapture() {},
  });
  const getEl = (id) => {
    if (!elements.has(id)) elements.set(id, makeEl(id));
    return elements.get(id);
  };

  let timerSeq = 1;
  const timers = new Map();
  const fetchCalls = [];
  let fetchImpl = async () => ({
    status: 200,
    ok: true,
    json: async () => ({ ok: true, action: 'text' }),
  });

  const store = new Map();
  if (initialPause !== null) store.set('pockethid_pause_ms', String(initialPause));

  const sandbox = {
    console, Date, Number, String, Boolean, Set, Map, Error, Promise, JSON,
    URLSearchParams, encodeURIComponent, decodeURIComponent,
    setTimeout(fn, delay) {
      const id = timerSeq++;
      timers.set(id, { id, fn, delay });
      return id;
    },
    clearTimeout(id) { timers.delete(id); },
    setInterval() { return 999999; },
    clearInterval() {},
    localStorage: {
      getItem(k) { return store.has(k) ? store.get(k) : null; },
      setItem(k, v) { store.set(k, String(v)); },
    },
    navigator: { standalone: false },
    window: {
      location: { hash, pathname: '/iphone', search: '' },
      history: { replaceState() {} },
      matchMedia() { return { matches: false }; },
      navigator: { standalone: false },
    },
    document: {
      getElementById: getEl,
      querySelectorAll() { return []; },
      addEventListener() {},
      hidden: false,
    },
    fetch(url, opts) {
      fetchCalls.push({ url, body: opts && opts.body ? JSON.parse(opts.body) : null });
      return fetchImpl(url, opts);
    },
  };
  sandbox.window.localStorage = sandbox.localStorage;
  sandbox.window.document = sandbox.document;
  vm.runInNewContext(scriptSrc, sandbox);

  return {
    getEl,
    timers,
    fetchCalls,
    setFetchImpl(fn) { fetchImpl = fn; },
    activeTimerDelays() { return Array.from(timers.values()).map((t) => t.delay); },
    async flushMicrotasks(rounds = 8) {
      for (let i = 0; i < rounds; i++) {
        await new Promise((r) => setImmediate(r));
      }
    },
  };
}

(async () => {
  const results = {};

  // 1. Draft preserved on network failure + send disabled when disconnected
  {
    const h = createHarness('0');
    await h.flushMicrotasks(12);
    h.setFetchImpl(async () => { throw new TypeError('Failed to fetch'); });
    h.getEl('voiceInput').value = 'Bản nháp quan trọng';
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(8);
    results.draftAfterFail = h.getEl('voiceInput').value;
    results.sendDisabledWhenDisconnected = h.getEl('sendNowBtn').disabled;
    results.badgeAfterFail = h.getEl('connLabel').textContent;
    const before = h.fetchCalls.length;
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(4);
    results.extraFetchWhileDisconnected = h.fetchCalls.length - before;
  }

  // 2. Duplicate sends blocked + P2-01 clearBtn disabled while in flight
  {
    const h = createHarness('0');
    await h.flushMicrotasks(12);
    let resolveReq;
    const before = h.fetchCalls.length;
    h.setFetchImpl(() => new Promise((resolve) => {
      resolveReq = () => resolve({
        status: 200, ok: true, json: async () => ({ ok: true, action: 'text' }),
      });
    }));
    h.getEl('voiceInput').value = 'Câu đang gửi';
    const p1 = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    results.disabledWhileInFlight = h.getEl('sendNowBtn').disabled;
    results.clearDisabledWhileInFlight = h.getEl('clearBtn').disabled;
    await h.getEl('clearBtn').dispatch('click');
    await h.flushMicrotasks(2);
    results.toastAfterBlockedClear = h.getEl('toast').textContent;
    results.draftAfterBlockedClear = h.getEl('voiceInput').value;
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    results.requestsSentForDoubleClick = h.fetchCalls.length - before;
    resolveReq();
    await p1;
    await h.flushMicrotasks(4);
    results.draftAfterSuccess = h.getEl('voiceInput').value;
    results.clearEnabledAfterSuccess = !h.getEl('clearBtn').disabled;
  }

  // 3. Agent respects exact pause delays & manual schedules 0 timers
  {
    results.agentDelays = {};
    for (const ms of [1500, 3000, 5000]) {
      const h = createHarness(String(ms));
      await h.flushMicrotasks(12);
      await h.getEl('modeAgentBtn').dispatch('click');
      h.timers.clear();
      h.getEl('voiceInput').value = 'mở windows v';
      await h.getEl('voiceInput').dispatch('input');
      const delays = h.activeTimerDelays();
      results.agentDelays[String(ms)] = delays[delays.length - 1];
    }
    const hm = createHarness('0');
    await hm.flushMicrotasks(12);
    await hm.getEl('modeAgentBtn').dispatch('click');
    hm.timers.clear();
    hm.getEl('voiceInput').value = 'chọn tất cả';
    await hm.getEl('voiceInput').dispatch('input');
    results.manualAgentActiveTimers = hm.activeTimerDelays().length;
  }

  // 4. P1-01: Changing pauseSelect during countdown cancels old timer & schedules new delay
  {
    const h = createHarness('1500');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    h.timers.clear();
    h.getEl('voiceInput').value = 'mở windows v';
    await h.getEl('voiceInput').dispatch('input');
    const oldTimers = h.activeTimerDelays();
    h.getEl('pauseSelect').value = '5000';
    await h.getEl('pauseSelect').dispatch('change');
    const newTimers = h.activeTimerDelays();
    results.p101OldTimers = oldTimers;
    results.p101NewTimers = newTimers;
  }

  // 5. P1-02: Dictation HTTP 500 -> switch to Agent tab -> Retry MUST call /inject/text!
  {
    const h = createHarness('0');
    await h.flushMicrotasks(12);
    h.setFetchImpl(async () => ({
      status: 500, ok: false, json: async () => ({ ok: false, error: 'boom' }),
    }));
    h.getEl('voiceInput').value = 'xóa 2 từ';
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(6);
    await h.getEl('modeAgentBtn').dispatch('click');
    results.p102RetryLabelOnAgentTab = h.getEl('sendNowLabel').textContent;

    const beforeRetry = h.fetchCalls.length;
    h.setFetchImpl(async () => ({
      status: 200, ok: true, json: async () => ({ ok: true, action: 'text' }),
    }));
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(6);
    const retryCall = h.fetchCalls[beforeRetry];
    results.p102RetryUrl = retryCall ? retryCall.url : null;
  }

  // 6. P1-03a: Slow A succeeds while B is typed -> B preserved & auto-send timer re-armed
  {
    const h = createHarness('1500');
    await h.flushMicrotasks(12);
    let resolveA;
    h.setFetchImpl(() => new Promise((resolve) => {
      resolveA = () => resolve({
        status: 200, ok: true, json: async () => ({ ok: true, action: 'text' }),
      });
    }));
    h.getEl('voiceInput').value = 'Câu A';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    h.timers.clear();
    h.getEl('voiceInput').value = 'Câu A Câu B';
    await h.getEl('voiceInput').dispatch('input');
    resolveA();
    await pA;
    await h.flushMicrotasks(4);
    results.p103aRemaining = h.getEl('voiceInput').value;
    results.p103aRearmedTimers = h.activeTimerDelays();
  }

  // 7. P1-03b: Slow A fails (500) while B is typed -> NO auto-send, Retry sends ONLY A, keeps B
  {
    const h = createHarness('1500');
    await h.flushMicrotasks(12);
    let failA;
    h.setFetchImpl(() => new Promise((resolve) => {
      failA = () => resolve({
        status: 500, ok: false, json: async () => ({ ok: false, error: 'err' }),
      });
    }));
    h.getEl('voiceInput').value = 'Câu A';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    h.getEl('voiceInput').value = 'Câu A Câu B';
    await h.getEl('voiceInput').dispatch('input');
    failA();
    await pA;
    await h.flushMicrotasks(4);
    results.p103bTimersAfter500 = h.activeTimerDelays().filter((d) => d === 1500).length;

    const retryIdx = h.fetchCalls.length;
    h.setFetchImpl(async () => ({
      status: 200, ok: true, json: async () => ({ ok: true, action: 'text' }),
    }));
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(4);
    results.p103bRetryText = h.fetchCalls[retryIdx] && h.fetchCalls[retryIdx].body
      ? h.fetchCalls[retryIdx].body.text
      : null;
    results.p103bRemainingAfterRetry = h.getEl('voiceInput').value;
  }

  // 8. Review b15858e P1-01: Send A (dictation) -> type B -> A 500 -> switch to Agent -> Retry A
  //    A sends to /inject/text, AND B MUST NOT get auto-sent as an Agent command!
  {
    const h = createHarness('1500');
    await h.flushMicrotasks(12);
    let failA;
    h.setFetchImpl(() => new Promise((resolve) => {
      failA = () => resolve({
        status: 500, ok: false, json: async () => ({ ok: false, error: 'err' }),
      });
    }));
    h.getEl('voiceInput').value = 'Câu A';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    h.getEl('voiceInput').value = 'Câu A Câu B';
    await h.getEl('voiceInput').dispatch('input');
    failA();
    await pA;
    await h.flushMicrotasks(4);
    await h.getEl('modeAgentBtn').dispatch('click');
    const retryIdx = h.fetchCalls.length;
    h.setFetchImpl(async () => ({
      status: 200, ok: true, json: async () => ({ ok: true, action: 'text' }),
    }));
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(4);
    results.b15858eP101RetryUrl = h.fetchCalls[retryIdx] ? h.fetchCalls[retryIdx].url : null;
    results.b15858eP101RemainingB = h.getEl('voiceInput').value;
    results.b15858eP101AutoTimersForB = h.activeTimerDelays().filter((d) => d === 1500).length;
  }

  // 9. Review b15858e P1-02: Send command A -> delete with keyboard while in flight -> A 500 -> Retry
  //    Input is empty so Retry MUST NOT resurrect and execute stale command A!
  {
    const h = createHarness('0');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    let failA;
    h.setFetchImpl(() => new Promise((resolve) => {
      failA = () => resolve({
        status: 500, ok: false, json: async () => ({ ok: false, error: 'err' }),
      });
    }));
    h.getEl('voiceInput').value = 'đóng cửa sổ';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    h.getEl('voiceInput').value = '';
    await h.getEl('voiceInput').dispatch('input');
    failA();
    await pA;
    await h.flushMicrotasks(4);
    const beforeRetry = h.fetchCalls.length;
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(4);
    results.b15858eP102ExtraFetchOnEmptyRetry = h.fetchCalls.length - beforeRetry;
    results.b15858eP102RetryBtnLabel = h.getEl('sendNowLabel').textContent;
  }

  // 10. Review 3b95c64 P1 (HTTP 200): Send "xuống hàng" -> clear -> type "xuống hàng không gửi"
  //     Because draft was cleared & replaced, HTTP 200 MUST NOT truncate the new draft!
  {
    const h = createHarness('0');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    let resolveA;
    h.setFetchImpl(() => new Promise((resolve) => {
      resolveA = () => resolve({
        status: 200, ok: true, json: async () => ({ ok: true, action: 'agent_executed', summary: 'Enter' }),
      });
    }));
    h.getEl('voiceInput').value = 'xuống hàng';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    h.getEl('voiceInput').value = '';
    await h.getEl('voiceInput').dispatch('input');
    h.getEl('voiceInput').value = 'xuống hàng không gửi';
    await h.getEl('voiceInput').dispatch('input');
    resolveA();
    await pA;
    await h.flushMicrotasks(4);
    results.draftIdentity200Text = h.getEl('voiceInput').value;
  }

  // 11. Review 3b95c64 P1 (HTTP 500): Send "xuống hàng" -> clear -> type "xuống hàng không gửi" -> 500 -> Retry
  //     Retry/Send MUST send "xuống hàng không gửi", NEVER stale "xuống hàng"!
  {
    const h = createHarness('0');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    let failA;
    h.setFetchImpl(() => new Promise((resolve) => {
      failA = () => resolve({
        status: 500, ok: false, json: async () => ({ ok: false, error: 'boom' }),
      });
    }));
    h.getEl('voiceInput').value = 'xuống hàng';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    h.getEl('voiceInput').value = '';
    await h.getEl('voiceInput').dispatch('input');
    h.getEl('voiceInput').value = 'xuống hàng không gửi';
    await h.getEl('voiceInput').dispatch('input');
    failA();
    await pA;
    await h.flushMicrotasks(4);
    const retryIdx = h.fetchCalls.length;
    h.setFetchImpl(async () => ({
      status: 200, ok: true, json: async () => ({ ok: true, action: 'agent_executed', summary: 'Shift+Enter' }),
    }));
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(4);
    results.draftIdentity500SentText = h.fetchCalls[retryIdx] && h.fetchCalls[retryIdx].body
      ? h.fetchCalls[retryIdx].body.text
      : null;
  }

  // 12. Review 4b0411e P1 (HTTP 200): Auto-send 1500ms -> send "xuống hàng" -> type "x" -> backspace "x"
  //     Deleting appended "x" does NOT touch the sent prefix -> HTTP 200 consumes "xuống hàng" cleanly, 0 dup timers!
  {
    const h = createHarness('1500');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    let resolveA;
    h.setFetchImpl(() => new Promise((resolve) => {
      resolveA = () => resolve({
        status: 200, ok: true, json: async () => ({ ok: true, action: 'agent_executed', summary: 'Enter' }),
      });
    }));
    const inp = h.getEl('voiceInput');
    inp.value = 'xuống hàng';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    inp.value = 'xuống hàngx';
    inp.selectionStart = 11;
    inp.selectionEnd = 11;
    await inp.dispatch('input');
    await inp.dispatch('beforeinput', { inputType: 'deleteContentBackward' });
    inp.value = 'xuống hàng';
    inp.selectionStart = 10;
    inp.selectionEnd = 10;
    await inp.dispatch('input');
    resolveA();
    await pA;
    await h.flushMicrotasks(4);
    results.review4b0411e200Remaining = inp.value;
    results.review4b0411e200AutoTimers = h.activeTimerDelays().filter((d) => d === 1500).length;
  }

  // 13. Review 4b0411e P1 (HTTP 500): Auto-send 1500ms -> send "xuống hàng" -> type "x" -> backspace "x" -> 500
  //     MUST NEVER auto-schedule retry after failure!
  {
    const h = createHarness('1500');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    let failA;
    h.setFetchImpl(() => new Promise((resolve) => {
      failA = () => resolve({
        status: 500, ok: false, json: async () => ({ ok: false, error: 'boom' }),
      });
    }));
    const inp = h.getEl('voiceInput');
    inp.value = 'xuống hàng';
    const pA = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    inp.value = 'xuống hàngx';
    inp.selectionStart = 11;
    inp.selectionEnd = 11;
    await inp.dispatch('input');
    await inp.dispatch('beforeinput', { inputType: 'deleteContentBackward' });
    inp.value = 'xuống hàng';
    inp.selectionStart = 10;
    inp.selectionEnd = 10;
    await inp.dispatch('input');
    failA();
    await pA;
    await h.flushMicrotasks(4);
    results.review4b0411e500AutoTimers = h.activeTimerDelays().filter((d) => d === 1500).length;
  }

  console.log(JSON.stringify(results));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def test_iphone_pwa_state_transitions(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    script_file = tmp_path / "pwa_inline.js"
    harness_file = tmp_path / "harness.js"
    script_file.write_text(_extract_inline_script(), encoding="utf-8")
    harness_file.write_text(_HARNESS_JS, encoding="utf-8")

    proc = subprocess.run(
        [node, str(harness_file), str(script_file)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"Node harness failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    data = json.loads(proc.stdout.strip().splitlines()[-1])

    # 1. Draft preserved on disconnect & send disabled
    assert data["draftAfterFail"] == "Bản nháp quan trọng"
    assert data["sendDisabledWhenDisconnected"] is True
    assert data["badgeAfterFail"] == "Mất kết nối"
    assert data["extraFetchWhileDisconnected"] == 0

    # 2. In-flight guard + P2-01 clearBtn disabled
    assert data["disabledWhileInFlight"] is True
    assert data["clearDisabledWhileInFlight"] is True
    assert data["toastAfterBlockedClear"] != "Đã xóa bản nháp"
    assert data["draftAfterBlockedClear"] == "Câu đang gửi"
    assert data["requestsSentForDoubleClick"] == 1
    assert data["draftAfterSuccess"] == ""
    assert data["clearEnabledAfterSuccess"] is True

    # 3. Exact pause delay respected in Agent mode
    assert data["agentDelays"] == {"1500": 1500, "3000": 3000, "5000": 5000}
    assert data["manualAgentActiveTimers"] == 0

    # 4. P1-01: changing pauseSelect cancels old timer & schedules new delay
    assert data["p101OldTimers"] == [1500]
    assert data["p101NewTimers"] == [5000]

    # 5. P1-02: switching to Agent after dictation 500 keeps Retry bound to /inject/text
    assert data["p102RetryLabelOnAgentTab"] == "Thử lại gửi văn bản"
    assert data["p102RetryUrl"] == "/inject/text"

    # 6. P1-03a: slow A succeeds while B is typed -> B kept & auto-send re-armed
    assert data["p103aRemaining"] == "Câu B"
    assert 1500 in data["p103aRearmedTimers"]

    # 7. P1-03b: slow A fails (500) while B is typed -> no auto-send, Retry sends ONLY A & keeps B
    assert data["p103bTimersAfter500"] == 0
    assert data["p103bRetryText"] == "Câu A"
    assert data["p103bRemainingAfterRetry"] == "Câu B"

    # 8. Review b15858e P1-01: Retry A after switching to Agent sends A to /inject/text, no Agent auto-send for B
    assert data["b15858eP101RetryUrl"] == "/inject/text"
    assert data["b15858eP101RemainingB"] == "Câu B"
    assert data["b15858eP101AutoTimersForB"] == 0

    # 9. Review b15858e P1-02: deleting text while in flight prevents stale Retry from executing command A
    assert data["b15858eP102ExtraFetchOnEmptyRetry"] == 0
    assert data["b15858eP102RetryBtnLabel"] == "Chạy lệnh"

    # 10. Review 3b95c64 P1 (HTTP 200): clearing & retyping same prefix keeps new draft intact
    assert data["draftIdentity200Text"] == "xuống hàng không gửi"

    # 11. Review 3b95c64 P1 (HTTP 500): clearing & retyping same prefix sends new draft, NOT stale command
    assert data["draftIdentity500SentText"] == "xuống hàng không gửi"

    # 12. Review 4b0411e P1 (HTTP 200): typing & deleting "x" after sent prefix never duplicates execution
    assert data["review4b0411e200Remaining"] == ""
    assert data["review4b0411e200AutoTimers"] == 0

    # 13. Review 4b0411e P1 (HTTP 500): failed request NEVER auto-schedules retry timer
    assert data["review4b0411e500AutoTimers"] == 0
