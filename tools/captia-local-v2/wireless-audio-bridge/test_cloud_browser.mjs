// Isolated HTTPS fixture for the browser-to-loopback Cloud contract. Devices are simulated.
/* global document, videos, rec, recorded */
import assert from 'node:assert/strict';
import {spawn, spawnSync} from 'node:child_process';
import {mkdtemp, readFile, rm} from 'node:fs/promises';
import {createServer} from 'node:https';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
const {chromium} = await import(process.env.CAPTIA_TEST_PLAYWRIGHT
    ? pathToFileURL(process.env.CAPTIA_TEST_PLAYWRIGHT).href
    : '../../../apps/web/node_modules/playwright/index.mjs');

const here = fileURLToPath(new URL('.', import.meta.url));
const work = await mkdtemp(join(tmpdir(), 'captia-wab-cloud-'));
const env = {...process.env, WAB_OPERATOR_PORT: '18968', WAB_LAN_PORT: '18967'};
if (!env.PYTHONPATH && env.LOCALAPPDATA) env.PYTHONPATH = join(env.LOCALAPPDATA, 'CAPTIA/WAB/venv/Lib/site-packages');
const cloud = 'https://127.0.0.1:18969';
const operator = 'http://127.0.0.1:18968';
const code = 'local-fixture-code';
const fixture = String.raw`
import pathlib, ssl, sys, threading
import wab
from sessions import State
work, origin, code = sys.argv[1:]
work = pathlib.Path(work)
state = State('127.0.0.1', work / 'sessions.sqlite3', lan_port=wab.LAN_PORT)
tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
_, cert, key = wab.certs('127.0.0.1', work)
tls.load_cert_chain(cert, key)
with wab.WabHTTPServer(('127.0.0.1', wab.OPERATOR_PORT), wab.handler(state, False, origin, code)) as receiver, \
     wab.WabHTTPServer(('127.0.0.1', wab.LAN_PORT), wab.handler(state, True)) as mobile:
    mobile.socket = tls.wrap_socket(mobile.socket, server_side=True)
    threading.Thread(target=receiver.serve_forever, daemon=True).start()
    print('ready', flush=True)
    mobile.serve_forever()
`;

