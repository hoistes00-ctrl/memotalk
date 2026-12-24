'use strict';
// The workflow runs this against a fresh, disposable emulator only.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { once } = require('node:events');
const { randomUUID } = require('node:crypto');
const { setTimeout: delay } = require('node:timers/promises');

const packageId = 'kr.memotalk.app.sharingpreview5.syncfix';
const activity = `${packageId}/kr.memotalk.app.MainActivity`;
const roomName = `Upgrade test ${randomUUID().slice(0, 8)}`;
const memoText = `Memo saved on Android 17.5.12 ${randomUUID()}`;
// Integration observation deadlines, independent of product interaction settings.
const TIMEOUT_MS = 30000;
const POLL_MS = 250;
// A WebView storage write can be visible in memory before it reaches disk.
const STORAGE_SETTLE_MS = 12000;

function adb(...args) {
  return execFileSync('adb', args, { encoding: 'utf8', timeout: TIMEOUT_MS });
}

async function until(check) {
  const end = Date.now() + TIMEOUT_MS;
  let error;
  while (Date.now() < end) {
    try { const value = await check(); if (value) return value; }
    catch (e) { error = e; }
    await delay(POLL_MS);
  }
  throw error || Error('Timed out waiting for the Android test app');
}

async function inWebView(task) {
  const pid = await until(() => adb('shell', 'pidof', packageId).trim());
  assert.match(pid, /^\d+$/);
  const port = adb('forward', 'tcp:0', `localabstract:webview_devtools_remote_${pid}`).trim();
  assert.match(port, /^\d+$/);
  let socket;
  try {
    const page = await until(async () => {
      const response = await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(2000) });
      return (await response.json()).find(item => item.url === 'https://appassets.androidplatform.net/index.html');
    });
    socket = new WebSocket(`ws://127.0.0.1:${port}${new URL(page.webSocketDebuggerUrl).pathname}`);
    await Promise.race([once(socket, 'open'), delay(TIMEOUT_MS, null, { ref: false }).then(() => { throw Error('WebView socket timeout'); })]);
    let sequence = 0;
    async function evaluate(expression) {
      const id = ++sequence;
      const result = new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          socket.removeEventListener('message', receive);
          reject(Error('WebView response timeout'));
        }, TIMEOUT_MS);
        function receive(event) {
          const data = JSON.parse(event.data);
          if (data.id !== id) return;
          socket.removeEventListener('message', receive);
          clearTimeout(timer);
          if (data.error || data.result.exceptionDetails) reject(Error(JSON.stringify(data.error || data.result.exceptionDetails)));
          else resolve(data.result.result.value);
        }
        socket.addEventListener('message', receive);
        socket.send(JSON.stringify({ id, method: 'Runtime.evaluate', params: { expression, returnByValue: true, awaitPromise: true } }));
      });
      return result;
    }
    // The bundled dictionary makes the inline app script large: wait until it has run, not only until static markup exists.
    await until(() => evaluate(`Boolean(document.readyState === 'complete' && document.querySelector('#btn-new') && JSON.parse(localStorage.getItem('memotalk.v1') || '{}').seeded)`));
    return await task(evaluate);
  } finally {
    socket?.close();
    adb('forward', '--remove', `tcp:${port}`);
  }
}

function launch() {
  assert.match(adb('shell', 'am', 'start', '-W', '-n', activity), /Status: ok/);
}

function packageInfo() {
  const output = adb('shell', 'dumpsys', 'package', packageId);
  return Object.fromEntries(['firstInstallTime', 'versionName', 'userId'].map(key => {
    const field = key === 'userId' ? '(?:userId|appId)' : key;
    const match = output.match(new RegExp(`^\\s*${field}=(.+)$`, 'm'));
    assert.ok(match, `${key} missing`);
    return [key, match[1].trim()];
  }));
}

function findMemoExpression() {
  return `(() => {
    const data = JSON.parse(localStorage.getItem('memotalk.v1') || '{}');
    const room = Object.values(data.rooms || {}).find(item => item.name === ${JSON.stringify(roomName)});
    if (!room) return null;
    const memo = (data.msgs?.[room.id] || []).find(item => item.text === ${JSON.stringify(memoText)});
    return memo ? { roomId: room.id, memo } : null;
  })()`;
}

