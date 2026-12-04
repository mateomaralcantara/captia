'use strict';

/* global wabPost, wabGather, wabDelay */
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
    const outbound = new MediaStream();
    let mode, camera = 'idle';
    const hasAudio = () => mode !== 'video';
    const hasVideo = () => mode !== 'audio';
    const label = () => ({audio: 'micrófono', video: 'cámara', audiovisual: 'cámara y micrófono'})[mode];
    const videoTrack = () => input?.getVideoTracks()[0];
    const audioTrack = () => graph?.output.stream.getAudioTracks()[0];

    function updateCaptureUi() {
        for (const [button, track, disableText, enableText] of [
            [el('toggleVideo'), videoTrack(), 'Desactivar cámara', 'Activar cámara'],
            [el('toggleAudio'), audioTrack(), 'Silenciar micrófono', 'Reactivar micrófono'],
        ]) {
            button.disabled = !track;
            button.textContent = track?.enabled ? disableText : enableText;
            button.setAttribute('aria-pressed', String(Boolean(track?.enabled)));
        }
        el('preview').hidden = !videoTrack()?.enabled;
        const active = [camera === 'capturing' && 'video', mic === 'capturing' && 'audio'].filter(Boolean);
        const tracks = videoTrack()?.getSettings();
        const resolution = tracks?.width && tracks?.height ? ` · ${tracks.width} × ${tracks.height}` : '';
        el('transmission').textContent = active.length
            ? (peer?.connectionState === 'connected' ? 'Transmitiendo ' : 'Captura local: ') + active.join(' + ') + resolution : '';
    }

    function configureMode(next) {
        if (mode === next) return;
        mode = next;
        el('title').textContent = 'CAPTIA WAB · ' + label();
        el('start').textContent = 'Autorizar y activar ' + label();
        el('stop').textContent = 'Detener ' + label();
        el('videoControls').hidden = !hasVideo();
        el('audioControls').hidden = !hasAudio();
        el('deviceName').value = localStorage.getItem('wab.deviceName') || '';
    }
    const post = (path, data, credential) => wabPost('', path, {id, ...data}, credential);
    let transport, boot, peer, epoch, input, graph, mic = 'idle', ack, gain = 1;
    let receiver = false, terminal = false, generation = 0, consent = false;
    let lastContact = performance.now(), expiration = Infinity, retryAt = 0;
    let captureError = '';

    function closePeer() {
        peer?.close();
        peer = null;
        epoch = null;
        updateCaptureUi();
    }

    function stopCapture() {
        generation++;
        consent = false;
        input?.getTracks().forEach(track => track.stop());
        graph?.context.close().catch(() => {});
        graph = input = null;
        el('preview').srcObject = null;
        camera = mic = 'idle';
        for (const id of ['facing', 'resolution', 'device', 'processing']) el(id).disabled = false;
        updateCaptureUi();
        el('meter').value = -60;
        el('stop').disabled = true;
        el('start').disabled = terminal || !receiver;
    }

    async function attachTrack(target = peer) {
        if (!target) return;
        await Promise.all(target.getTransceivers().map(({sender, receiver}) =>
            sender.replaceTrack((receiver.track.kind === 'audio' ? audioTrack() : videoTrack()) || null)));
    }

    function stopAndDetach() {
        stopCapture();
        attachTrack().catch(closePeer);
    }

    function measure(current) {
        if (graph !== current) return;
        current.analyser.getFloatTimeDomainData(current.samples);
        const peak = current.samples.reduce((max, sample) => Math.max(max, Math.abs(sample)), 0);
        el('meter').value = audioTrack()?.enabled ? Math.max(-60, 20 * Math.log10(peak)) : -60;
        requestAnimationFrame(() => measure(current));
    }

    el('start').onclick = async () => {
        if (terminal || !receiver || input || consent) return;
        const request = ++generation;
        consent = true;
        el('start').disabled = true;
        el('stop').disabled = false;
        if (hasAudio()) mic = 'permission';
        if (hasVideo()) camera = 'permission';
        captureError = '';
        let context;
        try {
            const deviceId = el('device').value;
            const processing = el('processing').checked;
            if (hasAudio()) {
                context = new AudioContext();
                // Resume in the explicit user gesture, before awaiting the permission prompt.
                context.resume().catch(() => {});
            }
            const stream = await navigator.mediaDevices.getUserMedia({
                video: hasVideo() && {
                    facingMode: {ideal: el('facing').value},
                    height: {ideal: Number(el('resolution').value)},
                    frameRate: {ideal: 30, max: 30},
                },
                audio: hasAudio() && {
                    ...(deviceId ? {deviceId: {exact: deviceId}} : {}),
                    echoCancellation: processing, noiseSuppression: processing, autoGainControl: false,
                },
            });
            if (request !== generation) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            input = stream;
            for (const id of ['facing', 'resolution', 'device', 'processing']) el(id).disabled = true;
            if (hasVideo()) {
                el('preview').srcObject = new MediaStream([videoTrack()]);
                camera = videoTrack().muted ? 'permission' : 'capturing';
                videoTrack().onmute = () => { camera = 'permission'; updateCaptureUi(); };
                videoTrack().onunmute = () => { camera = videoTrack().enabled ? 'capturing' : 'muted'; updateCaptureUi(); };
                videoTrack().onended = () => {
                    stopAndDetach();
                    status('Cámara interrumpida. Autoriza la captura de nuevo.');
                };
            }
            if (hasAudio()) {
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
                mic = track.muted ? 'permission' : 'capturing';
                measure(graph);
            }
            await attachTrack();
            if (request !== generation) return;
            updateCaptureUi();
            status('Captura autorizada.');
            if (!hasAudio()) return;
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
            if (hasAudio()) mic = 'error';
            if (hasVideo()) camera = 'error';
            const diagnostics = {
                NotAllowedError: 'Revisa los permisos de ' + label() + ' del sitio y del sistema.',
                NotFoundError: 'Falta un dispositivo requerido para ' + label() + '.',
                NotReadableError: 'Comprueba si otra aplicación está usando el dispositivo.',
                OverconstrainedError: 'Elige otra entrada o resolución.',
            };
            captureError = diagnostics[error.name] || `Error de captura (${error.name || 'Error'}).`;
            status(captureError);
        } finally {
            if (graph?.context !== context) context?.close().catch(() => {});
        }
    };

    el('stop').onclick = () => {
        stopAndDetach();
        status('Captura detenida.');
    };

    el('deviceName').onchange = () => localStorage.setItem('wab.deviceName', el('deviceName').value.trim());
    el('toggleVideo').onclick = () => {
        const track = videoTrack();
        if (!track) return;
        track.enabled = !track.enabled;
        camera = track.enabled ? (track.muted ? 'permission' : 'capturing') : 'muted';
        updateCaptureUi();
    };
    function setMicEnabled(enabled) {
        const track = audioTrack();
        if (!track) return;
        track.enabled = enabled;
        mic = enabled ? (input.getAudioTracks()[0].muted ? 'permission' : 'capturing') : 'muted';
        updateCaptureUi();
    }
    el('toggleAudio').onclick = () => setMicEnabled(!audioTrack()?.enabled);

    function execute(command) {
        let ok = true, message = 'Confirmado por el teléfono.';
        const track = graph?.output.stream.getAudioTracks()[0];
        switch (command.name) {
            case 'REQUEST_MIC_START':
                ok = Boolean(track && ['capturing', 'muted'].includes(mic));
                if (ok && mode === 'audiovisual') setMicEnabled(true);
                if (!ok) {
                    if (!input && !consent) mic = 'permission';
                    message = 'Pulsa Autorizar y activar micrófono en el teléfono.';
                    status(message);
                    el('start').disabled = false;
                }
                break;
            case 'MIC_STOP':
                if (mode === 'audiovisual') setMicEnabled(false);
                else stopAndDetach();
                status('Micrófono detenido desde Cinema Recorder.');
                break;
            case 'MIC_MUTE':
            case 'MIC_UNMUTE':
                ok = Boolean(track && ['capturing', 'muted'].includes(mic));
                if (ok) {
                    setMicEnabled(command.name === 'MIC_UNMUTE');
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
            updateCaptureUi();
        };
        try {
            await current.setRemoteDescription(signal.offer);
            // Dedicated sendonly transceiver, even before capturing, permits later
            // replaceTrack without a new offer or remote permission prompt.
            for (const transceiver of current.getTransceivers()) {
                transceiver.direction = 'sendonly';
                transceiver.sender.setStreams(outbound);
            }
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
            configureMode(lease.mode || 'audio');
            if (link && location.hash) {
                sessionStorage.setItem('wab.microphone', id);
                history.replaceState(null, '', location.pathname + '?mic=' + id + (mode === 'audio' ? '' : '&mode=' + mode));
            }
            const signal = await post('/signal', {mic, camera, ack, device_name: el('deviceName').value.trim(), capture_error: captureError}, transport);
            if (terminal) break;
            lastContact = performance.now();
            receiver = signal.receiver && !signal.paused;
            if (!receiver && (input || consent)) stopAndDetach();
            el('start').disabled = !receiver || Boolean(input) || consent;
            if (signal.command?.id && signal.command.id !== ack?.id) ack = execute(signal.command);
            if (!receiver) status(signal.paused ? 'Desconectado temporalmente desde Cinema Recorder.' : 'Vinculado. Esperando Cinema Recorder.');
            else if (mic === 'idle' && camera === 'idle' && !ack) status('Vinculado. Puedes autorizar ' + label() + '.');
            updateCaptureUi();
            await negotiate(signal);
        } catch (error) {
            if ([403, 410].includes(error.status)) terminate();
            status(error.message + (terminal ? '' : ' Reintentando…'));
        }
        if (!terminal) await wabDelay(600);
    }
})().catch(error => { document.getElementById('status').textContent = error.message; });
