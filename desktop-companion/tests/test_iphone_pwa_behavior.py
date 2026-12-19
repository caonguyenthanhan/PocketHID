"""Behavioral regression tests for iPhone Safari PWA JavaScript (`iphone_pwa.py`).

Executes the real inline `<script>` extracted from ``render_iphone_pwa_html()``
inside Node.js with mocked DOM + fetch + fake timers to verify:
1. Draft text is NEVER cleared when sending fails or network disconnects.
2. Send button is disabled while disconnected and while a request is in flight
   (preventing duplicate sends).
3. Agent mode respects the user's exact selected auto-send delay (1.5s, 3.0s, 5.0s)
   instead of silently capping it to 1100ms.
4. Default mode is manual (`0`) and does NOT auto-send.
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

function createHarness(initialMode = 'dictation', initialPause = '0', hash = '#token=testtok1234567890') {
  const elements = new Map();
  const makeEl = (id) => {
    const el = {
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
      dispatch(type) {
        const list = this._listeners[type] || [];
        return Promise.all(list.map((fn) => fn({ target: this, preventDefault() {} })));
      },
      querySelectorAll() { return []; },
      setPointerCapture() {},
    };
    return el;
  };
  const getEl = (id) => {
    if (!elements.has(id)) elements.set(id, makeEl(id));
    return elements.get(id);
  };

  let timerSeq = 1;
  const timers = new Map();
  const scheduledDelays = [];
  const fetchCalls = [];
  let fetchImpl = async () => ({
    status: 200,
    ok: true,
    json: async () => ({ ok: true, action: 'text' }),
  });

  const store = new Map();
  if (initialPause !== null) store.set('pockethid_pause_ms', String(initialPause));

  const sandbox = {
    console,
    Date,
    Number,
    String,
    Boolean,
    Set,
    Map,
    Error,
    Promise,
    JSON,
    URLSearchParams,
    encodeURIComponent,
    decodeURIComponent,
    setTimeout(fn, delay) {
      const id = timerSeq++;
      timers.set(id, { fn, delay });
      scheduledDelays.push(delay);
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
      fetchCalls.push({ url, opts });
      return fetchImpl(url, opts);
    },
  };
  sandbox.window.localStorage = sandbox.localStorage;
  sandbox.window.document = sandbox.document;
  vm.runInNewContext(scriptSrc, sandbox);

  return {
    getEl,
    timers,
    scheduledDelays,
    fetchCalls,
    setFetchImpl(fn) { fetchImpl = fn; },
    async flushMicrotasks(rounds = 8) {
      for (let i = 0; i < rounds; i++) {
        await new Promise((r) => setImmediate(r));
      }
    },
    fireTimer(id) {
      const t = timers.get(id);
      if (!t) return null;
      timers.delete(id);
      return t.fn();
    },
  };
}

(async () => {
  const results = {};

  // 1. Draft preserved on network failure + send button disabled when disconnected
  {
    const h = createHarness('dictation', '0');
    await h.flushMicrotasks(12); // initial /health succeeds -> connected
    h.setFetchImpl(async () => { throw new TypeError('Failed to fetch'); });
    h.getEl('voiceInput').value = 'Bản nháp quan trọng';
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(8);
    results.draftAfterFail = h.getEl('voiceInput').value;
    results.sendDisabledWhenDisconnected = h.getEl('sendNowBtn').disabled;
    results.badgeAfterFail = h.getEl('connLabel').textContent;

    // Attempting to send again while disconnected must keep draft & NOT call fetch
    const callsBefore = h.fetchCalls.length;
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(4);
    results.extraFetchWhileDisconnected = h.fetchCalls.length - callsBefore;
    results.draftStillPreserved = h.getEl('voiceInput').value;
  }

  // 2. Duplicate sends blocked while request is in flight + draft cleared ONLY after success
  {
    const h = createHarness('dictation', '0');
    await h.flushMicrotasks(12);
    let resolveReq;
    const beforeCalls = h.fetchCalls.length;
    h.setFetchImpl(() => new Promise((resolve) => {
      resolveReq = () => resolve({
        status: 200,
        ok: true,
        json: async () => ({ ok: true, action: 'text' }),
      });
    }));
    h.getEl('voiceInput').value = 'Câu đang gửi';
    const p1 = h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(2);
    results.draftWhileInFlight = h.getEl('voiceInput').value;
    results.disabledWhileInFlight = h.getEl('sendNowBtn').disabled;
    await h.getEl('sendNowBtn').dispatch('click'); // duplicate click
    await h.flushMicrotasks(2);
    results.requestsSentForDoubleClick = h.fetchCalls.length - beforeCalls;
    resolveReq();
    await p1;
    await h.flushMicrotasks(4);
    results.draftAfterSuccess = h.getEl('voiceInput').value;
    results.enabledAfterSuccess = !h.getEl('sendNowBtn').disabled;
  }

  // 3. Agent mode respects exact selected pause delay (1500, 3000, 5000) and never caps to 1100
  {
    results.agentDelays = {};
    for (const ms of [1500, 3000, 5000]) {
      const h = createHarness('agent', String(ms));
      await h.flushMicrotasks(12);
      await h.getEl('modeAgentBtn').dispatch('click');
      h.scheduledDelays.length = 0;
      h.getEl('voiceInput').value = 'mở windows v';
      await h.getEl('voiceInput').dispatch('input');
      const lastDelay = h.scheduledDelays[h.scheduledDelays.length - 1];
      results.agentDelays[String(ms)] = lastDelay;
    }
  }

  // 4. Manual mode (0) does NOT schedule auto-send timer in Agent mode
  {
    const h = createHarness('agent', '0');
    await h.flushMicrotasks(12);
    await h.getEl('modeAgentBtn').dispatch('click');
    h.scheduledDelays.length = 0;
    h.getEl('voiceInput').value = 'chọn tất cả';
    await h.getEl('voiceInput').dispatch('input');
    results.manualAgentScheduledTimers = h.scheduledDelays.length;
  }

  // 5. Draft preserved on HTTP 500 (stays retryable with "Thử lại" button)
  {
    const h = createHarness('dictation', '0');
    await h.flushMicrotasks(12);
    h.setFetchImpl(async () => ({
      status: 500,
      ok: false,
      json: async () => ({ ok: false, error: 'server_error' }),
    }));
    h.getEl('voiceInput').value = 'Nội dung khi lỗi 500';
    await h.getEl('sendNowBtn').dispatch('click');
    await h.flushMicrotasks(8);
    results.draftAfter500 = h.getEl('voiceInput').value;
    results.retryLabelAfter500 = h.getEl('sendNowLabel').textContent;
    results.sendEnabledAfter500 = !h.getEl('sendNowBtn').disabled;
  }

  console.log(JSON.stringify(results));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def test_iphone_pwa_draft_safety_and_agent_timer(tmp_path: Path) -> None:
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
    assert data["draftStillPreserved"] == "Bản nháp quan trọng"

    # 2. In-flight guard & clear ONLY after 2xx
    assert data["draftWhileInFlight"] == "Câu đang gửi"
    assert data["disabledWhileInFlight"] is True
    assert data["requestsSentForDoubleClick"] == 1
    assert data["draftAfterSuccess"] == ""
    assert data["enabledAfterSuccess"] is True

    # 3. Exact pause delay respected in Agent mode (never capped to 1100ms!)
    assert data["agentDelays"] == {"1500": 1500, "3000": 3000, "5000": 5000}

    # 4. Manual mode schedules zero auto-send timers
    assert data["manualAgentScheduledTimers"] == 0

    # 5. HTTP 500 keeps draft & turns button into enabled "Thử lại"
    assert data["draftAfter500"] == "Nội dung khi lỗi 500"
    assert data["retryLabelAfter500"] == "Thử lại"
    assert data["sendEnabledAfter500"] is True
