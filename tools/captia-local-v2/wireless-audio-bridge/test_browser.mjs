// Isolated Chrome smoke test with deterministic PCM and QR video through getUserMedia.
import assert from 'node:assert/strict';
import {spawn, spawnSync} from 'node:child_process';
import {closeSync, mkdtempSync, openSync, readdirSync, readFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const root = fileURLToPath(new URL('../', import.meta.url));
const work = mkdtempSync(resolve(root, '.wab3-browser-'));
const ip = process.argv[2];
assert(ip, 'Pasa la IPv4 privada del adaptador local.');
const env = {...process.env, CAPTIA_DATA: resolve(work, 'captia'),
    CAPTIA_PORT: process.env.WAB_TEST_CAPTIA_PORT || '18766',
    WAB_LAN_PORT: process.env.WAB_TEST_LAN_PORT || '18767',
    WAB_OPERATOR_PORT: process.env.WAB_TEST_OPERATOR_PORT || '18768',
    WAB_IP: ip, WAB_CERT_DIR: resolve(work, 'tls'), WAB_DATABASE: resolve(work, 'sessions.sqlite3')};
const origin = 'http://127.0.0.1:' + env.CAPTIA_PORT;
const localhost = 'http://localhost:' + env.CAPTIA_PORT;
const operator = 'http://127.0.0.1:' + env.WAB_OPERATOR_PORT;
const recorder = origin + '/recorder-pro';
const python = process.env.WAB_TEST_PYTHON || 'python';
env.PYTHONPATH ||= resolve(env.LOCALAPPDATA, 'CAPTIA/WAB/venv/Lib/site-packages');
const chrome = process.env.WAB_TEST_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const children = [];
const exceptions = [];

function start(executable, args) {
    const log = openSync(resolve(work, 'process-' + children.length + '.log'), 'w');
    const child = spawn(executable, args, {cwd: root, env, windowsHide: true, stdio: ['ignore', log, log]});
    closeSync(log);
    child.on('error', error => console.error(error.message));
    children.push(child);
    return child;
}

async function until(fn, label, ms = 25000) {
    const deadline = Date.now() + ms;
    while (Date.now() < deadline) {
        const result = await fn();
        if (result) return result;
        await delay(300);
    }
    throw Error('Tiempo agotado: ' + label);
}

async function page(devtools, url) {
    const target = await fetch(devtools + '/json/new?about:blank', {method: 'PUT'}).then(response => response.json());
    const socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
        const timer = setTimeout(() => { socket.close(); reject(Error('Conexión CDP agotada')); }, 6000);
        socket.addEventListener('open', () => { clearTimeout(timer); resolve(); }, {once: true});
        socket.addEventListener('error', () => { clearTimeout(timer); reject(Error('Falló WebSocket CDP')); }, {once: true});
    });
    const pending = new Map();
    let counter = 0;
    socket.addEventListener('message', event => {
        const {id, result, error, method, params} = JSON.parse(event.data);
        if (method === 'Runtime.exceptionThrown') {
            const message = params.exceptionDetails.exception?.description?.split('\n')[0] || params.exceptionDetails.text;
            exceptions.push(message);
            console.error(message);
        }
        const request = pending.get(id);
        if (!request) return;
        pending.delete(id);
        if (error) request.reject(Error(error.message)); else request.resolve(result);
    });
    const send = (method, params = {}) => new Promise((resolve, reject) => {
        const id = ++counter;
        const timer = setTimeout(() => { pending.delete(id); reject(Error('CDP agotado: ' + method)); }, 9000);
        pending.set(id, {
            resolve: result => { clearTimeout(timer); resolve(result); },
            reject: error => { clearTimeout(timer); reject(error); },
        });
        socket.send(JSON.stringify({id, method, params}));
    });
    const evaluate = async expression => {
        const result = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
        if (result.exceptionDetails) throw Error(result.result.description || 'Excepción en navegador');
        return result.result.value;
    };
    await send('Runtime.enable');
    await send('Page.navigate', {url});
    return {id: target.id, send, evaluate, close: () => socket.close()};
}

