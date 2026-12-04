'use strict';

/* global $, jsQR, active, busy, streams, download */
window.captiaQr = (() => {
    const dialog = $('qrScanner');
    const preview = $('qrPreview');
    const large = $('qrLarge');
    const video = $('qrVideo');
    const camera = $('qrCamera');
    const file = $('qrFile');
    const result = $('qrResult');
    const feedback = $('qrScanStatus');
    const frame = document.createElement('canvas');
    const pixels = frame.getContext('2d', {willReadFrequently: true});
    let stream, timer, request = 0, pending = false, shown;
    let recognize = () => false;
    const native = (async () => {
        try {
            if (window.BarcodeDetector && (await BarcodeDetector.getSupportedFormats()).includes('qr_code')) {
                return new BarcodeDetector({formats: ['qr_code']});
            }
        } catch { /* Use the bundled decoder. */ }
        return null;
    })();

    function stopCamera() {
        request++;
        clearTimeout(timer);
        stream?.getTracks().forEach(track => track.stop());
        stream = null;
        video.srcObject = null;
        video.hidden = true;
    }

    async function cameras(selected = camera.value) {
        const devices = await navigator.mediaDevices?.enumerateDevices() || [];
        camera.replaceChildren(new Option('Predeterminada', ''));
        devices.filter(device => device.kind === 'videoinput' && device.deviceId).forEach((device, index) => {
            camera.add(new Option(device.label || 'Cámara ' + (index + 1), device.deviceId));
        });
        if ([...camera.options].some(option => option.value === selected)) camera.value = selected;
    }

    async function decode(source) {
        const detector = await native;
        if (detector) {
            try {
                const match = (await detector.detect(source))[0];
                if (match) return match.rawValue;
            } catch { /* Try the same frame with jsQR. */ }
        }
        if (!window.jsQR) {
            if (detector) return;
            throw Error('El decodificador local no está disponible.');
        }
        const width = source.videoWidth || source.width;
        const height = source.videoHeight || source.height;
        const scale = Math.min(1, 1600 / Math.max(width, height));
        frame.width = Math.max(1, Math.round(width * scale));
        frame.height = Math.max(1, Math.round(height * scale));
        pixels.fillStyle = '#fff';
        pixels.fillRect(0, 0, frame.width, frame.height);
        pixels.drawImage(source, 0, 0, frame.width, frame.height);
        const image = pixels.getImageData(0, 0, frame.width, frame.height);
        try { return jsQR(image.data, image.width, image.height)?.data; }
        finally { frame.width = frame.height = 1; }
    }

    function display(value) {
        stopCamera();
        result.value = value;
        try {
            const url = new URL(value);
            // Reject control characters before the URL parser can normalize them.
            // eslint-disable-next-line no-control-regex
            if (!/^https?:\/\//i.test(value) || /[\s\u0000-\u001f\u007f\\]/u.test(value) ||
                !['https:', 'http:'].includes(url.protocol) || url.username || url.password) throw Error();
            feedback.textContent = url.protocol === 'https:' && url.pathname === '/' && !url.search &&
                /^#[a-f0-9]{32}\.[a-f0-9]{64}$/.test(url.hash) && recognize(value)
                ? 'Vinculación vigente y reconocida por CAPTIA.'
                : 'Enlace web detectado. Vinculación CAPTIA sin verificar.';
        } catch {
            feedback.textContent = 'El QR contiene texto o un enlace no permitido.';
        }
    }

    async function scan(ticket) {
        if (ticket !== request) return;
        try {
            const value = video.readyState >= 2 && await decode(video);
            if (ticket !== request) return;
            if (value) return display(value);
            timer = setTimeout(() => scan(ticket), 260);
        } catch {
            if (ticket !== request) return;
            stopCamera();
            feedback.textContent = 'No se pudo leer la cámara.';
        }
    }

    function cameraConflict() {
        return active() || busy || ['cam1', 'cam2'].some(key =>
            streams[key]?.getVideoTracks().some(track => track.readyState === 'live'));
    }

    async function startCamera() {
        stopCamera();
        result.value = '';
        if (cameraConflict()) {
            feedback.textContent = 'Detén la grabación y desactiva las cámaras de Cinema Recorder para usar la webcam. Puedes importar una imagen.';
            return;
        }
        if (pending) return;
        if (!navigator.mediaDevices?.getUserMedia) {
            feedback.textContent = 'La cámara requiere Cinema Recorder en localhost o 127.0.0.1.';
            return;
        }
        const ticket = request;
        pending = true;
        $('qrAllowCamera').disabled = camera.disabled = true;
        feedback.textContent = 'Esperando permiso del navegador…';
        try {
            const deviceId = camera.value;
            const granted = await navigator.mediaDevices.getUserMedia({
                audio: false, video: {width: {ideal: 960}, ...(deviceId && {deviceId: {exact: deviceId}})},
            });
            if (ticket !== request || !dialog.open || cameraConflict()) {
                granted.getTracks().forEach(track => track.stop());
                if (ticket === request) feedback.textContent = 'La cámara de Cinema Recorder está ocupada.';
                return;
            }
            stream = granted;
            const track = granted.getVideoTracks()[0];
            track.addEventListener('ended', () => {
                if (ticket !== request) return;
                stopCamera();
                feedback.textContent = 'La cámara se desconectó.';
            });
            video.srcObject = stream;
            video.hidden = false;
            await video.play();
            if (ticket !== request) return;
            void cameras(track.getSettings().deviceId).catch(() => {});
            feedback.textContent = 'Enfoca el código QR.';
            void scan(ticket);
        } catch (error) {
            if (ticket !== request) return;
            stopCamera();
            feedback.textContent = error.name === 'NotAllowedError'
                ? 'Permiso de cámara denegado. Puedes importar una imagen.' : 'No se pudo activar la cámara seleccionada.';
        } finally {
            pending = false;
            $('qrAllowCamera').disabled = camera.disabled = false;
        }
    }

    function openScanner() {
        if (dialog.open) return;
        feedback.textContent = 'Importa una imagen o autoriza la cámara.';
        dialog.showModal();
        void cameras().catch(() => {});
    }

    $('qrOpenScanner').onclick = openScanner;
    $('qrAllowCamera').onclick = startCamera;
    camera.onchange = () => { if (stream) void startCamera(); };
    $('qrCloseScanner').onclick = () => dialog.close();
    dialog.addEventListener('close', () => { stopCamera(); result.value = file.value = ''; });
    file.onchange = async () => {
        const image = file.files[0];
        file.value = '';
        if (!image) return;
        stopCamera();
        const ticket = request;
        result.value = '';
        feedback.textContent = 'Leyendo imagen en este dispositivo…';
        let bitmap, objectUrl;
        try {
            if (image.size > 20 * 1024 ** 2) throw Error();
            let source;
            if (image.type === 'image/svg+xml') {
                objectUrl = URL.createObjectURL(image);
                source = new Image();
                source.src = objectUrl;
                await source.decode();
            } else {
                source = bitmap = await createImageBitmap(image);
            }
            const value = await decode(source);
            if (!dialog.open || ticket !== request) return;
            if (value) display(value);
            else feedback.textContent = 'No se encontró un código QR en la imagen.';
        } catch {
            if (dialog.open && ticket === request) feedback.textContent = 'No se pudo leer la imagen. Usa JPG o PNG de hasta 20 MB.';
        } finally {
            bitmap?.close();
            if (objectUrl) URL.revokeObjectURL(objectUrl);
        }
    };
    window.addEventListener('pagehide', stopCamera);
    if (new URLSearchParams(location.search).get('qr') === 'scan') openScanner();

    function svgBlob(source) {
        const prefix = 'data:image/svg+xml;base64,';
        if (!source.startsWith(prefix)) throw Error('Formato del QR original no compatible.');
        const bytes = Uint8Array.from(atob(source.slice(prefix.length)), char => char.charCodeAt(0));
        return new Blob([bytes], {type: 'image/svg+xml'});
    }

    async function raster(source, type) {
        const image = new Image();
        image.src = source;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 2048;
        const context = canvas.getContext('2d', {alpha: false});
        context.fillStyle = '#fff';
        context.fillRect(0, 0, 2048, 2048);
        context.drawImage(image, 0, 0, 2048, 2048);
        return new Promise((resolve, reject) => canvas.toBlob(
            blob => blob ? resolve(blob) : reject(Error('No se pudo exportar el QR.')), type, 0.98,
        ));
    }

    $('qrClosePreview').onclick = () => preview.close();
    preview.addEventListener('close', () => {
        if (preview.open) return;
        if (document.fullscreenElement === large) void document.exitFullscreen().catch(() => {});
        large.removeAttribute('src');
        shown = null;
    });

    async function print(source, current) {
        const sheet = document.createElement('iframe');
        sheet.title = 'Impresión del QR de vinculación';
        sheet.style.cssText = 'position:fixed;right:0;bottom:0;width:1px;height:1px;border:0';
        document.body.append(sheet);
        try {
            const doc = sheet.contentDocument;
            doc.title = sheet.title;
            const image = doc.createElement('img');
            image.style.width = '95mm';
            image.alt = 'QR de vinculación';
            image.src = source;
            doc.body.append(image);
            await image.decode();
            if (current()) sheet.contentWindow.print();
        } finally { sheet.remove(); }
    }

    function bind(card, valid) {
        const ui = card.ui;
        ui.qrActions.addEventListener('click', async event => {
            const action = event.target.closest('button')?.dataset.qrAction;
            const {qr, session_id: session} = card.item;
            const current = () => valid() && card.item.session_id === session;
            if (!action || !qr || !current()) return;
            const name = 'CAPTIA-WAB-' + card.item.microphone_id.slice(0, 8);
            ui.qrStatus.textContent = '';
            try {
                if (['capture', 'full'].includes(action)) {
                    shown = current;
                    large.src = qr;
                    preview.classList.toggle('qr-full', action === 'full');
                    preview.showModal();
                    if (action === 'full' && large.requestFullscreen) {
                        void large.requestFullscreen().catch(() => {});
                    }
                } else if (action === 'print') {
                    await print(qr, current);
                } else if (action === 'copy') {
                    await navigator.clipboard.write([new ClipboardItem({
                        'image/png': raster(qr, 'image/png').then(blob => {
                            if (!current()) throw Error();
                            return blob;
                        }),
                    })]);
                    ui.qrStatus.textContent = 'Imagen copiada.';
                } else {
                    const blob = action === 'svg' ? svgBlob(qr) :
                        await raster(qr, action === 'jpg' ? 'image/jpeg' : 'image/png');
                    if (current()) download(blob, name + '.' + action);
                }
            } catch {
                ui.qrStatus.textContent = 'No se pudo completar la acción del QR.';
            }
        });
    }

    window.captiaQrCameraBusy = () => pending || Boolean(stream);
    return {
        bind,
        setRecognizer: callback => { recognize = callback; },
        closeExpired: () => { if (preview.open && shown && !shown()) preview.close(); },
    };
})();
