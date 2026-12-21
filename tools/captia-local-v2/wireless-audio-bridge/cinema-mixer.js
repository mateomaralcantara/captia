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
    $('proAudioRate').textContent = (audio.sampleRate / 1000) + ' kHz · mezcla local';
    mixGain.connect(mixAnalyser).connect(scale).connect(limiter).connect(master);
    $('mixCompressor').onchange = routeCompressor;
    $('mixMaster').oninput = () => { mixGain.gain.value = Number($('mixMaster').value) / 100; syncProMaster(); };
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
    source.connect(gain);
    analyser.connect(recordGate);
    analyser.connect(monitorGate).connect(mixMonitorBus);
    nodes[key] = {source, gain, analyser, recordGate, monitorGate, buf: new Float32Array(analyser.fftSize)};
    attachProAudio(key, stream);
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
const spectrumBins = new Float32Array(1024);
const spectrumRanges = [60,120,250,500,1000,2000,4000,8000,12000];
setInterval(() => {
    if (!mixAnalyser || audio.state !== 'running') return;
    mixAnalyser.getFloatTimeDomainData(mixSamples);
    const peak = mixSamples.reduce((max, value) => Math.max(max, Math.abs(value)), 0);
    const db = 20 * Math.log10(Math.max(peak, 0.001));
    $('mixMeter').value = db;
    $('mixPeak').textContent = db.toFixed(1) + ' dBFS' + (peak >= 0.98 ? ' · límite de picos alcanzado' : '');
    $('proMasterMeter').value = Math.max(-60, Math.min(0, db));
    if($('proSpectrum').open){
        mixAnalyser.getFloatFrequencyData(spectrumBins);
        const width=audio.sampleRate/mixAnalyser.fftSize;
        for(const meter of $('proSpectrum').querySelectorAll('meter')){
            const index=Number(meter.dataset.band), lo=index===0?0:spectrumRanges[index-1], hi=spectrumRanges[index];
            let max=-100;for(let i=Math.ceil(lo/width);i<Math.min(spectrumBins.length,Math.ceil(hi/width));i++)max=Math.max(max,spectrumBins[i]);
            meter.value=Math.max(-90,Math.min(0,max));
        }
    }
    $('proMasterStatus').textContent = db.toFixed(1) + ' dBFS' + (peak >= 0.98 ? ' · protección de picos activa' : '');
}, 100);


