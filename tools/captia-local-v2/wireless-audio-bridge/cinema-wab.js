'use strict';

/* global wabLoadError, wabPost, wabGather, $, health, token, disconnect, nodes, streams, videos, ensureAudio, linkAudio, initAudio, active, audio, rec, fault */
// WAB Session Recovery Engine. Pairing belongs to the server; peers belong to this page.
(() => {
    if (typeof ensureAudio !== 'function' || typeof initAudio !== 'function' ||
        typeof linkAudio !== 'function' || typeof routeLocalAudio !== 'function') {
        return wabLoadError('cinema-mixer.js');
    }
    if (typeof wabPost !== 'function' || typeof wabGather !== 'function') return wabLoadError('rtc.js');
    if (!window.isSecureContext || !window.RTCPeerConnection || !window.crypto?.randomUUID) {
        $('wabStatus').textContent = 'WAB requiere WebRTC y un contexto seguro. Abre Cinema Recorder en HTTPS o en localhost.';
        $('wabRetry').onclick = () => location.reload();
        return;
    }
    const base = $('wabServiceLink').href.replace(/\/$/, '');
    const cloudContext = $('captia-cloud-context');
    const cloud = Boolean(cloudContext);
    if (cloudContext?.dataset.mfaBlocked === 'true' || cloudContext?.dataset.org === '') {
        $('wabStatus').textContent = 'Selecciona una organización y completa la autenticación requerida.';
        $('wabStart').disabled = true;
        $('wabRetry').onclick = () => location.reload();
        return;
    }
    const owner = crypto.randomUUID();
    const storageKey = 'captia.wab.operator:' + base + ':' + (cloudContext?.dataset.org || '');
    function operatorSession(token) {
        try {
            if (token === undefined) return sessionStorage.getItem(storageKey);
            if (token) sessionStorage.setItem(storageKey, token);
            else sessionStorage.removeItem(storageKey);
        } catch {
            // A browser with storage disabled can still authorize this page.
        }
    }
    const cards = new Map();
    const modes = {
        audio: 'Micrófono inalámbrico',
        video: 'Cámara inalámbrica',
        audiovisual: 'Cámara + micrófono',
    };
    const groups = new Map();
    for (const mode of ['video', 'audio', 'audiovisual']) {
        const group = document.createElement('details');
        group.className = 'recorder-fold';
        const title = document.createElement('summary');
        title.textContent = modes[mode];
        const button = document.createElement('button');
        button.type = 'button';
        button.id = mode === 'audio' ? 'wabAdd' : 'wabAdd-' + mode;
        button.dataset.wabMode = mode;
        button.disabled = true;
        button.textContent = mode === 'audio' ? 'Vincular teléfono' : 'Generar QR · ' + modes[mode];
        const devices = document.createElement('div');
        group.append(title, button, devices);
        $('wabCards').append(group);
        groups.set(mode, {button, devices});
    }
    const qrCenter = window.captiaQr;
    const retry = $('wabRetry'), status = $('wabStatus');
    const startService = $('wabStart');
    let wake, adding = false, addError = '', cloudCode = '', recovering = false;
    let supportedModes = [];
    let operatorToken = cloud ? operatorSession() : null;
    let boot, online = false, closed = false, slots = 0, lastPoll = 0;
    const api = (path, data = {}) => wabPost(base, path, {owner, ...data}, operatorToken, cloud ? 'loopback' : undefined);
    const diagnostic = (message, failed = false) => {
        const detail = $('wabDiagnostic');
        detail.textContent = message;
        if (failed) detail.closest('details').open = true;
    };
    const validQr = card => card.item.lifecycle === 'valid' && performance.now() < card.deadline;
    qrCenter?.setRecognizer(value => [...cards.values()].some(card => validQr(card) && card.item.url === value));

    startService.onclick = async () => {
        if (cloud) {
            const field = $('wabCloudCode');
            if (!operatorToken && field.value.trim()) cloudCode = field.value.trim();
            if (!operatorToken && !cloudCode) {
                $('wabStartStatus').textContent = 'Introduce el código de la consola WAB local.';
                field.focus();
                return;
            }
            field.value = '';
            $('wabStartStatus').textContent = 'Conectando con WAB en esta computadora…';
            if (recovering) wake?.();
            else recover();
            return;
        }
        startService.disabled = true;
        const feedback = $('wabStartStatus');
        feedback.textContent = 'Iniciando WAB…';
        try {
            await health();
            const response = await fetch('/api/wab/start', {
                method: 'POST', headers: {'X-Captia-Token': token}, cache: 'no-store',
            });
            const data = await response.json();
            if (!response.ok) throw Error(data.error || 'No se pudo iniciar WAB.');
            feedback.textContent = data.result.status === 'running' ? 'Servicio WAB iniciado.' : 'WAB se está iniciando…';
            wake?.();
        } catch (error) {
            feedback.textContent = error.message;
        } finally {
            startService.disabled = false;
        }
    };
    if (cloud) {
        $('wabCloudSetup').hidden = false;
        startService.textContent = 'Conectar con WAB local';
        status.textContent = 'Origen Cloud: ' + location.origin + ' · Introduce el código de la consola WAB.';
    }
    const historyLabels = {waiting: 'Esperando vinculación', online: 'En línea',
        offline: 'Desconectado', revoked: 'Revocado', expired: 'Vencido'};

    function closePeer(card) {
        const peer = card.peer;
        card.peer = card.track = card.videoTrack = card.epoch = null;
        card.videoPackets = card.lastVideoPacket = 0;
        card.videoReceiving = false;
        card.pollingPeer = null;
        card.receiving = false;
        card.packets = 0;
        card.lastPacket = 0;
        card.captureWait = 0;
        card.rtt = '';
        if (card.playback) {
            card.playback.pause();
            card.playback.srcObject = null;
            card.playback = null;
        }
        if (peer) $('wabStudio').dispatchEvent(new CustomEvent('wab-transport-closed', {detail: card.key}));
        disconnect(card.key);
        disconnect(card.videoKey);
        peer?.close();
    }

    function route(card) {
        const node = nodes[card.key];
        if (!node) return;
        const cfg = card.item.audio_configuration;
        const audible = online && card.item.lifecycle === 'valid' &&
            performance.now() < card.deadline && card.peer?.connectionState === 'connected' &&
            card.receiving && !card.track?.muted && card.item.microphone_status === 'capturing' && !cfg.muted;
        node.gain.gain.value = cfg.gain * (cfg.volume ?? 1);
        node.recordGate.gain.value = Number(audible && cfg.included);
        node.monitorGate.gain.value = Number(audible && card.ui.monitor.checked);
    }

    async function measureTransport(card, peer) {
        const stats = await peer.getStats();
        if (card.peer !== peer) return;
        const reports = [...stats.values()];
        const inbound = kind => reports.find(report =>
            report.type === 'inbound-rtp' && (report.kind || report.mediaType) === kind);
        const audioStats = inbound('audio');
        const videoStats = inbound('video');
        const pair = stats.get([...stats.values()].find(report =>
            report.type === 'transport')?.selectedCandidatePairId);
        const now = performance.now();
        if (audioStats?.packetsReceived > card.packets) {
            card.packets = audioStats.packetsReceived;
            card.lastPacket = now;
        }
        if (videoStats?.packetsReceived > card.videoPackets) {
            card.videoPackets = videoStats.packetsReceived;
            card.lastVideoPacket = now;
        }
        card.videoReceiving = Boolean(card.lastVideoPacket && now - card.lastVideoPacket < 3000);
        const received = videoStats || audioStats;
        card.quality = received?.frameWidth
            ? `${received.frameWidth} × ${received.frameHeight} · ${received.framesPerSecond ?? '—'} fps` : '';
        if (received?.packetsLost >= 0 && received.packetsReceived) {
            const lost = 100 * received.packetsLost / (received.packetsReceived + received.packetsLost);
            card.quality = [card.quality, `${lost.toFixed(1)} % pérdida RTP`].filter(Boolean).join(' · ');
        }
        card.receiving = Boolean(card.lastPacket && now - card.lastPacket < 3000);
        card.rtt = Number.isFinite(pair?.currentRoundTripTime)
            ? `RTT ICE ${Math.round(pair.currentRoundTripTime * 1000)} ms` : '';
    }

    async function negotiate(card) {
        if (card.peer || performance.now() < card.retryAt) return;
        const peer = new RTCPeerConnection({iceServers: []});
        card.peer = peer;
        card.connectBy = performance.now() + 15000;
        try {
            if (card.item.mode !== 'video') peer.addTransceiver('audio', {direction: 'recvonly'});
            if (card.item.mode !== 'audio') peer.addTransceiver('video', {direction: 'recvonly'});
            peer.ontrack = ({track, streams: remoteStreams}) => {
                if (card.peer !== peer) return;
                if (track.kind === 'video') {
                    if (card.videoTrack) return;
                    card.videoTrack = track;
                    const stream = new MediaStream([track]);
                    streams[card.videoKey] = stream;
                    const playback = document.createElement('video');
                    playback.className = 'hiddenvideo';
                    playback.muted = playback.playsInline = true;
                    playback.srcObject = remoteStreams[0] || stream;
                    document.body.append(playback);
                    videos[card.videoKey] = playback;
                    playback.play().catch(error => { if (card.peer === peer) card.error = error.message; });
                    return;
                }
                if (card.track) return;
                ensureAudio();
                const stream = new MediaStream([track]);
                // Keep Chromium's remote media renderer pulling the track.
                // The element is muted; only the Web Audio monitor can reach speakers.
                const playback = new Audio();
                playback.muted = true;
                playback.srcObject = stream;
                playback.play().catch(error => { if (card.peer === peer) card.error = error.message; });
                card.playback = playback;
                streams[card.key] = stream;
                card.track = track;
                linkAudio(card.key, stream);
                track.onmute = track.onunmute = () => route(card);
                route(card);
            };
            await peer.setLocalDescription(await peer.createOffer());
            await wabGather(peer);
            if (card.peer !== peer) return;
            const result = await api('/offer', {id: card.item.microphone_id,
                session: card.item.session_id, offer: peer.localDescription.toJSON()});
            if (card.peer === peer) {
                card.epoch = result.epoch;
                card.offerAcceptedAt = performance.now();
            }
        } catch (error) {
            if (card.peer !== peer) return;
            closePeer(card);
            card.retryAt = performance.now() + 1800;
            card.error = error.message;
        }
    }

    const command = (card, name) => change(card, '/command', {command: name});

    async function change(card, path, payload = {}) {
        if (card.pending) return;
        card.pending = true;
        try {
            const result = await api(path, {id: card.item.microphone_id, session: card.item.session_id, ...payload});
            if (path === '/config') Object.assign(card.item.audio_configuration, payload);
            if (path === '/revoke') card.item.lifecycle = 'revoked';
            if (path === '/renew') {
                card.item = result;
                card.deadline = performance.now() + (result.expires_at - result.created_at) * 1000;
            }
            if (path === '/pause') card.item.paused = payload.paused;
            if (['/renew', '/revoke', '/pause'].includes(path) || payload.command === 'RECONNECT') closePeer(card);
            card.error = '';
            route(card);
        } catch (error) {
            card.error = error.message;
        } finally {
            card.pending = false;
        }
    }

    function addCard(item) {
        const card = {item, key: 'wab-' + item.microphone_id, videoKey: 'wab-video-' + item.microphone_id,
            retryAt: 0, packets: 0, videoPackets: 0};
        const panel = document.createElement('article');
        panel.className = 'panel';
        panel.innerHTML = `
            <h3 data-ui="title"></h3>
            <p data-ui="state"></p>
            <img data-ui="qr" width="180" height="180" alt="QR de vinculación del teléfono" hidden>
            <p data-ui="expiry"></p>
            <input data-ui="url" aria-label="Enlace de vinculación" readonly hidden>
            <button type="button" data-ui="copy">Copiar enlace</button>
            <div class="row" data-ui="qrActions">
                <button type="button" data-qr-action="capture">Capturar QR</button>
                <button type="button" data-qr-action="full">Pantalla completa</button>
                <button type="button" data-qr-action="jpg">Descargar JPG</button>
                <button type="button" data-qr-action="png">Descargar PNG</button>
                <button type="button" data-qr-action="svg">Descargar SVG</button>
                <button type="button" data-qr-action="copy">Copiar imagen</button>
                <button type="button" data-qr-action="print">Imprimir QR</button>
            </div>
            <p data-ui="qrStatus" role="status"></p>
            <details open>
                <summary>Controles del teléfono</summary>
                <div class="row">
                    <button type="button" data-ui="start">Activar micrófono</button>
                    <button type="button" data-ui="stop">Desactivar micrófono</button>
                    <button type="button" data-ui="mute">Silenciar</button>
                    <button type="button" data-ui="pause">Desconectar temporalmente</button>
                    <button type="button" data-ui="reconnect">Reconectar</button>
                </div>
                <label><input data-ui="include" data-wab-include type="checkbox"> Incluir en grabación</label>
                <label><input data-ui="monitor" type="checkbox"> Monitorizar con auriculares</label>
                <label>Ganancia <input data-ui="gain" type="range" min="0" max="2" step=".01"></label>
                <label>Volumen <input data-ui="volume" type="range" min="0" max="1" step=".01"></label>
                <p data-ui="tracks"></p>
                <p data-ui="device"></p>
                <meter data-ui="level" aria-label="Nivel del micrófono en dBFS" min="-60" max="0" low="-45" high="-6"></meter>
                <canvas data-ui="wave" width="240" height="40" aria-label="Forma de onda en tiempo real"></canvas>
                <p data-ui="latency"></p>
                <details>
                    <summary>Configuración avanzada</summary>
                    <label>Nombre <input data-ui="name" maxlength="80"></label>
                    <label>Orden <input data-ui="position" type="number" min="-100000" max="100000"></label>
                    <label><input data-ui="iso" class="isoPick" type="checkbox"> Grabar audio ISO</label>
                    <label><input data-ui="videoIso" class="isoPick" type="checkbox"> Grabar video ISO</label>
                    <button type="button" data-ui="status">Consultar teléfono</button>
                    <button type="button" data-ui="renew">Renovar código QR</button>
                    <button type="button" data-ui="revoke">Revocar vinculación</button>
                    <p data-ui="history"></p>
                </details>
                <p data-ui="message" class="muted"></p>
            </details>`;
        card.panel = panel;
        card.ui = Object.fromEntries([...panel.querySelectorAll('[data-ui]')].map(node => [node.dataset.ui, node]));
        const ui = card.ui;
        qrCenter?.bind(card, () => validQr(card));
        ui.qrActions.hidden = !qrCenter;
        ui.iso.value = card.key;
        ui.videoIso.value = card.videoKey;
        ui.videoIso.parentElement.hidden = item.mode === 'audio';
        if (item.mode === 'video') {
            for (const field of ['start', 'stop', 'mute', 'level', 'wave']) ui[field].hidden = true;
            for (const field of ['include', 'monitor', 'gain', 'volume', 'iso']) ui[field].parentElement.hidden = true;
        }
        ui.copy.onclick = async () => {
            if (!validQr(card)) return;
            const {url, session_id: session} = card.item;
            try {
                await navigator.clipboard.writeText(url);
                ui.url.hidden = true;
                ui.url.value = '';
                ui.qrStatus.textContent = 'Enlace copiado.';
            } catch {
                if (!validQr(card) || card.item.session_id !== session) return;
                ui.url.value = url;
                ui.url.hidden = false;
                ui.url.select();
            }
        };
        ui.start.onclick = async () => {
            try { await initAudio(); await command(card, 'REQUEST_MIC_START'); }
            catch (error) { card.error = error.message; }
        };
        ui.stop.onclick = () => command(card, 'MIC_STOP');
        ui.mute.onclick = async () => {
            const muted = !card.item.audio_configuration.muted;
            await change(card, '/config', {muted});
        };
        ui.pause.onclick = () => change(card, '/pause', {paused: !card.item.paused});
        ui.reconnect.onclick = () => card.item.paused
            ? change(card, '/pause', {paused: false}) : command(card, 'RECONNECT');
        ui.status.onclick = () => command(card, 'REQUEST_STATUS');
        ui.monitor.onchange = async () => {
            try { if (ui.monitor.checked) await initAudio(); }
            catch (error) { ui.monitor.checked = false; card.error = error.message; }
            route(card);
        };
        for (const field of ['name', 'gain', 'volume', 'position']) {
            ui[field].onchange = () => change(card, '/config',
                {[field]: field === 'name' ? ui[field].value.trim() : Number(ui[field].value)});
        }
        ui.include.onchange = () => change(card, '/config', {included: ui.include.checked});
        ui.renew.onclick = () => {
            if (card.item.lifecycle !== 'valid' || confirm('¿Sustituir este QR y volver a vincular el teléfono?')) change(card, '/renew');
        };
        ui.revoke.onclick = () => {
            if (confirm('¿Revocar la vinculación de este teléfono?')) change(card, '/revoke');
        };
        cards.set(item.microphone_id, card);
        return card;
    }

    function updateCameraSources(card) {
        if (card.item.mode === 'audio') return;
        for (const id of ['cam1select', 'cam2select']) {
            const select = $(id);
            let option = Array.from(select.options).find(entry => entry.value === card.videoKey);
            if (!validQr(card) || !card.item.device_id) { option?.remove(); continue; }
            if (!option) {
                option = new Option('', card.videoKey);
                select.add(option);
            }
            option.textContent = card.item.audio_configuration.name + ' · ' +
                (card.item.device_name || card.item.device_id.slice(0, 8));
        }
    }

    function render(card) {
        const {item, ui} = card, cfg = item.audio_configuration;
        const valid = validQr(card);
        const connected = card.peer?.connectionState === 'connected';
        const live = connected && card.receiving && !card.track?.muted && item.microphone_status === 'capturing';
        ui.title.textContent = cfg.name;
        ui.device.textContent = item.device_id
            ? [item.device_name, item.device_id.slice(0, 8), modes[item.mode]].filter(Boolean).join(' · ') : '';
        const trackLabel = (name, state, receiving) => name + ': ' + ({
            idle: 'inactiva', permission: 'permiso o captura pendiente', muted: 'desactivada', error: 'error',
            capturing: receiving ? 'activa' : 'esperando señal',
        })[state || 'idle'];
        ui.tracks.textContent = [
            item.mode !== 'video' && trackLabel('Audio', item.microphone_status, live),
            item.mode !== 'audio' && trackLabel('Video', item.camera_status, connected && card.videoReceiving),
        ].filter(Boolean).join(' · ');
        updateCameraSources(card);
        ui.state.textContent = item.lifecycle === 'revoked' ? 'Sesión revocada' :
            !valid ? 'Sesión vencida' : !online ? 'Reconectando' :
            !item.device_id ? 'Esperando vinculación' :
            item.paused || !item.online ? 'Desconectado temporalmente' :
            [item.microphone_status, item.camera_status].includes('error') ? 'Error de captura' :
            item.microphone_status === 'permission' ? 'Esperando autorización en el teléfono' :
            (cfg.muted || item.microphone_status === 'muted') ? 'Silenciado' :
            live ? (active() && nodes[card.key]?.recordGate.gain.value ? 'Grabando' : 'Micrófono activo') :
            connected ? 'Conectado' : card.error ? 'Reconectando' : card.peer ? 'Conectando' : 'Vinculado';
        ui.qr.hidden = !valid;
        if (!valid) { ui.qr.removeAttribute('src'); ui.url.hidden = true; }
        else if (item.qr && ui.qr.getAttribute('src') !== item.qr) ui.qr.src = item.qr;
        if (!valid || ui.url.value !== item.url) { ui.url.hidden = true; ui.url.value = ''; }
        ui.qrActions.querySelectorAll('button').forEach(button => { button.disabled = !valid || !item.qr; });
        const seconds = Math.max(0, Math.ceil((card.deadline - performance.now()) / 1000));
        const remaining = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
            .map(value => String(value).padStart(2, '0')).join(':');
        ui.expiry.textContent = (valid ? remaining + ' · Vence ' : 'Vencimiento programado ') +
            new Date(item.expires_at * 1000).toLocaleString('es');
        for (const field of ['name', 'gain', 'volume', 'position']) {
            if (!card.pending && document.activeElement !== ui[field]) ui[field].value = (cfg[field] ?? 1);
        }
        if (!card.pending) ui.include.checked = item.mode !== 'video' && cfg.included;
        ui.mute.textContent = cfg.muted ? 'Reactivar audio' : 'Silenciar';
        ui.pause.textContent = item.paused ? 'Reanudar conexión' : 'Desconectar temporalmente';
        for (const control of ['start', 'stop', 'status']) {
            ui[control].disabled = !online || !valid || !item.online || card.pending;
        }
        ui.reconnect.disabled = !online || !valid || (!item.online && !item.paused) || card.pending;
        ui.pause.disabled = !online || !valid || !item.device_id || card.pending;
        ui.mute.disabled = !online || !valid || card.pending;
        ui.start.disabled ||= item.paused;
        ui.copy.disabled = !valid;
        ui.revoke.disabled = !online || !valid || card.pending;
        ui.renew.disabled = !online || card.pending;
        ui.latency.textContent = [card.rtt || 'RTT ICE sin medición', connected && card.quality].filter(Boolean).join(' · ');
        ui.history.textContent = item.history.map(event =>
            new Date(event.at * 1000).toLocaleString('es') + ' · ' + historyLabels[event.status]).join(' / ');
        ui.message.textContent = [card.error, item.capture_error, item.result?.message,
            valid && (item.host !== card.host || (item.port || 8767) !== card.port) ? 'La dirección anterior del QR debe seguir resolviendo a este equipo. Renueva si dejó de ser accesible.' : '',
            live && audio?.state !== 'running' ? 'Pulsa Activar micrófono o Monitorizar para habilitar el audio en Cinema Recorder.' : '',
        ].filter(Boolean).join(' · ');
    }

    async function refreshPeer(card, pollStarted) {
        const item = card.item;
        if (item.lifecycle !== 'valid' || !item.online || item.paused) {
            closePeer(card);
            return;
        }
        const peer = card.peer;
        if (peer && (['failed', 'closed'].includes(peer.connectionState) ||
            (card.epoch && card.epoch !== item.epoch && pollStarted >= card.offerAcceptedAt) ||
            (peer.connectionState !== 'connected' && performance.now() > card.connectBy))) {
            closePeer(card);
            card.error = 'Transporte WebRTC interrumpido. Comprueba la red local.';
            card.retryAt = performance.now() + 1000;
        }
        if (!card.peer) {
            negotiate(card);
            return;
        }
        if (card.pollingPeer === peer) return;
        card.pollingPeer = peer;
        try {
            if (item.answer && item.epoch === card.epoch && peer.signalingState === 'have-local-offer') {
                await peer.setRemoteDescription(item.answer);
            }
            if (card.peer !== peer) return;
            if (peer.connectionState === 'connected') {
                await measureTransport(card, peer);
                if (card.peer !== peer) return;
                if ((card.receiving || item.microphone_status !== 'capturing') &&
                    (card.videoReceiving || item.camera_status !== 'capturing')) {
                    card.captureWait = 0;
                    card.error = '';
                } else {
                    card.captureWait ||= performance.now();
                    if (performance.now() - card.captureWait > 6000) {
                        throw Error('El teléfono confirmó captura, pero falta señal de una pista. Reconectando.');
                    }
                }
            }
        } catch (error) {
            if (card.peer === peer) {
                card.error = error.message;
                closePeer(card);
                card.retryAt = performance.now() + 1000;
            }
        } finally {
            if (card.pollingPeer === peer) card.pollingPeer = null;
        }
        route(card);
    }

    for (const [mode, {button}] of groups) {
        button.onclick = async () => {
            if (!online || adding) return;
            button.disabled = adding = true;
            addError = '';
            try { await api('/add', {mode}); }
            catch (error) { addError = 'No se pudo generar el QR. ' + error.message; }
            finally { adding = false; wake?.(); }
        };
    }

    retry.hidden = false;
    retry.onclick = () => {
        if (cloud && !cloudCode && !operatorToken) { $('wabCloudCode').focus(); return; }
        retry.disabled = true;
        status.textContent = 'Comprobando el servicio WAB…';
        if (recovering) wake?.();
        else recover();
    };

    window.addEventListener('pagehide', () => {
        closed = true;
        wake?.();
        for (const card of cards.values()) closePeer(card);
    });
    window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });

    setInterval(() => {
        qrCenter?.closeExpired();
        for (const card of cards.values()) {
            if (card.peer && (performance.now() >= card.deadline || performance.now() - lastPoll >= 8000)) closePeer(card);
            route(card);
            const node = nodes[card.key], canvas = card.ui.wave, context = canvas.getContext('2d');
            context.clearRect(0, 0, canvas.width, canvas.height);
            let peak = 0;
            if (card.receiving && card.item.microphone_status === 'capturing' && node && audio.state === 'running') {
                node.analyser.getFloatTimeDomainData(node.buf);
                context.beginPath();
                node.buf.forEach((value, index) => {
                    peak = Math.max(peak, Math.abs(value));
                    const x = index * canvas.width / (node.buf.length - 1);
                    const y = (1 - value) * canvas.height / 2;
                    if (index === 0) context.moveTo(x, y); else context.lineTo(x, y);
                });
                context.strokeStyle = '#45e3cb';
                context.stroke();
            }
            card.ui.level.value = Math.max(-60, 20 * Math.log10(peak));
            render(card);
        }
    }, 150);

    let blockedByPolicy = false;
    document.addEventListener('securitypolicyviolation', event => {
        if (event.effectiveDirective === 'connect-src' && event.blockedURI.startsWith(base)) blockedByPolicy = true;
    });

    async function connectionFailure(stage, error) {
        const prefix = `${stage} · ${base}`;
        if (error.status === 409) return prefix + ' · Otra sesión ocupa el receptor. Cierra la otra pestaña y espera a que venza su reserva.';
        if (error.status === 403) return prefix + ' · ' + error.message;
        if (blockedByPolicy) return prefix + ' · La política connect-src de esta página bloqueó el acceso. Abre Cinema Recorder directamente.';
        if (cloud && (error instanceof TypeError || error.name === 'TimeoutError')) {
            for (const name of ['loopback-network', 'local-network-access']) {
                const permission = await navigator.permissions?.query({name}).catch(() => null);
                if (permission?.state === 'denied') {
                    return prefix + ' · Chrome bloqueó el acceso local. Permítelo en la configuración del sitio y pulsa Reintentar.';
                }
            }
            return prefix + ' · El navegador no pudo leer la respuesta. Abre «Diagnóstico del servicio» para comprobar '
                + 'si WAB está activo y autoriza exactamente ' + location.origin
                + '. Chrome muestra si falló CORS o la conexión en DevTools → Red.';
        }
        return prefix + ' · ' + error.message;
    }

    async function recover() {
        if (recovering) return;
        recovering = true;
        status.textContent = 'Comprobando el servicio WAB…';
        while (!closed && (!cloud || cloudCode || operatorToken)) {
            let stage = '/health';
            try {
                if (!supportedModes.length) {
                    const health = await fetch(base + '/health', {
                        cache: 'no-store', signal: AbortSignal.timeout(cloud ? 15000 : 3500),
                        redirect: 'error', ...(cloud ? {targetAddressSpace: 'loopback'} : {}),
                    });
                    if (!health.ok) throw Error('HTTP ' + health.status);
                    const capabilities = await health.json();
                    if (capabilities.service !== 'CAPTIA WAB' || capabilities.version !== 4) {
                        throw Error('El puerto no responde como CAPTIA WAB 4.0. Identifica el proceso y arranca WAB 4.0.');
                    }
                    if (cloud && Array.isArray(capabilities.cloud_origins) && !capabilities.cloud_origins.includes(location.origin)) {
                        throw Error('Reinicia WAB con -CloudOrigin ' + location.origin);
                    }
                    supportedModes = capabilities.modes || ['audio'];
                }
                if (!operatorToken) {
                    stage = '/bootstrap';
                    const submittedCode = cloudCode;
                    try {
                        operatorToken = (await api('/bootstrap', cloud ? {code: submittedCode} : {})).token;
                    } catch (error) {
                        if (error.status !== 403 || submittedCode === cloudCode) throw error;
                        // A corrected code was entered while the previous attempt was in flight.
                        continue;
                    }
                    if (!operatorToken) throw Error('WAB no entregó una credencial de operador');
                    if (cloud) {
                        operatorSession(operatorToken);
                        cloudCode = '';
                    }
                }
                stage = '/list';
                const known = Object.fromEntries([...cards].map(([id, card]) => [id, card.item.session_id]));
                const started = performance.now();
                const list = await api('/list', {known});
                if (closed) break;
                online = true;
                if (cloud) $('wabStartStatus').textContent = 'WAB local autorizado.';
                lastPoll = performance.now();
                if (boot !== list.boot) for (const card of cards.values()) closePeer(card);
                boot = list.boot;
                slots = list.slots;
                const ordered = list.items.sort((a, b) => a.audio_configuration.position - b.audio_configuration.position ||
                    (a.slot_created_at || a.created_at) - (b.slot_created_at || b.created_at) ||
                    a.microphone_id.localeCompare(b.microphone_id));
                const currentIds = new Set(ordered.map(item => item.microphone_id));
                for (const [id, card] of cards) {
                    if (currentIds.has(id)) continue;
                    closePeer(card);
                    card.item.lifecycle = 'revoked';
                    updateCameraSources(card);
                    card.panel.remove();
                    cards.delete(id);
                }
                const counts = {audio: 0, video: 0, audiovisual: 0};
                ordered.forEach(item => {
                    item.mode ||= 'audio';
                    const index = counts[item.mode]++;
                    const card = cards.get(item.microphone_id) || addCard(item);
                    if (card.item.session_id !== item.session_id) closePeer(card);
                    else item.qr ||= card.item.qr;
                    card.item = item;
                    card.host = list.host;
                    card.port = list.port;
                    card.deadline = started + (item.expires_at - list.now) * 1000;
                    const container = groups.get(item.mode).devices;
                    if (container.children[index] !== card.panel) container.insertBefore(card.panel, container.children[index] || null);
                    refreshPeer(card, started).catch(error => { card.error = error.message; });
                    render(card);
                });
                const full = list.items.filter(item => item.lifecycle === 'valid').length >= slots;
                for (const [mode, {button}] of groups) {
                    button.disabled = adding || full || !supportedModes.includes(mode);
                    button.title = full ? 'Revoca o renueva una vinculación existente para reutilizar un espacio.'
                        : supportedModes.includes(mode) ? '' : 'Actualiza el servicio local a WAB 4.0.';
                }
                status.textContent = (list.items.length
                    ? `WAB 4.0 conectado · ${list.items.length} de ${slots} espacios configurados`
                    : 'WAB 4.0 conectado · Disponible para vincular teléfonos') + (addError ? ' · ' + addError : '');
                const running = [...cards.values()].filter(card => card.peer?.connectionState === 'connected').length;
                diagnostic(`Servidor HTTPS ${list.host}:${list.port} · ${running} transportes conectados · Mezclador ${audio?.state || 'sin inicializar'} · Grabador ${rec?.state || 'inactivo'}${fault ? ' · ' + fault : ''}`);
            } catch (error) {
                if (error.status === 403) {
                    operatorToken = null;
                    if (cloud) {
                        operatorSession(null);
                        cloudCode = '';
                    }
                }
                if (error.status !== 409) supportedModes = [];
                online = false;
                for (const card of cards.values()) closePeer(card);
                for (const {button} of groups.values()) button.disabled = true;
                status.textContent = error.status === 409 ? 'Esperando la sesión receptora WAB…' : cloud ?
                    'Sin señalización WAB. Revisa el diagnóstico.' :
                    'Servicio WAB no disponible. Pulsa Iniciar servicio WAB.';
                const detail = await connectionFailure(stage, error);
                if (cloud) $('wabStartStatus').textContent = detail;
                diagnostic(detail, true);
            }
            if (closed || (cloud && !cloudCode && !operatorToken)) break;
            retry.disabled = online;
            await new Promise(resolve => {
                const timer = setTimeout(() => wake(), online ? 650 : 1500);
                wake = () => { clearTimeout(timer); wake = null; resolve(); };
            });
        }
        recovering = false;
        retry.disabled = false;
    }

    if (!cloud || operatorToken) recover();
})();
