'use strict';

async function checkService() {
    const status = document.getElementById('wabStatus');
    try {
        const response = await fetch('/health', {cache: 'no-store', signal: AbortSignal.timeout(3500)});
        if (!response.ok) throw Error('HTTP ' + response.status);
        const {version, host, port, slots} = await response.json();
        status.textContent = `Señalización WAB ${version} disponible · HTTPS https://${host}:${port}/ · ${slots} espacios configurables`;
    } catch (error) {
        status.textContent = 'Servicio WAB inaccesible. ' + error.message;
    }
}

document.getElementById('wabRefresh').onclick = checkService;
checkService();