// Audio Console PRO: the original input gain, WAB record/monitor gates and ISO
// remain authoritative. A separate programme gate owns console mute/solo.
const proChannels = new Map();
const proPlayers = new Map();
const proLegacyBands = [60, 120, 250, 500, 2000, 4000, 12000];
const proBands = [60, 90, 120, 250, 500, 1000, 2000, 4000, 8000, 12000];
const proDb = value => 20 * Math.log10(Math.max(0.000001, value));
const proLin = db => Math.pow(10, db / 20);
const proFmt = db => (db > 0 ? '+' : '') + db.toFixed(1) + ' dB';
function proSmooth(param, value, time = .018) {
    const now = audio.currentTime;
    param.cancelScheduledValues(now);
    param.setTargetAtTime(value, now, time);
}
function proTitle(key, stream) {
    if (key === 'mic') return 'Micrófono principal';
    if (key === 'screen') return 'Audio compartido';
    if (key === 'pro-music') return 'Música';
    if (key === 'pro-effect') return 'Efectos';
    if (key.startsWith('wab-')) return 'WAB · ' + key.slice(-8);
    return stream.getAudioTracks()[0]?.label || 'Entrada adicional';
}
function proRoute(p) {
    // Only rebuild our own serial chain. Keep the legacy monitor and ISO routes.
    for (const stage of [p.node.gain, p.hp, ...p.eq, p.compressor, p.deessAnalyser, p.deessFilter, p.fader, p.pan].filter(Boolean)) stage.disconnect();
    const chain = [p.node.gain, ...(p.highpass ? [p.hp] : []),
        ...(p.eqOn ? p.eq : []), ...(p.deessOn ? [p.deessAnalyser,p.deessFilter] : []), ...(p.compOn ? [p.compressor] : []),
        p.fader, ...(p.pan && p.panOn ? [p.pan] : []), p.node.analyser];
    for (let i = 0; i < chain.length - 1; i++) chain[i].connect(chain[i + 1]);
}
function proProgramme() {
    const anySolo = [...proChannels.values()].some(p => p.solo && !p.mute);
    for (const [key, p] of proChannels) {
        const pass = !p.mute && (!anySolo || p.solo) && (!$('voiceOnly').checked || key === $('voiceTarget').value);
        p.programEnabled = pass;
        if ($('voiceOnly').checked && key!==$('voiceTarget').value) {
            p.program.gain.cancelScheduledValues(audio.currentTime);p.program.gain.setValueAtTime(0,audio.currentTime);
        } else proSmooth(p.program.gain, Number(pass));
        p.ui.mute.setAttribute('aria-pressed', String(p.mute));
        p.ui.solo.setAttribute('aria-pressed', String(p.solo));
        p.ui.state.textContent = p.mute ? 'MUTE programa' : !pass ? 'Excluido del programa' : p.node.recordGate.gain.value ? 'En programa' : 'No incluido';
    }
}
function proSetDb(p, db) {
    proSmooth(p.fader.gain, proLin(db));
    p.ui.db.textContent = proFmt(db);
}
function proPreset(p, value) {
    const presets = {
        flat: {eq: [0,0,0,0,0,0,0], hp:false, comp:false, threshold:-18, ratio:3},
        voz: {eq: [-2,0,-2,-1,2,2,1], hp:true, comp:true, threshold:-20, ratio:3},
        podcast: {eq: [-2,0,-2,0,2,1,0], hp:true, comp:true, threshold:-22, ratio:3},
        narracion: {eq: [-2,1,-1,0,1,1,0], hp:true, comp:true, threshold:-20, ratio:2.5},
        musica: {eq: [0,0,0,0,0,0,0], hp:false, comp:false, threshold:-18, ratio:3},
    };
    const cfg = presets[value];
    if (!cfg) return;
    p.ui.hp.checked = p.highpass = cfg.hp;
    p.ui.eqOn.checked = p.eqOn = cfg.eq.some(Boolean);
    p.ui.compOn.checked = p.compOn = cfg.comp;
    p.ui.threshold.value = cfg.threshold;
    p.ui.ratio.value = cfg.ratio;
    p.ui.attack.value = 10;
    p.ui.release.value = 150;
    p.ui.cutoff.value = 80;
    p.eq.forEach((filter, i) => {
        const gain=cfg.eq[proLegacyBands.indexOf(proBands[i])] ?? 0;
        p.eqInputs[i].value = gain;
        proSmooth(filter.gain, gain);
        if(p.qInputs[i]) {p.qInputs[i].value=1;p.qInputs[i].oninput();}
    });
    p.ui.deessOn.checked=p.deessOn=false;
    p.ui.deessAmount.value=4;
    proUpdateFx(p);
}
function proUpdateFx(p) {
    proSmooth(p.hp.frequency, Number(p.ui.cutoff.value));
    proSmooth(p.compressor.threshold, Number(p.ui.threshold.value));
    proSmooth(p.compressor.ratio, Number(p.ui.ratio.value));
    proSmooth(p.compressor.attack, Number(p.ui.attack.value)/1000);
    proSmooth(p.compressor.release, Number(p.ui.release.value)/1000);
    p.ui.fxReadout.textContent = 'HP ' + p.ui.cutoff.value + ' Hz · comp ' + p.ui.threshold.value + ' dB / ' + p.ui.ratio.value + ':1 · ' + p.ui.attack.value + '/' + p.ui.release.value + ' ms';
    proRoute(p);
}
const proProfileFields=['fader','pan','hp','cutoff','eqOn','compOn','threshold','ratio','attack','release','deessOn','deessAmount'];
function proCaptureProfile(p){
    return {controls:Object.fromEntries(proProfileFields.map(k=>[k,p.ui[k].type==='checkbox'?p.ui[k].checked:p.ui[k].value])),
        eq:p.eqInputs.map(x=>x.value),eqHz:[...proBands],q:p.qInputs.map(x=>x?.value??null)};
}
function proApplyProfile(p,s){
    for(const k of proProfileFields){
        if(!Object.hasOwn(s.controls||{},k))continue;
        const el=p.ui[k],v=s.controls[k];
        if(el.type==='checkbox')el.checked=v===true;else if(Number.isFinite(Number(v)))el.value=String(v);
        el.dispatchEvent(new Event('input'));el.dispatchEvent(new Event('change'));
    }
    const hz=Array.isArray(s.eqHz)?s.eqHz:proLegacyBands;
    p.eqInputs.forEach((el,i)=>{
        const ix=hz.indexOf(proBands[i]),value=s.eq?.[ix];
        el.value=Number.isFinite(Number(value))&&value!=null?String(value):'0';el.dispatchEvent(new Event('input'));
        const q=p.qInputs[i], qValue=s.q?.[ix];
        if(q){q.value=Number.isFinite(Number(qValue))&&qValue!=null?String(qValue):'1';q.dispatchEvent(new Event('input'));}
    });
}
const proProfileKey='captia-audio-profiles-v1';
function proProfiles(){
    const data=JSON.parse(localStorage.getItem(proProfileKey)||'[]');
    return Array.isArray(data)?data.filter(x=>x&&typeof x.name==='string'&&x.settings):[];
}
function proRefreshProfiles(){
    for(const p of proChannels.values()){
        const selected=p.ui.profileSelect.value;
        p.ui.profileSelect.replaceChildren(new Option('Selecciona perfil',''));
        try{for(const row of proProfiles())p.ui.profileSelect.add(new Option(row.name,row.name));p.ui.profileSelect.value=selected;}
        catch(e){p.ui.profileStatus.textContent='No se pudo leer perfiles: '+e.message;}
    }
}
function attachProAudio(key, stream) {
    const node = nodes[key];
    const card = document.createElement('article');
    card.className = 'pro-channel';
    card.dataset.audioKey = key;
    card.innerHTML = '<h3 data-pro="title"></h3><p data-pro="state" class="muted"></p>' +
        '<div class="pro-levels"><label>Pico <meter data-pro="peak" min="-60" max="0" low="-30" high="-6" optimum="-18" value="-60"></meter></label>' +
        '<label>RMS <meter data-pro="rms" min="-60" max="0" low="-35" high="-9" optimum="-20" value="-60"></meter></label>' +
        '<span data-pro="readout" class="pro-value">Sin señal</span></div>' +
        '<label>Fader <output data-pro="db" class="pro-value">0.0 dB</output><input data-pro="fader" type="range" min="-60" max="6" step=".5" value="0"></label>' +
        '<div class="row"><button data-pro="mute" type="button" aria-pressed="false" title="Silencia el programa, no el ISO ni el monitor">MUTE</button>' +
        '<button data-pro="solo" type="button" aria-pressed="false" title="Aísla en la mezcla de programa">SOLO</button><button data-pro="reset" type="button">0 dB</button></div>' +
        '<label>Panorama <output data-pro="panValue">Centro</output><input data-pro="pan" type="range" min="-1" max="1" step=".05" value="0"></label>' +
        '<details class="pro-effects"><summary>Ecualización y dinámica</summary>' +
        '<label>Preset <select data-pro="preset"><option value="flat">Neutro</option><option value="voz">Locutor</option><option value="podcast">Podcast</option><option value="narracion">Audiolibro / narración</option><option value="musica">Música sin procesar</option></select></label>' +
        '<label><input data-pro="hp" type="checkbox"> Pasaaltos</label><label>Frecuencia (Hz)<input data-pro="cutoff" type="range" min="40" max="200" step="5" value="80"></label>' +
        '<label><input data-pro="eqOn" type="checkbox"> EQ de 10 bandas</label><div data-pro="bands"></div>' +
        '<label><input data-pro="deessOn" type="checkbox"> De-esser dinámico (aproximado)</label>' +
        '<label>Reducción máxima (dB)<input data-pro="deessAmount" type="range" min="1" max="9" step="1" value="4"></label><p data-pro="deessReadout" class="muted"></p>' +
        '<label><input data-pro="compOn" type="checkbox"> Compresor individual</label>' +
        '<label>Umbral (dB)<input data-pro="threshold" type="range" min="-40" max="0" step="1" value="-18"></label>' +
        '<label>Ratio<input data-pro="ratio" type="range" min="1" max="10" step=".5" value="3"></label>' +
        '<label>Ataque (ms)<input data-pro="attack" type="range" min="1" max="100" step="1" value="10"></label>' +
        '<label>Relajación (ms)<input data-pro="release" type="range" min="30" max="500" step="10" value="150"></label>' +
        '<p data-pro="fxReadout" class="muted"></p><p data-pro="reduction" class="muted"></p></details>' +
        '<details class="pro-effects"><summary>Perfiles de sonido</summary><label>Nombre<input data-pro="profileName" maxlength="60" placeholder="Ej. Hablando de IA"></label>' +
        '<button type="button" data-pro="profileSave">Guardar perfil</button><label>Perfiles guardados<select data-pro="profileSelect"></select></label>' +
        '<div class="row"><button type="button" data-pro="profileLoad">Aplicar</button><button type="button" data-pro="profileDelete">Eliminar</button></div><p data-pro="profileStatus" role="status" class="muted"></p></details>';
    const ui = Object.fromEntries([...card.querySelectorAll('[data-pro]')].map(e => [e.dataset.pro, e]));
    ui.title.textContent = proTitle(key, stream);
    const fader = audio.createGain(), program = audio.createGain(), duck = audio.createGain(), noiseGate = audio.createGain();
    const pan = typeof audio.createStereoPanner === 'function' ? audio.createStereoPanner() : null;
    const hp = audio.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 80; hp.Q.value = .707;
    const eq = proBands.map((frequency, i) => {
        const filter = audio.createBiquadFilter();
        filter.type = i === 0 ? 'lowshelf' : i === proBands.length-1 ? 'highshelf' : 'peaking';
        filter.frequency.value = frequency; filter.Q.value = 1; filter.gain.value = 0;
        return filter;
    });
    const compressor = audio.createDynamicsCompressor();
    compressor.threshold.value = -18; compressor.ratio.value = 3;
    compressor.attack.value = .01; compressor.release.value = .15; compressor.knee.value = 12;
    const deessAnalyser=audio.createAnalyser();deessAnalyser.fftSize=512;deessAnalyser.smoothingTimeConstant=.3;
    const deessFilter=audio.createBiquadFilter();deessFilter.type='highshelf';deessFilter.frequency.value=5500;
    const p = {node, card, ui, fader, program, duck, noiseGate, gateUntil:0, gateTarget:1, pan, hp, eq, compressor,
        deessAnalyser,deessFilter,deessOn:false,deessBins:new Float32Array(deessAnalyser.frequencyBinCount),qInputs:[],
        mute:false, solo:false, highpass:false, eqOn:false, compOn:false, panOn:false,
        programEnabled:true, eqInputs:[], rmsDb:-60, duckTarget:1};
    node.recordGate.connect(program).connect(noiseGate).connect(duck).connect(mixBus);
    proChannels.set(key, p);
    refreshVoiceTargets();
    proBands.forEach((hz, i) => {
        const label = document.createElement('label');
        const out = document.createElement('output'); out.textContent = '0 dB';
        const input = document.createElement('input');
        input.type='range'; input.min='-12'; input.max='12'; input.step='1'; input.value='0';
        label.append(hz + ' Hz · ', out, input); ui.bands.append(label); p.eqInputs.push(input);
        input.oninput = () => { out.textContent = input.value + ' dB'; proSmooth(eq[i].gain, Number(input.value)); };
        // Preset writes remain coherent with each displayed label.
        input.proOutput = out;
        if(i>0 && i<proBands.length-1){
            const q=document.createElement('input');q.type='range';q.min='.3';q.max='4';q.step='.1';q.value='1';
            const qLabel=document.createElement('label'), qOut=document.createElement('output');qOut.textContent='1.0';
            qLabel.append('Q '+hz+' Hz · ',qOut,q);qLabel.className='muted';ui.bands.append(qLabel);
            q.oninput=()=>{qOut.textContent=Number(q.value).toFixed(1);proSmooth(eq[i].Q,Number(q.value));};p.qInputs[i]=q;
        }
    });
    ui.fader.oninput = () => proSetDb(p, Number(ui.fader.value));
    ui.reset.onclick = () => { ui.fader.value = 0; ui.fader.oninput(); };
    ui.mute.onclick = () => { p.mute = !p.mute; proProgramme(); };
    ui.solo.onclick = () => { p.solo = !p.solo; proProgramme(); };
    ui.pan.disabled = !pan;
    ui.pan.oninput = () => {
        if (!pan) return;
        const value = Number(ui.pan.value);
        const wasOn = p.panOn;
        p.panOn = value !== 0;
        proSmooth(pan.pan, value);
        if (wasOn !== p.panOn) proRoute(p);
        ui.panValue.textContent = value === 0 ? 'Centro' : (value < 0 ? 'I ' : 'D ') + Math.round(Math.abs(value)*100) + '%';
    };
    for (const [field, prop] of [['hp','highpass'],['eqOn','eqOn'],['compOn','compOn'],['deessOn','deessOn']]) {
        ui[field].onchange = () => { p[prop] = ui[field].checked; proUpdateFx(p); };
    }
    for (const field of ['cutoff','threshold','ratio','attack','release']) {
        ui[field].oninput = () => {
            proSmooth(hp.frequency, Number(ui.cutoff.value));
            proSmooth(compressor.threshold, Number(ui.threshold.value));
            proSmooth(compressor.ratio, Number(ui.ratio.value));
            proSmooth(compressor.attack, Number(ui.attack.value)/1000);
            proSmooth(compressor.release, Number(ui.release.value)/1000);
            ui.fxReadout.textContent = 'HP ' + ui.cutoff.value + ' Hz · comp ' + ui.threshold.value + ' dB / ' + ui.ratio.value + ':1 · ' + ui.attack.value + '/' + ui.release.value + ' ms';
        };
    }
    ui.preset.onchange = () => {
        proPreset(p, ui.preset.value);
        for (const input of p.eqInputs) input.proOutput.textContent = input.value + ' dB';
    };
    ui.profileSave.onclick=()=>{
        if(active()||busy)return;
        try{
            const name=ui.profileName.value.trim();if(!name)throw Error('Escribe un nombre.');
            const rows=proProfiles(),index=rows.findIndex(x=>x.name===name);
            if(index>=0&&!confirm('¿Reemplazar el perfil '+name+'?'))return;
            if(index<0&&rows.length>=50)throw Error('Máximo 50 perfiles.');
            const row={name,settings:proCaptureProfile(p)};
            if(index<0)rows.push(row);else rows[index]=row;
            localStorage.setItem(proProfileKey,JSON.stringify(rows));proRefreshProfiles();ui.profileSelect.value=name;
            ui.profileStatus.textContent='Perfil guardado en este navegador.';
        }catch(e){ui.profileStatus.textContent=e.message;}
    };
    ui.profileLoad.onclick=()=>{
        if(active()||busy)return;
        try{const row=proProfiles().find(x=>x.name===ui.profileSelect.value);if(!row)throw Error('Selecciona un perfil.');
            proApplyProfile(p,row.settings);ui.profileName.value=row.name;ui.profileStatus.textContent='Perfil aplicado a esta entrada.';
        }catch(e){ui.profileStatus.textContent=e.message;}
    };
    ui.profileDelete.onclick=()=>{
        if(active()||busy)return;
        try{const name=ui.profileSelect.value;if(!name||!confirm('¿Eliminar '+name+'?'))return;
            localStorage.setItem(proProfileKey,JSON.stringify(proProfiles().filter(x=>x.name!==name)));proRefreshProfiles();ui.profileStatus.textContent='Perfil eliminado.';
        }catch(e){ui.profileStatus.textContent=e.message;}
    };
    proRefreshProfiles();
    proUpdateFx(p);
    $('proAudioChannels').append(card);
    $('proAudioEmpty').hidden = true;
    window.captiaApplyProjectChannel?.(key,p);
    proProgramme();
    updateVoiceGate();
}
function detachProAudio(key) {
    const p = proChannels.get(key);
    if (p) {
        for (const stage of [p.hp,...p.eq,p.compressor,p.deessAnalyser,p.deessFilter,p.fader,p.pan,p.program,p.duck,p.noiseGate].filter(Boolean)) stage.disconnect();
        p.card.remove();
        proChannels.delete(key);
        refreshVoiceTargets();
        $('proAudioEmpty').hidden = proChannels.size > 0;
        proProgramme();
    }
    const player = proPlayers.get(key);
    if (player?.element) {
        player.element.pause();
        player.element.removeAttribute('src');
        player.element.load();
        player.source?.disconnect();
        player.destination?.disconnect();
        if (player.url) URL.revokeObjectURL(player.url);
        player.element = player.source = player.destination = player.url = player.loadedFile = null;
        player.file.value = '';
        player.play.disabled = player.stop.disabled = player.remove.disabled = player.monitor.disabled = true;
        player.monitor.checked = false;
        player.play.textContent = 'Reproducir';
        player.name.textContent = 'Sin archivo';
    }
}
function syncProMaster() {
    const linear = Number($('mixMaster').value)/100;
    const db = proDb(linear);
    $('proMasterDb').value = Math.max(-60, Math.min(3.5, db));
    $('proMasterValue').textContent = linear === 0 ? 'Silencio' : proFmt(db);
}
$('proMasterDb').oninput = () => {
    $('mixMaster').value = 100 * proLin(Number($('proMasterDb').value));
    if (mixGain) $('mixMaster').oninput(); else syncProMaster();
};
$('proMasterReset').onclick = () => { $('proMasterDb').value = 0; $('proMasterDb').oninput(); };
$('proDuckAmount').oninput = () => { $('proDuckValue').textContent = $('proDuckAmount').value + ' dB'; };
syncProMaster();