// A 440 Hz fixture. WebRTC, MediaRecorder and file decoding still run in Chrome.
const wav = Buffer.alloc(44 + 48000 * 2);
wav.write('RIFF'); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVEfmt ', 8);
wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22);
wav.writeUInt32LE(48000, 24); wav.writeUInt32LE(96000, 28); wav.writeUInt16LE(2, 32);
wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(wav.length - 44, 40);
for (let i = 0; i < 48000; i++) wav.writeInt16LE(Math.round(6000 * Math.sin(2 * Math.PI * 440 * i / 48000)), 44 + i * 2);
const fixture = resolve(work, 'input.wav');
writeFileSync(fixture, wav);
const videoFixture = resolve(work, 'qr-camera.y4m');
const unsafeValue = 'javascript:window.qrUnsafeExecuted=true';
const generated = spawnSync(python, ['-B', '-c', String.raw`
import pathlib, qrcode, sys
code = qrcode.QRCode(border=4)
code.add_data(sys.argv[2])
code.make()
matrix = code.get_matrix()
width, height = 320, 240
size = len(matrix) * 5
left, top = (width - size) // 2, (height - size) // 2
luma = bytearray([235]) * (width * height)
for y in range(size):
    for x in range(size):
        if matrix[y // 5][x // 5]:
            luma[(top + y) * width + left + x] = 16
frame = b'FRAME\n' + luma + bytes([128]) * (width * height // 2)
pathlib.Path(sys.argv[1]).write_bytes(b'YUV4MPEG2 W320 H240 F10:1 Ip A1:1 C420\n' + frame * 5)
`, videoFixture, unsafeValue], {env, encoding: 'utf8', windowsHide: true});
assert.equal(generated.status, 0, generated.stderr || generated.error?.message);
const pages = [];
let startedFromCinema = false;
try {
    start(python, ['-B', 'server.py']);
    const wabArgs = ['-B', 'wireless-audio-bridge/wab.py', '--ip', ip,
        '--cert-dir', resolve(work, 'tls'), '--database', resolve(work, 'sessions.sqlite3')];
    await until(async () => {
        try { return (await fetch(recorder)).ok; } catch { return false; }
    }, 'servidor Cinema aislado');
    for (const host of [origin, localhost]) {
        for (const file of ['cinema-mixer.js', 'rtc.js', 'cinema-wab.js']) {
            const response = await fetch(host + '/wab-assets/' + file);
            assert.equal(response.status, 200, file);
            assert.match(response.headers.get('content-type'), /^text\/javascript/);
            assert((await response.text()).includes("'use strict'"));
        }
    }
    assert.equal((await fetch(origin + '/wab-assets/missing.js')).status, 404);
    assert((await fetch(origin).then(response => response.text())).includes('/recorder-pro?qr=scan#wabStudio'));
    const startWab = headers => fetch(origin + '/api/wab/start', {method: 'POST', headers});
    assert.equal((await startWab({Origin: origin})).status, 403);
    const session = (await fetch(origin + '/api/state').then(response => response.json())).token;
    assert.equal((await startWab({Origin: 'https://example.invalid', 'X-Captia-Token': session})).status, 403);
    console.log('Los tres scripts responden HTTP 200 con MIME JavaScript en ambos hosts.');
    const extraChromeFlags = process.env.WAB_TEST_CHROME_FLAGS?.split(' ').filter(Boolean) || [];
    start(chrome, ['--headless=new', '--remote-debugging-port=0', '--disable-background-networking',
        '--disable-gpu', '--disable-gpu-compositing', '--in-process-gpu',
        '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
        '--no-first-run', '--ignore-certificate-errors', '--autoplay-policy=no-user-gesture-required',
        '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
        '--use-file-for-fake-audio-capture=' + fixture, '--use-file-for-fake-video-capture=' + videoFixture,
        '--user-data-dir=' + resolve(work, 'chrome'),
        ...extraChromeFlags, 'about:blank']);
    const port = await until(() => {
        try { return readFileSync(resolve(work, 'chrome/DevToolsActivePort'), 'utf8').split(/\r?\n/)[0]; }
        catch { return false; }
    }, 'Chrome DevTools');
    const devtools = 'http://127.0.0.1:' + port;
    console.log('Perfil de Chrome aislado:', work);
    let pc = await page(devtools, recorder);
    pages.push(pc);
    const evaluate = expression => pc.evaluate(expression);
    const get = (selector, suffix = '') => `document.querySelector(${JSON.stringify(selector)})${suffix}`;
    const card = '[data-ui=';
    const unavailable = () => evaluate(get('#wabStatus', '?.textContent.includes("WAB no disponible")'));
    await until(unavailable, 'Cinema detecta WAB apagado');
    assert(await evaluate(get('#wabAdd', '.disabled')));
    assert(await evaluate('typeof initAudio === "function" && typeof linkAudio === "function"'));
    await evaluate(get('#mic', '.click()'));
    await until(() => evaluate('nodes.mic?.recordGate.gain.value === 1 && streams.mic.active'), 'micrófono local con WAB apagado');
    await evaluate(get('#release', '.click()'));
    let wab = start(python, wabArgs);
    await until(async () => {
        try { return (await fetch(operator + '/health')).ok; } catch { return false; }
    }, 'servicio WAB aislado');
    for (const allowedOrigin of [origin, localhost]) {
        for (const [path, method] of [['/health', 'GET'], ['/bootstrap', 'OPTIONS']]) {
            const response = await fetch(operator + path, {method, headers: {Origin: allowedOrigin}});
            assert.equal(response.status, 200);
            assert.equal(response.headers.get('access-control-allow-origin'), allowedOrigin);
        }
    }
    await evaluate(get('#wabRetry', '.click()'));
    console.log('Servicio apagado, micrófono local, CORS en ambos hosts y reintento comprobados.');
    try {
        await until(() => evaluate(get('#wabAdd', '?.disabled === false')), 'operador autorizado', 12000);
    } catch (error) {
        console.error(await evaluate('[document.getElementById("wabStatus")?.textContent, document.getElementById("wabDiagnostic")?.textContent]'));
        throw error;
    }
    await evaluate(get('#wabAdd', '.click()'));
    const qr = await until(() => evaluate(get(card + 'qr]', '?.src')), 'QR emitido');
    const copyLink = index => evaluate(`(async () => {
        let value;
        Object.defineProperty(navigator.clipboard, 'writeText', {configurable: true, value: async text => { value = text; }});
        document.querySelectorAll('[data-ui=copy]')[${index}].click();
        delete navigator.clipboard.writeText;
        return value;
    })()`);
    const link = await copyLink(0);
    assert(link?.startsWith('https://'));
    await pc.send('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath: work});
    await evaluate(get('[data-qr-action=capture]', '.click()'));
    assert(await evaluate('qrPreview.open && qrLarge.src === document.querySelector("[data-ui=qr]").src'));
    await evaluate(get('#qrClosePreview', '.click()'));
    assert(await evaluate(`(async () => {
        let png;
        Object.defineProperty(navigator.clipboard, 'write', {configurable: true, value: async ([item]) => {
            png = await item.getType('image/png');
        }});
        document.querySelector('[data-qr-action=copy]').click();
        while (!png && document.querySelector('[data-ui=qrStatus]').textContent === '') {
            await new Promise(resolve => setTimeout(resolve, 30));
        }
        delete navigator.clipboard.write;
        if (!png) return false;
        const bitmap = await createImageBitmap(png);
        const correct = bitmap.width === 2048 && bitmap.height === 2048;
        bitmap.close();
        return correct;
    })()`));
    await evaluate(`window.qrPrintInvoked = false;
        const watchPrint = new MutationObserver(() => {
            const sheet = document.querySelector('iframe[title="Impresión del QR de vinculación"]');
            if (!sheet) return;
            sheet.contentWindow.print = () => {
                qrPrintInvoked = sheet.contentDocument.querySelector('img').src ===
                    document.querySelector('[data-ui=qr]').src;
            };
            watchPrint.disconnect();
        });
        watchPrint.observe(document.body, {childList: true});
        document.querySelector('[data-qr-action=print]').click();`);
    await until(() => evaluate('window.qrPrintInvoked'), 'impresión del original');
    await pc.send('Runtime.evaluate', {expression: get('[data-qr-action=full]', '.click()'), userGesture: true});
    assert(await evaluate('qrPreview.open && qrPreview.classList.contains("qr-full")'));
    assert(await evaluate('qrLarge.src === document.querySelector("[data-ui=qr]").src'));
    await evaluate(get('#qrClosePreview', '.click()'));
    for (const extension of ['jpg', 'png', 'svg']) {
        await evaluate(get('[data-qr-action=' + extension + ']', '.click()'));
        const filename = await until(() => readdirSync(work).find(file => file.startsWith('CAPTIA-WAB-') &&
            file.endsWith('.' + extension)), 'archivo QR ' + extension);
        const bytes = readFileSync(resolve(work, filename));
        if (extension === 'svg') assert(bytes.equals(Buffer.from(qr.split(',')[1], 'base64')));
        await evaluate(get('#qrOpenScanner', '.click()'));
        await evaluate(`(() => {
            const input = document.getElementById('qrFile');
            const bytes = Uint8Array.from(atob(${JSON.stringify(bytes.toString('base64'))}), c => c.charCodeAt(0));
            const files = new DataTransfer();
            files.items.add(new File([bytes], 'local.${extension}', {type: '${{
                jpg: 'image/jpeg', png: 'image/png', svg: 'image/svg+xml',
            }[extension]}'}));
            input.files = files.files;
            input.dispatchEvent(new Event('change'));
        })()`);
        await until(() => evaluate('qrScanStatus.textContent.includes("Vinculación vigente")'), 'importación QR ' + extension);
        assert((await evaluate(get('#qrResult', '.value'))) === link);
        await evaluate(get('#qrCloseScanner', '.click()'));
    }
    assert((await evaluate(get(card + 'qr]', '.src'))) === qr);
    await evaluate(get('#qrOpenScanner', '.click()'));
    assert(await evaluate('qrVideo.srcObject === null'));
    await evaluate(`(() => {
        const getUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        navigator.mediaDevices.getUserMedia = async options => {
            const stream = await getUserMedia(options);
            window.qrTestTrack = stream.getVideoTracks()[0];
            return stream;
        };
    })()`);
    await evaluate(get('#qrAllowCamera', '.click()'));
    await until(() => evaluate('qrResult.value && qrCamera.options.length >= 2'), 'decodificación webcam y selector');
    assert.equal(await evaluate('qrResult.value'), unsafeValue);
    assert(await evaluate('qrScanStatus.textContent.includes("no permitido") && !window.qrUnsafeExecuted'));
    await evaluate(get('#qrCloseScanner', '.click()'));
    await until(() => evaluate('qrTestTrack.readyState === "ended" && qrVideo.srcObject === null'), 'webcam liberada');
    await evaluate('delete navigator.mediaDevices.getUserMedia');
    console.log('Captura, ampliación, portapapeles, impresión, tres descargas, importación y escaneo local de webcam verificados.');
    await evaluate('window.qrBeforeReload = true');
    await pc.send('Page.reload');
    const restored = await until(() => evaluate('!window.qrBeforeReload && ' + get(card + 'qr]', '?.src')), 'QR tras recarga');
    assert(restored === qr, 'El QR cambió al recargar');
    assert((await fetch(devtools + '/json/close/' + pc.id)).ok);
    pc.close();
    pc = await page(devtools, localhost + '/recorder-pro');
    pages.push(pc);
    await until(() => evaluate(get(card + 'qr]', '?.src')), 'QR tras cerrar y volver a abrir Cinema');
    assert((await evaluate(get(card + 'qr]', '.src'))) === qr, 'El QR cambió al cerrar Cinema');
    console.log('QR estable tras recargar y volver a abrir Cinema Recorder.');
    const phone = await page(devtools, link);
    pages.push(phone);
    await until(() => phone.evaluate(get('#start', '?.disabled === false')), 'teléfono vinculado');
    await until(() => evaluate(get(card + 'start]', '?.disabled === false')), 'controles de Cinema disponibles');
    await evaluate(get(card + 'start]', '.click()'));
    await until(() => evaluate(get(card + 'state]', '?.textContent.includes("Esperando autorización")')), 'orden remota sin consentimiento');
    assert(await phone.evaluate(get('#stop', '.disabled')));
    await phone.evaluate('document.getElementById("processing").checked = false; document.getElementById("start").click()');
    await until(() => evaluate(get(card + 'state]', '?.textContent === "Micrófono activo"')), 'audio WebRTC recibido');
    console.log('Consentimiento solicitado en el teléfono y audio WebRTC recibido.');
    await until(() => evaluate(get(card + 'level]', '?.value > -40')), 'señal recibida por el mezclador');
    await evaluate(get(card + 'mute]', '.click()'));
    await until(() => evaluate(get(card + 'state]', '?.textContent === "Silenciado"')), 'silencio de canal');
    await until(() => evaluate(get('#mixMeter', '.value < -50')), 'bus maestro silenciado');
    await evaluate(get(card + 'mute]', '.click()'));
    await until(() => evaluate(get(card + 'state]', '?.textContent === "Micrófono activo"')), 'canal reactivado');
    await evaluate('document.getElementById("mixCompressor").click()');
    await evaluate(get(card + 'iso]', '.checked = true'));
    await pc.send('Page.bringToFront');
    await until(() => evaluate('document.visibilityState === "visible"'), 'lienzo visible');
    await evaluate('document.getElementById("disk").checked = false; setScene("slate"); document.getElementById("start").click()');
    try {
        await until(() => evaluate('rec?.state === "recording"'), 'grabación de programa', 7000);
    } catch (error) {
        console.error(await evaluate(get('#status', '?.textContent')));
        throw error;
    }
    assert.deepEqual(await evaluate('[rec.stream.getAudioTracks().length, rec.stream.getVideoTracks().length]'), [1, 1]);
    await evaluate('qrOpenScanner.click(); qrAllowCamera.click()');
    assert(await evaluate('qrScanStatus.textContent.includes("Detén la grabación") && qrVideo.srcObject === null'));
    await evaluate('qrCloseScanner.click()');
    try {
        await until(() => evaluate(get('#isoStatus', '?.textContent.includes("1 fuentes ISO activas")')), 'inicio ISO', 5000);
    } catch (error) {
        console.error(await evaluate(get('#isoStatus', '?.textContent')));
        throw error;
    }
    await delay(1700);
    await evaluate(get('#stop', '.click()'));
    await until(() => evaluate('recorded?.size'), 'archivo audiovisual finalizado');
    const bytes = await evaluate('new Promise(resolve => { const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(",")[1]); reader.readAsDataURL(recorded); })');
    const output = resolve(work, await evaluate('recordName'));
    writeFileSync(output, Buffer.from(bytes, 'base64'));
    const probe = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_type',
        '-of', 'json', output], {encoding: 'utf8', windowsHide: true});
    assert.equal(probe.status, 0, probe.stderr || probe.error?.message);
    assert.deepEqual(JSON.parse(probe.stdout).streams.map(stream => stream.codec_type).sort(), ['audio', 'video']);
    const rms = await evaluate(`(async () => {
        const decoded = await audio.decodeAudioData(await recorded.arrayBuffer());
        const samples = decoded.getChannelData(0);
        return Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
    })()`);
    assert(rms > 0.09 && rms < 0.16, 'Nivel RMS fuera del intervalo esperado para una sola fuente: ' + rms);
    await until(() => evaluate(get('#isoFiles button', '?.textContent.includes("Descargar ISO")')), 'pista ISO inalámbrica guardada');
    assert((await evaluate(get(card + 'qr]', '.src'))) === qr, 'El QR cambió al finalizar la toma');
    console.log('Archivo audiovisual con una pista de audio, una de video y RMS decodificado:', rms.toFixed(4));
    await evaluate(get('#wabAdd', '.click()'));
    const secondLink = await until(() => evaluate('document.querySelectorAll("[data-ui=qr]")[1]?.src').then(
        src => src && copyLink(1)), 'segundo QR');
    assert(secondLink !== link, 'Dos espacios comparten el mismo enlace');
    const secondPhone = await page(devtools, secondLink);
    pages.push(secondPhone);
    await until(() => secondPhone.evaluate(get('#start', '?.disabled === false')), 'segundo teléfono vinculado');
    await secondPhone.evaluate('document.getElementById("processing").checked = false; document.getElementById("start").click()');
    await until(() => evaluate('[...document.querySelectorAll("[data-ui=level]")].filter(meter => meter.value > -40).length === 2'), 'dos flujos WebRTC contemporáneos');
    assert((await evaluate(get(card + 'qr]', '.src'))) === qr, 'El segundo teléfono cambió el primer QR');
    console.log('Dos flujos WebRTC con QR independientes y señal en ambos canales.');
    await pc.send('Page.bringToFront');
    await evaluate('window.confirm = () => true; document.getElementById("recordMode").value = "audio"');
    await evaluate(get('#mic', '.click()'));
    await until(() => evaluate(`nodes.mic?.recordGate.gain.value === 1 &&
        document.querySelector("#micmeter").style.width !== "0%" &&
        Object.entries(nodes).filter(([key, node]) => key.startsWith("wab-") && node.recordGate.gain.value === 1).length === 2`),
        'micrófono local y dos canales inalámbricos hacia el bus maestro');
    await evaluate(get('#start', '.click()'));
    await until(() => evaluate('rec?.state === "recording"'), 'modo solo audio');
    assert.deepEqual(await evaluate('[rec.stream.getAudioTracks().length, rec.stream.getVideoTracks().length]'), [1, 0]);
    await delay(1200);
    await evaluate(get('#stop', '.click()'));
    await until(() => evaluate('recorded?.size'), 'archivo de solo audio');
    assert((await evaluate('recorded.type')).startsWith('audio/'));
    console.log('Modo solo audio finalizado con micrófono local y dos entradas WebRTC en el mismo bus.');
    const wabHealth = async () => {
        try {
            return (await fetch(operator + '/health', {signal: AbortSignal.timeout(1200)})).ok;
        } catch { return false; }
    };
    wab.kill();
    while (wab.exitCode === null && wab.signalCode === null) await delay(50);
    await until(async () => !(await wabHealth()), 'puerto de señalización cerrado');
    try {
        await until(unavailable, 'caída de señalización');
        assert(await evaluate(get('#wabAdd', '.disabled')));
        assert(await evaluate('streams.mic.active && nodes.mic.recordGate.gain.value === 1'));
        assert.equal(await evaluate(get(card + 'qr]', '.src')), qr);
    } catch (error) {
        console.error(await evaluate('[document.visibilityState, document.getElementById("wabStatus").textContent, document.getElementById("wabDiagnostic").textContent]'));
        throw error;
    }
    wab = start(python, wabArgs);
    await until(wabHealth, 'puerto de señalización restaurado');
    await until(() => evaluate(get('#wabStatus', '?.textContent.includes("espacios")')), 'recuperación del servicio');
    assert((await evaluate(get(card + 'qr]', '.src'))) === qr, 'El QR cambió tras reiniciar la señalización');
    await until(() => evaluate(get(card + 'start]', '?.disabled === false')), 'reconexión del dispositivo autorizado');
    console.log('QR idéntico tras recarga, grabación y reinicio:', output);
    await evaluate('window.confirm = () => true');
    await evaluate(get(card + 'revoke]', '.click()'));
    await until(() => evaluate(get(card + 'state]', '?.textContent === "Sesión revocada"')), 'revocación de Cinema');
    await until(() => phone.evaluate(get('#status', '?.textContent.includes("revocada")')), 'revocación recibida en el teléfono');
    assert(await phone.evaluate(get('#stop', '.disabled')));
    assert(await evaluate('!document.querySelectorAll("[data-ui=qr]")[1].hidden'));
    console.log('El teléfono recibió la revocación y detuvo la captura.');
    wab.kill();
    await until(async () => !(await wabHealth()), 'puerto libre para inicio desde CAPTIA');
    await evaluate(get('#wabStart', '.click()'));
    const startup = await until(() => evaluate('!wabStart.disabled && wabStartStatus.textContent'),
        'respuesta del botón de arranque');
    assert.equal(startup, 'Servicio WAB iniciado.');
    startedFromCinema = true;
    const headers = {Origin: origin, 'X-Captia-Token': session};
    const repeated = await Promise.all([startWab(headers), startWab(headers)]);
    assert(repeated.every(response => response.ok));
    assert((await Promise.all(repeated.map(response => response.json()))).every(data => data.result.status === 'running'));
    const scanner = await page(devtools, origin);
    pages.push(scanner);
    const shortcut = 'a[href="/recorder-pro?qr=scan#wabStudio"]';
    await until(() => scanner.evaluate(get(shortcut, ' !== null')), 'enlace del escáner en CAPTIA OS');
    await scanner.evaluate(get(shortcut, '.click()'));
    await until(() => scanner.evaluate('document.getElementById("qrScanner")?.open'), 'acceso directo desde CAPTIA OS');
    console.log('Arranque protegido desde Cinema, solicitudes concurrentes y acceso al escáner desde CAPTIA OS verificados.');
    assert.deepEqual(exceptions, []);
} finally {
    for (const tab of pages) tab.close();
    if (startedFromCinema && process.platform === 'win32') {
        // The venv wrapper can be a separate process. Target the listener on
        // the isolated port after this test has successfully started it.
        const sockets = spawnSync('netstat', ['-ano', '-p', 'tcp'], {encoding: 'utf8', windowsHide: true});
        const listener = sockets.stdout?.split(/\r?\n/).map(line => line.trim().split(/\s+/)).find(
            row => row[1] === '127.0.0.1:' + env.WAB_OPERATOR_PORT && row[3] === 'LISTENING');
        if (listener) process.kill(Number(listener[4]));
    }
    for (const child of children.reverse()) child.kill();
}