(async () => {
  assert.match(adb('get-serialno'), /^emulator-\d+/);
  assert.match(adb('install', 'release-candidate/Modutalk-Android-17.5.12.apk'), /Success/);
  adb('shell', 'cmd', 'overlay', 'enable-exclusive', '--category', 'com.android.internal.systemui.navbar.gestural');
  await until(() => adb('shell', 'settings', 'get', 'secure', 'navigation_mode').trim() === '2');
  const [, width, height] = [...adb('shell', 'wm', 'size').matchAll(/(\d+)x(\d+)/g)].at(-1).map(Number);
  const swipeBack = side => adb('shell', 'input', 'swipe', String(side === 'left' ? 1 : width - 2),
    String(Math.floor(height / 2)), String(Math.floor(width / 2)), String(Math.floor(height / 2)), '300');
  launch();
  const oldInfo = packageInfo();
  assert.equal(oldInfo.versionName, '17.5.12');
  const oldMemo = await inWebView(async evaluate => {
    // Keep the fixture independent of any new-version prompt shown by the old app.
    await evaluate(`document.querySelector('#modutalk-upgrade-later')?.click(); document.querySelector('#btn-new').click(); true`);
    await until(() => evaluate(`Boolean(document.querySelector('#room-name-field'))`));
    await evaluate(`(() => {
      const name = document.querySelector('#room-name-field');
      name.value = ${JSON.stringify(roomName)};
      name.closest('form').requestSubmit();
      return true;
    })()`);
    await until(() => evaluate(`document.querySelector('#room-name')?.textContent === ${JSON.stringify(roomName)}`));
    await evaluate(`(() => {
      const input = document.querySelector('#input');
      input.value = ${JSON.stringify(memoText)};
      input.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#btn-send').click();
      return true;
    })()`);
    return until(() => evaluate(findMemoExpression()));
  });

  adb('shell', 'input', 'keyevent', 'KEYCODE_HOME');
  await delay(STORAGE_SETTLE_MS);
  adb('shell', 'am', 'force-stop', packageId);
  launch();
  await inWebView(async evaluate => {
    const persisted = await until(() => evaluate(findMemoExpression()));
    assert.deepEqual(persisted, oldMemo, 'The 17.5.12 test memo must survive a cold restart before upgrade');
  });
  console.log('BASELINE PASS: the test memo was read from persistent storage after restarting 17.5.12.');
  assert.match(adb('install', '-r', 'android-stage/Modutalk-Android-17.5.15.apk'), /Success/);
  const nextInfo = packageInfo();
  assert.equal(nextInfo.versionName, '17.5.15');
  assert.equal(nextInfo.firstInstallTime, oldInfo.firstInstallTime);
  assert.equal(nextInfo.userId, oldInfo.userId);
  console.log('PACKAGE UPDATE PASS: version changed in place with the same installation date and app UID.');
  launch();
  await inWebView(async evaluate => {
    const nextMemo = await until(() => evaluate(findMemoExpression()));
    assert.deepEqual(nextMemo, oldMemo);
    console.log('DATA PASS: the original room ID and memo were read back unchanged on 17.5.15.');
    assert.ok(await evaluate(`Boolean(document.querySelector('#room-select-copy') && document.querySelector('#msg-select-copy'))`),
      'Both 17.5.15 bulk-copy actions must exist');
    const statusCheck = JSON.parse(await evaluate(`(() => {
      const toggle = document.querySelector('#file-sync-toggle');
      const list = document.querySelector('#list');
      const top = list.getBoundingClientRect().top;
      toggle.click();
      const opened = toggle.getAttribute('aria-expanded') === 'true' && !document.querySelector('#file-sync-detail').hidden;
      const openTop = list.getBoundingClientRect().top;
      toggle.click();
      const closedTop = list.getBoundingClientRect().top;
      return JSON.stringify({ opened, top, openTop, closedTop, label: document.querySelector('#file-sync-state')?.textContent,
        view: document.querySelector('#app')?.dataset.view, scrollY: window.scrollY,
        lexicon: document.querySelector('#btn-lexicon')?.getBoundingClientRect().height });
    })()`));
    assert.ok(statusCheck.opened && statusCheck.top === statusCheck.openTop && statusCheck.top === statusCheck.closedTop,
      'Expanding status details does not move the list: ' + JSON.stringify(statusCheck));
    await evaluate("document.getElementById('btn-lexicon').click();true");
    await until(()=>evaluate("!!document.querySelector('.lex [data-near] button')"));
    await evaluate("document.querySelector('.lex input[type=search]').value='마음';document.querySelector('.lex form').requestSubmit();true");
    await until(()=>evaluate("document.querySelector('.lex [data-result]').innerText.includes('용비어천가')"));
    await evaluate("document.querySelector('.lex [data-close]').click();true");
    const roomButton = JSON.stringify(`.room[data-id="${oldMemo.roomId}"]`);
    await until(() => evaluate(`Boolean(document.querySelector(${roomButton})?.getClientRects().length)`));
    await evaluate(`document.querySelector(${roomButton}).click(); true`);
    await until(() => evaluate(`document.querySelector('#msgs')?.textContent.includes(${JSON.stringify(memoText)})`));
    await evaluate(`(() => {
      const input = document.querySelector('#input');
      input.value = ${JSON.stringify('Second test memo ' + memoText)};
      input.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#btn-send').click();
      return true;
    })()`);
    await until(() => evaluate(`document.querySelectorAll('#msgs .row[data-id]').length === 2`));
    await evaluate(`(() => {
      document.querySelector('#btn-select-memos').click();
      for (const row of document.querySelectorAll('#msgs .row[data-id]')) row.click();
      return true;
    })()`);
    assert.equal(await evaluate(`document.querySelectorAll('#msgs .memo-select-check[aria-pressed="true"]').length`), 2);
    assert.equal(await evaluate(`document.querySelector('#app').dataset.view`), 'room');
    swipeBack('left');
    await until(() => evaluate(`document.querySelectorAll('#msgs .memo-select-check[aria-pressed="true"]').length === 0`));
    assert.equal(await evaluate(`document.querySelector('#app').dataset.view`), 'room', 'First Back should exit memo selection');
    swipeBack('right');
    await until(() => evaluate(`document.querySelector('#app').dataset.view === 'list'`));
    assert.deepEqual(await evaluate(findMemoExpression()), oldMemo, 'Back must preserve the original memo');
    console.log('BACK PASS: left edge exits memo selection, right edge returns to room list.');
  });
  console.log('ANDROID UPGRADE PASS: 17.5.12 to 17.5.15 in place, existing memo preserved, stable status dropdown and two selected memos verified.');
})().catch(error => { console.error(error); process.exitCode = 1; });