for (const [key, title] of [['pro-music','Música de fondo'],['pro-effect','Efecto sonoro']]) {
    const box = document.createElement('article'); box.className = 'pro-channel';
    box.innerHTML = '<h3></h3><label>Archivo de audio<input type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a,.opus"></label>' +
        '<p data-player="name" class="muted">Sin archivo</p><div class="row"><button data-player="play" type="button" disabled>Reproducir</button>' +
        '<button data-player="stop" type="button" disabled>Detener</button><button data-player="remove" type="button" disabled>Retirar</button></div>' +
        '<label><input data-player="monitor" type="checkbox" disabled> Monitorizar con auriculares</label>' +
        '<label><input data-player="loop" type="checkbox"> Repetir</label>';
    box.querySelector('h3').textContent = title;
    const player = Object.fromEntries([...box.querySelectorAll('[data-player]')].map(e=>[e.dataset.player,e]));
    player.file = box.querySelector('input[type=file]');
    proPlayers.set(key, player); $('proAudioPlayers').append(box);
    player.file.onchange = async () => {
        const file = player.file.files[0];
        if (!file) return;
        if (active() || busy) { $('proPlayerStatus').textContent = 'Carga archivos fuera de una grabación activa.'; player.file.value=''; return; }
        if (file.size > 200*1024**2) { $('proPlayerStatus').textContent = 'Máximo 200 MiB por archivo.'; player.file.value=''; return; }
        busy = true;
        try {
            if (nodes[key]) disconnect(key);
            await initAudio();
            const element = document.createElement('audio'); element.preload = 'metadata';
            player.element = element; player.url = URL.createObjectURL(file); element.src = player.url;
            const source = audio.createMediaElementSource(element), destination = audio.createMediaStreamDestination();
            player.source = source; player.destination = destination;
            source.connect(destination);
            streams[key] = destination.stream;
            linkAudio(key, destination.stream);
            nodes[key].recordGate.gain.value = 1;
            element.loop = player.loop.checked;
            element.onended = () => { player.play.textContent = 'Reproducir'; };
            element.onerror = () => { $('proPlayerStatus').textContent = 'El navegador no pudo decodificar el archivo.'; };
            player.loadedFile = file;
            player.name.textContent = file.name;
            player.play.disabled = player.stop.disabled = player.remove.disabled = player.monitor.disabled = false;
            player.monitor.checked = false;
            $('proPlayerStatus').textContent = 'Archivo listo: ' + file.name + '. Pulsa Reproducir.';
        } catch (error) {
            if (nodes[key] || streams[key]) disconnect(key);
            else detachProAudio(key);
            $('proPlayerStatus').textContent = 'No se pudo cargar: ' + error.message;
        } finally { busy = false; }
    };
    player.play.onclick = async () => {
        if (!player.element) return;
        try {
            if (player.element.paused) {
                await initAudio(); await player.element.play(); player.play.textContent = 'Pausar';
            } else { player.element.pause(); player.play.textContent = 'Reproducir'; }
        } catch (error) { $('proPlayerStatus').textContent = error.message; }
    };
    player.stop.onclick = () => {
        if (!player.element) return;
        player.element.pause(); if (Number.isFinite(player.element.duration)) player.element.currentTime = 0;
        player.play.textContent = 'Reproducir';
    };
    player.remove.onclick = () => {
        if (active() || busy) { $('proPlayerStatus').textContent = 'Finaliza la grabación antes de retirar el archivo.'; return; }
        disconnect(key);
    };
    player.monitor.onchange = () => {
        if (nodes[key]) nodes[key].monitorGate.gain.value = Number(player.monitor.checked);
    };
    player.loop.onchange = () => { if (player.element) player.element.loop = player.loop.checked; };
}
// Real programme-only input selection and RMS gate. No biometric claim.
function refreshVoiceTargets() {
    const select=$('voiceTarget'), previous=select.value || 'mic';
    select.replaceChildren(new Option('Micrófono principal','mic'));
    for (const [key,p] of proChannels) {
        if (key !== 'mic' && key !== 'screen' && !key.startsWith('pro-')) select.add(new Option(p.ui.title.textContent,key));
    }
    // If the selected source disconnects, stay fail-closed rather than selecting another speaker.
    if (![...select.options].some(o=>o.value===previous)) select.add(new Option('Entrada desconectada',previous));
    select.value=previous;
}
function updateVoiceGate() {
    const enabled=$('voiceGateOn').checked, target=$('voiceTarget').value, now=performance.now();
    const threshold=Number($('voiceThreshold').value);
    let state='Puerta desactivada.';
    for (const [key,p] of proChannels) {
        let pass=1;
        if (enabled && key===target) {
            p.node.analyser.getFloatTimeDomainData(p.node.buf);
            const rms=proDb(Math.sqrt(p.node.buf.reduce((sum,x)=>sum+x*x,0)/p.node.buf.length));
            if(rms>=threshold) p.gateUntil=now+250;
            pass=Number(now<p.gateUntil);
            state=pass?'Puerta abierta':'Puerta cerrada';
        } else p.gateUntil=0;
        if (pass!==p.gateTarget) {
            p.gateTarget=pass;
            proSmooth(p.noiseGate.gain,pass,pass?.008:.04);
        }
    }
    $('voiceStatus').textContent=($('voiceOnly').checked?'Solo entrada objetivo. ':'Mezcla normal. ')+
        (proChannels.has(target)?state:'Entrada objetivo no activa. ');
}
for (const id of ['voiceOnly','voiceTarget','voiceGateOn','voiceThreshold']) {
    $(id).addEventListener('input',()=>{
        $('voiceThresholdValue').textContent=$('voiceThreshold').value+' dBFS';
        if (audio) { proProgramme(); updateVoiceGate(); }
    });
}
setInterval(()=>{if(audio?.state==='running')updateVoiceGate()},25);
let proVoiceUntil = 0;
setInterval(() => {
    if (!audio || audio.state !== 'running') return;
    let voice = false;
    for (const [key, p] of proChannels) {
        const n = p.node;
        n.analyser.getFloatTimeDomainData(n.buf);
        let peak=0, sum=0;
        for (const x of n.buf) { peak=Math.max(peak,Math.abs(x)); sum+=x*x; }
        const peakDb=proDb(peak), rmsDb=proDb(Math.sqrt(sum/n.buf.length));
        p.rmsDb=rmsDb;
        p.ui.peak.value=Math.max(-60, Math.min(0,peakDb));
        p.ui.rms.value=Math.max(-60, Math.min(0,rmsDb));
        p.ui.readout.textContent='Pico '+Math.max(-60,peakDb).toFixed(1)+' dBFS · RMS '+Math.max(-60,rmsDb).toFixed(1)+(peak>=1?' · sobrecarga':'');
        p.ui.state.textContent=p.mute?'MUTE programa':!p.programEnabled?'Excluido del programa':n.recordGate.gain.value?'En programa':'No incluido';
        if(p.deessOn){
            p.deessAnalyser.getFloatFrequencyData(p.deessBins);
            const hzPerBin=audio.sampleRate/p.deessAnalyser.fftSize;
            let high=0,mid=0,hc=0,mc=0;
            for(let i=1;i<p.deessBins.length;i++){
                const hz=i*hzPerBin, power=Math.pow(10,p.deessBins[i]/10);
                if(hz>=5500&&hz<=9500){high+=power;hc++;}
                if(hz>=500&&hz<=3500){mid+=power;mc++;}
            }
            const hi=10*Math.log10(Math.max(1e-12,high/Math.max(1,hc)));
            const ratio=hi-10*Math.log10(Math.max(1e-12,mid/Math.max(1,mc)));
            const cut=hi>-55?Math.min(Number(p.ui.deessAmount.value),Math.max(0,(ratio+8)*.5)):0;
            proSmooth(p.deessFilter.gain,-cut,cut>.1?.025:.12);
            p.ui.deessReadout.textContent='Atenuación estimada: '+cut.toFixed(1)+' dB';
        }else {p.deessFilter.gain.value=0;p.ui.deessReadout.textContent='';}
        if (p.compOn) p.ui.reduction.textContent='Reducción: '+p.compressor.reduction.toFixed(1)+' dB';
        else p.ui.reduction.textContent='';
        if ((key==='mic'||key.startsWith('local-')||key.startsWith('wab-')) && p.programEnabled && n.recordGate.gain.value && rmsDb>-35) voice=true;
    }
    if (voice) proVoiceUntil=performance.now()+550;
    const music=proChannels.get('pro-music');
    if (music) {
        const target=$('proDucking').checked && performance.now()<proVoiceUntil?proLin(Number($('proDuckAmount').value)):1;
        if (target!==music.duckTarget) { music.duckTarget=target; proSmooth(music.duck.gain,target,target<1?.07:.25); }
    }
},100);