let child, web, browser;
try {
    child = spawn(process.env.WAB_TEST_PYTHON || 'python', ['-B', '-c', fixture, work, cloud, code], {cwd: here, env, windowsHide: true});
    child.stderr.pipe(process.stderr);
    await Promise.race([
        once(child.stdout, 'data'),
        once(child, 'exit').then(([status]) => { throw Error(`WAB salió con código ${status}`); }),
    ]);
    const source = await readFile(join(here, '..', 'recorder-pro.html'), 'utf8');
    const html = source.replace(/<body[^>]*>/i, tag => tag + '<div id="captia-cloud-context"></div>')
        .replace('http://127.0.0.1:8768/', `${operator}/`);
    const scripts = new Set(['cinema-mixer.js', 'rtc.js', 'jsQR.js', 'qr-control.js', 'cinema-wab.js']);
    web = createServer({key: await readFile(join(work, 'server-key.pem')), cert: await readFile(join(work, 'server.pem'))}, async (req, res) => {
        if (req.url === '/') return res.writeHead(200, {
            'Content-Type': 'text/html; charset=utf-8',
            'Content-Security-Policy': `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self' ${operator}; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'`,
            'Permissions-Policy': 'camera=(self), microphone=(self)',
        }).end(html);
        if (req.url === '/api/state') return res.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify({health: {}}));
        const asset = req.url?.match(/^\/wab-assets\/([a-zA-Z.-]+)$/)?.[1];
        if (scripts.has(asset)) return res.writeHead(200, {'Content-Type': 'text/javascript; charset=utf-8'}).end(await readFile(join(here, asset)));
        res.writeHead(404).end();
    });
    web.listen(18969, '127.0.0.1');
    await once(web, 'listening');
    const wave = join(work, 'test-tone.wav');
    const tone = spawnSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
        '-t', '2', '-c:a', 'pcm_s16le', wave], {encoding: 'utf8', windowsHide: true});
    assert.equal(tone.status, 0, tone.stderr || tone.error?.message);
    browser = await chromium.launch({executablePath: process.env.CAPTIA_TEST_CHROMIUM,
        args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${wave}`]});
    const context = await browser.newContext({ignoreHTTPSErrors: true, acceptDownloads: true});
    const page = await context.newPage();
    page.on('pageerror', error => console.error(error.message));
    await page.goto(cloud);
    const enableWab = async value => {
        await page.getByLabel('Código local de Cinema Recorder').fill(value);
        await page.getByRole('button', {name: 'Conectar con WAB local'}).click();
    };
    await enableWab('incorrecto');
    await page.getByText(/Código local de Cinema Recorder incorrecto o vencido/).first().waitFor();
    await enableWab(code);
    await page.getByText('WAB local autorizado.').waitFor();
    await page.getByRole('button', {name: 'Detectar dispositivos'}).click();
    await page.waitForFunction(() => document.querySelector('#cam1select').options.length > 1 && document.querySelector('#micselect').options.length > 1);
    await page.locator('#devices:enabled').waitFor();
    await page.getByRole('button', {name: 'Activar cámara 1'}).click();
    try { await page.waitForFunction(() => videos.cam1?.readyState >= 2, undefined, {timeout: 12000}); }
    catch (error) { throw new Error(await page.locator('#status').textContent(), {cause: error}); }

    const phones = [];
    for (let index = 0; index < 2; index++) {
        await page.getByRole('button', {name: 'Vincular teléfono'}).click();
        const card = page.locator('#wabCards article').nth(index);
        await card.locator('img[data-ui=qr]').waitFor();
        const qr = await card.locator('[data-ui=qr]').getAttribute('src');
        assert.match(qr, /^data:image\/svg\+xml;base64,/);
        if (index === 0) {
            for (const extension of ['JPG', 'PNG', 'SVG']) {
                const download = page.waitForEvent('download');
                await card.getByRole('button', {name: `Descargar ${extension}`}).click();
                assert.ok((await download).suggestedFilename().endsWith(`.${extension.toLowerCase()}`));
            }
        }
        const link = await card.locator('[data-ui=copy]').evaluate(async button => {
            let url;
            Object.defineProperty(navigator.clipboard, 'writeText', {configurable: true, value: async text => { url = text; }});
            button.click();
            delete navigator.clipboard.writeText;
            return url;
        });
        const phone = await (await browser.newContext({ignoreHTTPSErrors: true})).newPage();
        phones.push(phone);
        await phone.goto(link);
        await phone.locator('#start:enabled').waitFor();
        await card.locator('[data-ui=start]:enabled').click();
        await phone.locator('#processing').uncheck();
        await phone.locator('#start').click();
        await card.getByText('Micrófono activo', {exact: true}).waitFor({timeout: 25000});
        await card.locator('details details summary').click();
        await card.locator('[data-ui=iso]').check();
    }
    await page.bringToFront();
    await page.waitForFunction(() => [...document.querySelectorAll('[data-ui=level]')].every(meter => meter.value > -55));
    await page.locator('#disk').uncheck();
    await page.locator('#start').click();
    await page.waitForFunction(() => rec?.state === 'recording' && document.querySelector('#isoStatus').textContent.startsWith('2 '));
    assert.deepEqual(await page.evaluate(() => [rec.stream.getVideoTracks().length, rec.stream.getAudioTracks().length]), [1, 1]);
    await delay(1200);
    await page.locator('#stop').click();
    await page.waitForFunction(() => recorded?.size > 0 && document.querySelectorAll('#isoFiles button').length === 2);
    for (const button of await page.locator('#isoFiles button').all()) {
        const downloaded = page.waitForEvent('download');
        await button.click();
        const track = await downloaded;
        const metadata = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'json', await track.path()],
            {encoding: 'utf8', windowsHide: true});
        assert.equal(metadata.status, 0, metadata.stderr);
        assert.deepEqual(JSON.parse(metadata.stdout).streams.map(stream => stream.codec_type), ['audio']);
    }
    const first = page.locator('#wabCards article').first();
    await first.locator('[data-ui=mute]').click();
    await first.getByText('Silenciado', {exact: true}).waitFor();
    await page.locator('#wabCards article').nth(1).getByText('Micrófono activo', {exact: true}).waitFor();
    await first.locator('[data-ui=mute]').click();
    await first.getByText('Micrófono activo', {exact: true}).waitFor();
    await first.locator('[data-ui=pause]').click();
    await first.getByText('Desconectado temporalmente', {exact: true}).waitFor();
    assert.equal(phones.length, 2);

    async function pairMode(mode) {
        const add = page.locator(`[data-wab-mode=${mode}]`);
        await add.click();
        const card = add.locator('..').locator('article').last();
        await card.locator('[data-ui=qr]').waitFor();
        const link = await card.locator('[data-ui=copy]').evaluate(async button => {
            let url;
            Object.defineProperty(navigator.clipboard, 'writeText', {configurable: true, value: async text => { url = text; }});
            button.click();
            delete navigator.clipboard.writeText;
            return url;
        });
        const url = new URL(link);
        assert.equal(url.protocol, 'https:');
        assert.equal(url.searchParams.get('mode'), mode);
        assert.match(url.hash, /^#[a-f0-9]{32}\.[a-f0-9]{64}$/);
        const context = await browser.newContext({ignoreHTTPSErrors: true});
        const phone = await context.newPage();
        await phone.goto(link);
        await phone.locator('#start:enabled').waitFor();
        if (mode === 'audiovisual') await phone.locator('#processing').uncheck();
        await phone.locator('#start').click();
        await phone.getByText(/^Transmitiendo /).waitFor();
        return {card, phone};
    }

    const camera = await pairMode('video');
    await camera.card.getByText('Video: activa', {exact: true}).waitFor();
    assert.equal(await camera.phone.locator('#audioControls').isHidden(), true);
    const combined = await pairMode('audiovisual');
    const tracks = combined.card.locator('[data-ui=tracks]');
    await combined.card.getByText('Audio: activa · Video: activa', {exact: true}).waitFor();
    await combined.phone.locator('#toggleAudio').click();
    await combined.card.getByText('Audio: desactivada · Video: activa', {exact: true}).waitFor();
    await combined.phone.locator('#toggleVideo').click();
    await combined.phone.locator('#toggleAudio').click();
    await combined.card.getByText('Audio: activa · Video: desactivada', {exact: true}).waitFor();
    await combined.phone.locator('#toggleVideo').click();
    await combined.card.getByText('Audio: activa · Video: activa', {exact: true}).waitFor();
    await combined.card.locator('[data-ui=reconnect]').click();
    await combined.card.getByText('Audio: activa · Video: activa', {exact: true}).waitFor();
    await camera.card.getByText('Video: activa', {exact: true}).waitFor();

    await page.locator('#cam1select').selectOption({label: await page.locator('#cam1select option[value^=wab-video-]').last().textContent()});
    await page.getByRole('button', {name: 'Activar cámara 1'}).click();
    await page.waitForFunction(() => videoSource('cam1')?.videoWidth > 0);
    await page.evaluate(() => { window.confirm = () => true; });
    await page.bringToFront();
    await page.locator('#start').click();
    await page.waitForFunction(() => rec?.state === 'recording');
    assert.deepEqual(await page.evaluate(() => [rec.stream.getVideoTracks().length, rec.stream.getAudioTracks().length]), [1, 1]);
    await delay(1500);
    await page.locator('#stop').click();
    await page.waitForFunction(() => document.querySelector('#save:not(:disabled)'));
    const downloaded = page.waitForEvent('download');
    await page.locator('#save').click();
    const file = await (await downloaded).path();
    const probe = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_type,start_time', '-of', 'json', file],
        {encoding: 'utf8', windowsHide: true});
    assert.equal(probe.status, 0, probe.stderr);
    const outputs = JSON.parse(probe.stdout).streams;
    assert.deepEqual(outputs.map(stream => stream.codec_type).sort(), ['audio', 'video']);
    assert.ok(Math.abs(Number(outputs[0].start_time) - Number(outputs[1].start_time)) < .25);
    assert.match(await tracks.textContent(), /Audio: activa.*Video: activa/);
    console.log('HTTPS simulado: autorización, QR JPG/PNG/SVG, cámara, 2 flujos WebRTC, programa mixto y 2 archivos ISO.');
} finally {
    await browser?.close();
    web?.close();
    if (child && child.exitCode === null && child.signalCode === null) {
        child.kill();
        await once(child, 'exit');
    }
    await rm(work, {recursive: true, force: true});
}
