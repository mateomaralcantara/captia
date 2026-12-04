'use strict';

/* exported wabPost, wabGather */
const wabDelay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function wabPost(base, path, data, credential, targetAddressSpace) {
    const response = await fetch(base + path, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            ...(credential ? {Authorization: 'Bearer ' + credential} : {}),
        },
        body: JSON.stringify(data),
        cache: 'no-store',
        redirect: 'error',
        ...(targetAddressSpace ? {targetAddressSpace} : {}),
        signal: AbortSignal.timeout(3500),
    });
    const result = await response.json().catch(() => null);
    if (!response.ok) {
        const error = new Error(result?.error || `Señalización ${path}: HTTP ${response.status}`);
        error.status = response.status;
        throw error;
    }
    if (!result) throw Error(`Respuesta de señalización inválida en ${path}`);
    return result;
}

async function wabGather(peer) {
    const deadline = performance.now() + 5000;
    while (peer.iceGatheringState !== 'complete' && performance.now() < deadline) {
        if (peer.signalingState === 'closed') throw Error('Negociación cancelada');
        await wabDelay(100);
    }
    if (peer.iceGatheringState !== 'complete') throw Error('ICE no completado. Comprueba la red local.');
}
