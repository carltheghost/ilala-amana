import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import { parseHTML } from 'linkedom';
import * as THREE from '../supersub_agency/static/desktop/vendor/three.module.min.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const staticRoot = path.join(root, 'supersub_agency/static/desktop');
// The same behavior fixtures can run against the saved PR source for fail-before evidence.
const sourceRoot = process.env.DESKTOP_UI_SOURCE || staticRoot;
const html = await readFile(path.join(sourceRoot, 'index.html'), 'utf8');
const script = await readFile(path.join(sourceRoot, 'app.js'), 'utf8');
let server;
let base;

before(async () => {
  server = spawn(process.env.PYTHON || 'python3', ['-u', '-m', 'supersub_agency', '--desktop', '--port', '0', '--no-browser'], {
    cwd: root, stdio: ['ignore', 'pipe', 'pipe'],
  });
  base = await new Promise((resolve, reject) => {
    let output = '';
    const timer = setTimeout(() => reject(new Error(`Desktop server startup timed out: ${output}`)), 5000);
    const cleanup = () => { clearTimeout(timer); server.off('exit', onExit); server.off('error', onError); };
    const onExit = (code) => { cleanup(); reject(new Error(`Desktop server exited ${code}: ${output}`)); };
    const onError = (error) => { cleanup(); reject(error); };
    server.once('exit', onExit);
    server.once('error', onError);
    server.stdout.on('data', (chunk) => {
      output += chunk;
      const url = output.match(/http:\/\/127\.0\.0\.1:\d+\//)?.[0];
      if (url) { cleanup(); resolve(url); }
    });
    server.stderr.on('data', (chunk) => { output = (output + chunk).slice(-4000); });
  });
});

after(async () => {
  if (!server || server.exitCode !== null) return;
  const closed = once(server, 'close');
  server.kill('SIGTERM');
  const timeout = setTimeout(() => server.kill('SIGKILL'), 2000);
  await closed;
  clearTimeout(timeout);
});

async function until(predicate, message) {
  const deadline = Date.now() + 2000;
  while (!predicate()) {
    if (Date.now() > deadline) assert.fail(message);
    await new Promise((resolve) => setTimeout(resolve, 5));
  }
}

function makeDeck({ reduced = false, width = 1440, graphics = false, fetchHook } = {}) {
  const { window, document } = parseHTML(html);
  const frames = new Map();
  const renderers = [];
  const requests = [];
  const media = new Map();
  let nextFrame = 0;
  let focused = null;
  window.innerWidth = width;
  window.innerHeight = 900;
  window.matchMedia = (query) => {
    if (!media.has(query)) {
      const result = new window.EventTarget();
      result.matches = query.includes('reduced-motion') ? reduced : width <= 900;
      media.set(query, result);
    }
    return media.get(query);
  };
  window.HTMLElement.prototype.focus = function () { focused = this; };
  class Renderer {
    constructor(options) { this.canvas = options.canvas; this.renders = 0; this.disposed = 0; renderers.push(this); }
    setPixelRatio() {}
    setSize(width, height) { this.size = [width, height]; }
    setClearColor() {}
    render(scene, camera) { this.scene = scene; this.camera = camera; this.renders++; }
    dispose() { this.disposed++; }
  }
  const graphicsModule = { ...THREE, WebGLRenderer: Renderer };
  if (graphics) window.THREE = graphicsModule;
  const fetchApp = async (url, options) => {
    requests.push({ url, options });
    const next = () => fetch(new URL(url, base), options);
    return fetchHook ? fetchHook(url, options, next) : next();
  };
  const context = vm.createContext({
    window, document, THREE: graphicsModule, fetch: fetchApp,
    console: { warn() {} },
    getComputedStyle: (element) => element.style,
    requestAnimationFrame: (callback) => { frames.set(++nextFrame, callback); return nextFrame; },
    cancelAnimationFrame: (id) => frames.delete(id),
    setInterval: () => 1,
    __loadGraphics: async () => {
      if (!graphics) throw new Error('WebGL unavailable in this platform fixture');
      return graphicsModule;
    },
  });
  // Only the optional graphics transport is substituted. Navigation, event
  // handlers, model geometry and API requests execute the shipped source.
  vm.runInContext(script.replace(/\bimport\s*\(/g, '__loadGraphics('), context, { filename: 'desktop/app.js' });
  const emit = (element, type, values = {}) => {
    const event = new window.Event(type, { bubbles: true, cancelable: true });
    Object.assign(event, values);
    element.dispatchEvent(event);
    return event;
  };
  return {
    window, document, frames, renderers, requests, media,
    $: (selector) => document.querySelector(selector),
    click: (selector) => emit(document.querySelector(selector), 'click'),
    emit,
    focused: () => focused,
    step: () => {
      const [id, callback] = frames.entries().next().value || [];
      if (callback) { frames.delete(id); callback(); }
    },
    dispose: () => emit(window, 'pagehide', { persisted: false }),
  };
}

test('dock and Core navigation hide inactive controls and focus the selected heading', async () => {
  const deck = makeDeck();
  assert.equal(deck.$('#panel-capabilities').hidden, true);
  assert.equal(deck.$('#panel-response').hidden, true);
  deck.click('.dock-item[data-panel="capabilities"]');
  assert.equal(deck.$('#panel-mission').hidden, true);
  assert.equal(deck.$('#panel-capabilities').hidden, false);
  assert.equal(deck.focused(), deck.$('#panel-capabilities h2'));
  assert.equal(deck.$('.dock-item[data-panel="capabilities"]').getAttribute('aria-current'), 'page');
  assert.equal(deck.$('.dock-item[data-panel="mission"]').hasAttribute('aria-current'), false);
  deck.click('#btn-focus-core');
  assert.equal(deck.$('#panel-mission').hidden, false);
  assert.equal(deck.$('#panel-capabilities').hidden, true);
  assert.equal(deck.focused(), deck.$('#panel-mission h2'));
  deck.dispose();
});

test('failed graphics leaves actual local lanes, finance output and approval gates usable', async () => {
  const deck = makeDeck();
  await until(() => deck.$('#lane-grid .lane-card'), 'real capabilities never rendered');
  assert.match(deck.$('#status-text').textContent, /local adapter stubs/i);
  assert.equal(deck.$('#hyperspace').dataset.state, 'unavailable');
  deck.$('#budget-input').value = '12.50';
  deck.click('.chip[data-mission*="stocks"]');
  await until(() => deck.$('#hero-intent').textContent === 'finance', 'real finance output never rendered');
  assert.equal(deck.$('#panel-response').hidden, false);
  assert.equal(deck.$('#panel-mission').hidden, true);
  assert.ok(deck.$('#tool-stream .tool-card'));
  assert.ok(deck.$('#gates-list li'));
  assert.equal(deck.$('#gates-fold').open, true);
  assert.match(deck.$('#status-text').textContent, /Plan ready/);
  const post = deck.requests.find((request) => request.options?.method === 'POST');
  assert.equal(JSON.parse(post.options.body).budget_usd, 12.5);
  assert.equal(deck.focused(), deck.$('#panel-response h2'));
  assert.equal(deck.renderers.length, 0);
  deck.dispose();
});

test('keyboard mission uses the existing multimodal planner and consumes Ctrl+Enter', async () => {
  const deck = makeDeck();
  deck.$('#mission-input').value = 'make a cartoon video and analyze screenshots, audio, and scenes';
  const event = deck.emit(deck.$('#mission-input'), 'keydown', { key: 'Enter', ctrlKey: true });
  assert.equal(event.defaultPrevented, true);
  await until(() => deck.$('#hero-intent').textContent === 'media', 'real media output never rendered');
  assert.match(deck.$('#tool-stream').textContent, /cartoon|video|audio/i);
  assert.ok(deck.$('#gates-list li'));
  deck.dispose();
});

test('one pending mission owns output across quick-chip and keyboard entry points', async () => {
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  const deck = makeDeck({ fetchHook: async (url, options, next) => {
    if (url === '/api/mission') await held;
    return next();
  } });
  deck.click('.chip[data-mission*="stocks"]');
  deck.click('.chip[data-mission*="cartoon"]');
  deck.emit(deck.$('#mission-input'), 'keydown', { key: 'Enter', ctrlKey: true });
  assert.equal(deck.requests.filter((request) => request.url === '/api/mission').length, 1);
  assert.equal(deck.$('#btn-run-mission').disabled, true);
  assert.equal(deck.$('.chip[data-mission*="cartoon"]').disabled, true);
  assert.equal(deck.$('#panel-mission').getAttribute('aria-busy'), 'true');
  release();
  await until(() => deck.$('#hero-intent').textContent === 'finance', 'first mission did not retain output ownership');
  assert.equal(deck.$('#btn-run-mission').disabled, false);
  assert.equal(deck.$('.chip[data-mission*="cartoon"]').disabled, false);
  assert.equal(deck.$('#panel-mission').getAttribute('aria-busy'), 'false');
  deck.dispose();
});

test('invalid or partial budgets do not launch a mission, and zero remains valid', async () => {
  const deck = makeDeck();
  deck.$('#mission-input').value = 'research stocks';
  for (const budget of ['-1', 'NaN', 'Infinity', '1e400', '5 dollars']) {
    deck.$('#budget-input').value = budget;
    deck.click('#btn-run-mission');
    assert.equal(deck.requests.filter((request) => request.url === '/api/mission').length, 0, budget);
    assert.match(deck.$('#status-text').textContent, /Budget.*finite.*nonnegative/);
  }
  deck.$('#budget-input').value = '';
  deck.$('#budget-input').validity = { badInput: true };
  deck.click('#btn-run-mission');
  assert.equal(deck.requests.filter((request) => request.url === '/api/mission').length, 0);
  deck.$('#budget-input').validity = { badInput: false };
  deck.$('#budget-input').value = '0';
  deck.click('#btn-run-mission');
  await until(() => deck.$('#hero-intent').textContent === 'finance', 'zero budget was lost');
  const post = deck.requests.find((request) => request.url === '/api/mission');
  assert.equal(JSON.parse(post.options.body).budget_usd, 0);
  deck.dispose();
});

test('HTTP lane errors remain errors and selecting Lanes retries the real API', async () => {
  let attempts = 0;
  const deck = makeDeck({ fetchHook: (url, options, next) => {
    if (url === '/api/capabilities' && attempts++ === 0) return new Response('{"error":"temporary fixture failure"}', { status: 503 });
    return next();
  } });
  await until(() => /unavailable/i.test(deck.$('#status-text').textContent), 'HTTP failure was mislabeled as available lanes');
  assert.match(deck.$('#lane-grid').textContent, /Could not load/);
  deck.click('.dock-item[data-panel="capabilities"]');
  await until(() => deck.$('#lane-grid .lane-card'), 'lanes did not retry');
  assert.match(deck.$('#status-text').textContent, /local adapter stubs/);
  deck.dispose();
});

test('the same r170 scene renders one reduced-motion frame without pointer parallax', async () => {
  const deck = makeDeck({ reduced: true, graphics: true, width: 390 });
  await until(() => deck.renderers.length === 1, 'renderer did not initialize');
  assert.equal(deck.$('#hyperspace').dataset.state, 'ready');
  assert.equal(deck.frames.size, 0, 'reduced motion must not schedule continuous frames');
  assert.equal(deck.renderers[0].renders, 1);
  assert.equal(deck.$('#hyperspace').dataset.particles, '1200');
  assert.equal(deck.renderers[0].scene.children.find((object) => object.isPoints).geometry.attributes.position.count, 1200);
  assert.equal(deck.renderers[0].scene.children.find((object) => object.isGroup).children.length, 32, 'the original tesseract edges remain');
  deck.emit(deck.window, 'pointermove', { clientX: 390, clientY: 844, pointerType: 'mouse' });
  deck.emit(deck.window, 'wheel', { deltaY: 200 });
  assert.equal(deck.$('#panel-mission').style.transform, undefined);
  assert.equal(deck.$('#hyper-depth').textContent, '4.00');
  deck.click('.dock-item[data-panel="capabilities"]');
  deck.click('.dock-item[data-panel="response"]');
  assert.equal(deck.renderers.length, 1, 'dock changes must retain the renderer');
  deck.dispose();
  assert.equal(deck.renderers[0].disposed, 1);
});

test('normal renderer pauses for page cache and resumes without another renderer', async () => {
  const deck = makeDeck({ graphics: true });
  await until(() => deck.renderers.length === 1, 'renderer did not initialize');
  assert.equal(deck.frames.size, 1);
  assert.equal(deck.$('#hyperspace').dataset.particles, '4200');
  deck.step();
  assert.equal(deck.frames.size, 1);
  deck.emit(deck.window, 'pagehide', { persisted: true });
  assert.equal(deck.frames.size, 0);
  assert.equal(deck.renderers[0].disposed, 0);
  deck.emit(deck.window, 'pageshow', { persisted: true });
  assert.equal(deck.frames.size, 1);
  assert.equal(deck.renderers.length, 1);
  const reduced = deck.media.get('(prefers-reduced-motion: reduce)');
  reduced.matches = true;
  deck.emit(reduced, 'change');
  assert.equal(deck.frames.size, 0);
  deck.dispose();
  deck.dispose();
  assert.equal(deck.renderers[0].disposed, 1);
  assert.equal(deck.frames.size, 0);
});

test('local pinned renderer and license retain exact upstream bytes and executable MIME', async () => {
  assert.doesNotMatch(html, /cdn\.jsdelivr\.net/);
  const manifest = JSON.parse(await readFile(path.join(staticRoot, 'vendor/source-manifest.json'), 'utf8'));
  for (const item of manifest.files) {
    const response = await fetch(new URL(`/static/vendor/${item.path}`, base));
    assert.equal(response.status, 200);
    const bytes = Buffer.from(await response.arrayBuffer());
    assert.equal(createHash('sha256').update(bytes).digest('hex'), item.sha256);
    if (item.path.endsWith('.js')) assert.match(response.headers.get('content-type'), /javascript/);
  }
});
