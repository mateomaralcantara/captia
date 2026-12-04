'use strict';

/* global mediaApi, captureError, audio:writable, master:writable, busy:writable, $, nodes, active, msg, streams, disconnect */
/* exported wirelessIso */
let mixBus, mixGain, mixCompressor, mixAnalyser, mixMonitorBus;

function ensureAudio() {
    if (audio) return;
    audio = new AudioContext({sampleRate: 48000});
    master = audio.createMediaStreamDestination();
    mixBus = audio.createGain();
    mixGain = audio.createGain();
    mixMonitorBus = audio.createGain();
    mixMonitorBus.gain.value = 0.65;
    mixMonitorBus.connect(audio.destination);
    mixCompressor = audio.createDynamicsCompressor();
    mixCompressor.knee.value = 12;
    mixCompressor.attack.value = 0.008;

    const limiter = audio.createWaveShaper();
    const curve = new Float32Array(65537);
    for (let index = 0; index < curve.length; index++) {
        curve[index] = Math.max(-0.98, Math.min(0.98, (index / (curve.length - 1) * 2 - 1) * 32));
    }
    limiter.curve = curve;
    const scale = audio.createGain();
    scale.gain.value = 1 / 32;
    mixAnalyser = audio.createAnalyser();
    mixGain.connect(mixAnalyser).connect(scale).connect(limiter).connect(master);
    $('mixCompressor').onchange = routeCompressor;
    $('mixMaster').oninput = () => { mixGain.gain.value = Number($('mixMaster').value) / 100; };
    $('mixMaster').oninput();
    routeCompressor();
}

function routeCompressor() {
    mixBus.disconnect();
    mixCompressor.disconnect();
    if ($('mixCompressor').checked) mixBus.connect(mixCompressor).connect(mixGain);
    else mixBus.connect(mixGain);
}

async function initAudio() {
    ensureAudio();
    await audio.resume();
}

function linkAudio(key, stream) {
    if (!stream.getAudioTracks().length) return;
    const source = audio.createMediaStreamSource(stream);
    const gain = audio.createGain(), analyser = audio.createAnalyser();
    const recordGate = audio.createGain(), monitorGate = audio.createGain();
    analyser.fftSize = 512;
    recordGate.gain.value = 0;
    monitorGate.gain.value = 0;
    source.connect(gain).connect(analyser);
    analyser.connect(recordGate).connect(mixBus);
    analyser.connect(monitorGate).connect(mixMonitorBus);
    nodes[key] = {source, gain, analyser, recordGate, monitorGate, buf: new Float32Array(analyser.fftSize)};
    if (key === 'mic' || key === 'screen') routeLocalAudio();
}

function wirelessIso(key) {
    const gate = nodes[key].recordGate;
    const destination = audio.createMediaStreamDestination();
    gate.connect(destination);
    return {
        stream: destination.stream,
        release() {
            try { gate.disconnect(destination); }
            catch (error) { if (error.name !== 'InvalidAccessError') throw error; }
        },
    };
}

function routeLocalAudio() {
    for (const [key, toggle] of [['mic', 'mixMic'], ['screen', 'mixScreen']]) {
        if (nodes[key]) {
            nodes[key].recordGate.gain.value = Number($(toggle).checked);
            nodes[key].monitorGate.gain.value = Number($('mixMonitor').checked);
        }
    }
}

// The existing selector also lets the operator add a distinct USB/local input.
$('mixAddInput').onclick = async () => {
    if (busy || active()) return;
    const list = $('mixExtraInputs');
    const requested = $('micselect').value;
    if (!requested || list.children.length >= 3) {
        msg('Activa primero el micrófono principal y selecciona otra entrada. Se admiten hasta tres adicionales.');
        return;
    }
    busy = true;
    let input;
    try {
        const isDuplicate = device => Object.entries(streams).some(([key, stream]) =>
            (key === 'mic' || key.startsWith('local-')) &&
            stream.getAudioTracks()[0]?.getSettings().deviceId === device);
        if (isDuplicate(requested)) throw Error('Esta entrada de audio ya está activa.');
        const processing = $('mixInputProcessing').checked;
        input = await mediaApi('microphone').getUserMedia({audio: {deviceId: {exact: requested},
            echoCancellation: processing, noiseSuppression: processing, autoGainControl: false}});
        const track = input.getAudioTracks()[0];
        if (isDuplicate(track.getSettings().deviceId)) throw Error('El navegador eligió una entrada ya activa.');
        await initAudio();
        const key = 'local-' + crypto.randomUUID();
        streams[key] = input;
        linkAudio(key, input);
        const node = nodes[key];
        const row = document.createElement('div');
        row.className = 'row';
        row.innerHTML = '<strong></strong><label><input type="checkbox" checked> Incluir</label>' +
            '<label><input type="checkbox"> Monitorizar</label><label>Ganancia <input type="range" min="0" max="2" step=".01" value="1"></label>' +
            '<meter min="-60" max="0" aria-label="Nivel de entrada en dBFS"></meter>' +
            '<label><input type="checkbox" class="isoPick"> Grabar pista ISO</label><button type="button">Retirar entrada</button>';
        row.querySelector('strong').textContent = track.label || 'Entrada adicional';
        const [include, monitor, gain] = row.querySelectorAll('input');
        row.querySelector('.isoPick').value = key;
        const meter = row.querySelector('meter');
        const remove = () => {
            clearInterval(timer);
            disconnect(key);
            row.remove();
        };
        const timer = setInterval(() => {
            if (!nodes[key]) { remove(); return; }
            node.analyser.getFloatTimeDomainData(node.buf);
            const peak = node.buf.reduce((max, sample) => Math.max(max, Math.abs(sample)), 0);
            meter.value = Math.max(-60, 20 * Math.log10(peak));
        }, 150);
        include.onchange = () => { node.recordGate.gain.value = Number(include.checked); };
        monitor.onchange = () => { node.monitorGate.gain.value = Number(monitor.checked); };
        gain.oninput = () => { node.gain.gain.value = Number(gain.value); };
        row.querySelector('button').onclick = remove;
        track.onended = remove;
        include.onchange();
        list.append(row);
    } catch (error) {
        input?.getTracks().forEach(track => track.stop());
        msg(captureError(error));
    } finally {
        busy = false;
    }
};

for (const toggle of ['mixMic', 'mixScreen', 'mixMonitor']) {
    $(toggle).onchange = async () => {
        if ($('mixMonitor').checked) await initAudio();
        routeLocalAudio();
    };
}

const mixSamples = new Float32Array(2048);
setInterval(() => {
    if (!mixAnalyser || audio.state !== 'running') return;
    mixAnalyser.getFloatTimeDomainData(mixSamples);
    const peak = mixSamples.reduce((max, value) => Math.max(max, Math.abs(value)), 0);
    const db = 20 * Math.log10(Math.max(peak, 0.001));
    $('mixMeter').value = db;
    $('mixPeak').textContent = db.toFixed(1) + ' dBFS' + (peak >= 0.98 ? ' · límite de picos alcanzado' : '');
}, 100);
