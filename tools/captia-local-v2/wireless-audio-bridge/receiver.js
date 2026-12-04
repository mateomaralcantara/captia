'use strict';

async function checkService() {
    const status = document.getElementById('wabStatus');
    try {
        const response = await fetch('/health', {cache: 'no-store', signal: AbortSignal.timeout(3500)});
        if (!response.ok) throw Error('HTTP ' + response.status);
        const {release, version, host, port, slots, cloud_origins: origins} = await response.json();
        status.textContent = `Señalización WAB ${release || version} disponible · HTTPS https://${host}:${port}/ · ${slots} espacios configurables`;
        document.getElementById('wabOrigins').textContent = origins?.length
            ? 'Orígenes Cloud autorizados: ' + origins.join(', ')
            : 'WAB arrancó sin orígenes Cloud. Reinicia con -CloudOrigin y el origen HTTPS de Cinema Recorder.';
        document.getElementById('wabOrigins').hidden = false;
    } catch (error) {
        document.getElementById('wabOrigins').hidden = true;
        status.textContent = 'Servicio WAB inaccesible. ' + error.message;
    }
}

document.getElementById('wabRefresh').onclick = checkService;
checkService();
