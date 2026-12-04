'use strict';

(async function mobileRecovery() {
    const el = id => document.getElementById(id);
    const status = value => { el('status').textContent = value; };
    const link = /^#([0-9a-f]{32})\.([0-9a-f]{64})$/.exec(location.hash);
    const id = link?.[1] || new URLSearchParams(location.search).get('mic') || sessionStorage.getItem('wab.microphone');
    if (!/^[0-9a-f]{32}$/.test(id || '') || !isSecureContext || !navigator.mediaDevices) {
        status('Abre el QR vigente y comprueba la confianza del certificado HTTPS en el teléfono.');
        return;
    }

    const key = 'wab.device.' + id;
    const device = localStorage.getItem(key) ||
        Array.from(crypto.getRandomValues(new Uint8Array(32)), n => n.toString(16).padStart(2, '0')).join('');
    // Save before claiming so a lost claim response can be retried with the same identity.
    localStorage.setItem(key, device);
    const tab = crypto.randomUUID();
    const post = (path, data, credential) => wabPost('', path, {id, ...data}, credential);
    let transport, boot, peer, epoch, input, graph, mic = 'idle', ack, gain = 1;
    let receiver = false, terminal = false, generation = 0, consent = false;
    let lastContact = performance.now(), expiration = Infinity, retryAt = 0;
    let captureError = '';

    function closePeer() {
        peer?.close();
        peer = null;
        epoch = null;
    }

    function stopCapture() {
        generation++;
        consent = false;
        input?.getTracks().forEach(track => track.stop());
        graph?.context.close().catch(() => {});
        graph = input = null;
        mic = 'idle';
        el('meter').value = -60;
        el('stop').disabled = true;
        el('start').disabled = terminal || !receiver;
    }

    async function attachTrack(target = peer) {
        if (!target) return;
        const sender = target.getTransceivers().find(item => item.receiver.track.kind === 'audio')?.sender;
        if (sender) await sender.replaceTrack(graph?.output.stream.getAudioTracks()[0] || null);
    }

    function stopAndDetach() {
        stopCapture();
        attachTrack().catch(closePeer);
    }

    function measure(current) {
        if (graph !== current) return;
        current.analyser.getFloatTimeDomainData(current.samples);
        const peak = current.samples.reduce((max, sample) => Math.max(max, Math.abs(sample)), 0);
        el('meter').value = Math.max(-60, 20 * Math.log10(peak));
        requestAnimationFrame(() => measure(current));
    }

    el('start').onclick = async () => {
        if (terminal || !receiver || input || consent) return;
        const request = ++generation;
        consent = true;
        el('start').disabled = true;
        el('stop').disabled = false;
        mic = 'permission';
        captureError = '';
        let context;
        try {
            const deviceId = el('device').value;
            const processing = el('processing').checked;
            context = new AudioContext();
            await context.resume();
            if (request !== generation) return;
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: {
                    ...(deviceId ? {deviceId: {exact: deviceId}} : {}),
                    echoCancellation: processing, noiseSuppression: processing, autoGainControl: false,
                },
            });
            if (request !== generation) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            input = stream;
            const track = input.getAudioTracks()[0];
            const level = context.createGain();
            const analyser = context.createAnalyser();
            const output = context.createMediaStreamDestination();
            level.gain.value = gain;
            context.createMediaStreamSource(input).connect(level).connect(analyser).connect(output);
            graph = {context, level, analyser, output, samples: new Float32Array(analyser.fftSize)};
            track.onended = () => {
                stopAndDetach();
                mic = 'permission';
                status('Captura interrumpida. Pulsa Autorizar y activar micrófono.');
            };
            track.onmute = () => { mic = 'permission'; };
            track.onunmute = () => { if (graph) mic = graph.output.stream.getAudioTracks()[0].enabled ? 'capturing' : 'muted'; };
            context.onstatechange = () => {
                if (graph?.context === context && context.state !== 'running') {
                    stopAndDetach();
                    mic = 'permission';
                    status('Captura suspendida. Pulsa Autorizar y activar micrófono.');
                }
            };
            await attachTrack();
            if (request !== generation) return;
            mic = track.muted ? 'permission' : 'capturing';
            status('Captura autorizada. Esperando recepción en Cinema Recorder.');
            measure(graph);
            const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
            if (request !== generation) return;
            const select = el('device');
            select.replaceChildren(new Option('Predeterminada', ''), ...devices
                .filter(item => item.kind === 'audioinput' && item.deviceId)
                .map((item, index) => new Option(item.label || 'Entrada ' + (index + 1), item.deviceId)));
            select.value = deviceId;
        } catch (error) {
            if (request !== generation) return;
            stopAndDetach();
            mic = 'error';
            captureError = error.name === 'NotAllowedError' ? 'Permiso de micrófono denegado en el teléfono.' :
                error.name === 'NotFoundError' ? 'El navegador del teléfono no encontró la entrada de audio.' :
                `El teléfono informó un error de captura (${error.name || 'Error'}).`;
            status('No se pudo activar el micrófono. ' + error.message);
        } finally {
            if (graph?.context !== context) context?.close().catch(() => {});
        }
    };

    el('stop').onclick = () => {
        stopAndDetach();
        status('Micrófono detenido.');
    };

    function execute(command) {
        let ok = true, message = 'Confirmado por el teléfono.';
        const track = graph?.output.stream.getAudioTracks()[0];
        switch (command.name) {
            case 'REQUEST_MIC_START':
                ok = Boolean(track && ['capturing', 'muted'].includes(mic));
                if (!ok) {
                    if (!input && !consent) mic = 'permission';
                    message = 'Pulsa Autorizar y activar micrófono en el teléfono.';
                    status(message);
                    el('start').disabled = false;
                }
                break;
            case 'MIC_STOP':
                stopAndDetach();
                status('Micrófono detenido desde Cinema Recorder.');
                break;
            case 'MIC_MUTE':
            case 'MIC_UNMUTE':
                ok = Boolean(track && ['capturing', 'muted'].includes(mic));
                if (ok) {
                    track.enabled = command.name === 'MIC_UNMUTE';
                    mic = track.enabled ? 'capturing' : 'muted';
                } else message = 'El teléfono requiere autorización local.';
                break;
            case 'SET_GAIN':
                gain = command.value;
                if (graph) graph.level.gain.value = gain;
                break;
            case 'RECONNECT':
                closePeer();
                message = 'Transporte reiniciado.';
                break;
            case 'REQUEST_STATUS':
            case 'HEARTBEAT':
                message = 'Teléfono en línea.';
                break;
        }
        return {id: command.id, ok, message};
    }

    async function negotiate(signal) {
        if (!signal.offer || signal.paused) {
            closePeer();
            return;
        }
        if (signal.epoch === epoch || performance.now() < retryAt) return;
        closePeer();
        if (terminal) return;
        const current = new RTCPeerConnection({iceServers: []});
        peer = current;
        epoch = signal.epoch;
        current.onconnectionstatechange = () => {
            if (peer !== current) return;
            if (current.connectionState === 'connected') status('Conectado a Cinema Recorder.');
            if (current.connectionState === 'failed') closePeer();
        };
        try {
            await current.setRemoteDescription(signal.offer);
            // Dedicated sendonly transceiver, even before capturing, permits later
            // replaceTrack without a new offer or remote permission prompt.
            current.getTransceivers()[0].direction = 'sendonly';
            await attachTrack(current);
            await current.setLocalDescription(await current.createAnswer());
            await wabGather(current);
            if (peer === current) {
                await post('/answer', {epoch, answer: current.localDescription.toJSON()}, transport);
            }
        } catch (error) {
            if (peer === current) closePeer();
            retryAt = performance.now() + 2000;
            throw error;
        }
    }

    function terminate() {
        terminal = true;
        receiver = false;
        stopCapture();
        closePeer();
    }

    window.addEventListener('pagehide', terminate);
    window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
    setInterval(() => {
        if (performance.now() >= expiration) {
            terminate();
            status('Vinculación vencida. Solicita un QR vigente.');
        } else if (performance.now() - lastContact > 8000 && (input || consent)) {
            stopAndDetach();
            status('Señalización interrumpida. Autoriza la captura al reconectar.');
        }
    }, 250);

    while (!terminal) {
        try {
            const started = performance.now();
            const lease = await post('/device', {device, tab}, link?.[2]);
            if (terminal) break;
            lastContact = performance.now();
            expiration = started + Math.max(0, lease.remaining_ms);
            if (lease.boot !== boot) closePeer();
            boot = lease.boot;
            transport = lease.transport;
            if (link && location.hash) {
                sessionStorage.setItem('wab.microphone', id);
                history.replaceState(null, '', location.pathname + '?mic=' + id);
            }
            const signal = await post('/signal', {mic, ack, capture_error: mic === 'error' ? captureError : ''}, transport);
            if (terminal) break;
            lastContact = performance.now();
            receiver = signal.receiver && !signal.paused;
            if (!receiver && (input || consent)) stopAndDetach();
            el('start').disabled = !receiver || Boolean(input) || consent;
            if (signal.command?.id && signal.command.id !== ack?.id) ack = execute(signal.command);
            if (!receiver) status(signal.paused ? 'Desconectado temporalmente desde Cinema Recorder.' : 'Vinculado. Esperando Cinema Recorder.');
            else if (mic === 'idle' && !ack) status('Vinculado. Puedes activar el micrófono cuando quieras.');
            await negotiate(signal);
        } catch (error) {
            if ([403, 410].includes(error.status)) terminate();
            status(error.message + (terminal ? '' : ' Reintentando…'));
        }
        if (!terminal) await wabDelay(600);
    }
})().catch(error => { document.getElementById('status').textContent = error.message; });
