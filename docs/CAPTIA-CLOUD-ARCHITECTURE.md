# CAPTIA CLOUD OS hybrid architecture

Phase 0 inventories the existing CAPTIA local engine. Phase 1 adds in-process remote contracts under tools/captia-local-v2. The offline workflow continues through the existing local entry points.

| Component | Status | Responsibility |
| --- | --- | --- |
| CAPTIA local engine | Existing, loopback binding verified in a mocked startup | FFmpeg/FFprobe, ingest, render, export, local libraries, optional Ollama and Android tools |
| Recorder and WAB | Existing, WAB session tests passed | Browser capture, mixing, recording, local phone audio and pairing |
| Remote gateway | Implemented and verified in process | Deny-by-default request boundary for inert job contracts |
| Dashboard on Vercel | Proposed | User interface and server-side broker |
| Supabase | Proposed | User identity, tenant/device metadata and transactional task registry |
| Cloudflare Access and Tunnel | Proposed | Admit authenticated requests to a future dedicated gateway origin |
| Cross-network WAB | Proposed | Separate pairing, signaling and ICE/STUN/TURN validation |

## Existing endpoints and privileges

Every core route below is on 127.0.0.1:8766 by default. The server checks Host on reads and writes. POST also requires the process-local X-Captia-Token and an exact local Origin. A local client can obtain the token from GET /api/state. These controls assume the loopback trust boundary.

| Listener and routes | Privilege and effects |
| --- | --- |
| Core GET /, /captia-prototipo.html, /recorder-pro, /studio-pro, /publisher-pro, /clipper-pro, /lab-pro, /harness, /monseo, /wab-assets/{rtc.js,cinema-mixer.js,cinema-wab.js,qr-control.js,jsQR.js} | Browser UI and scripts. |
| Core GET /api/state, /api/publisher, /api/harness, /api/devices, /api/monseo/state, /api/lab/catalog | State, accounts and campaigns, harness state, device inventory, MonSEO snapshot and Lab options. Core state includes a local write credential and data path. Android is currently suspended in source. |
| Core GET /media/*, /api/lab/audio/* | Registered local media with byte ranges and completed Lab WAV outputs. |
| Core POST /api/upload, /api/clipper-pro/upload, /api/clipper-pro/branding, /api/recorder/import, /api/studio/asset | Disk writes and media validation, including FFmpeg/FFprobe in relevant handlers. |
| Core POST /api/lab/{run,cancel}, /api/clipper-pro/{run,import,cancel}, /api/{render,clipper}, /api/studio/{save,export,cancel}, /api/link/{start,finish} | Local processing, editing, import, render and capture control. Clipper can invoke an external local Python engine. Link Capture can launch FFmpeg for a capture. |
| Core POST /api/harness/{run,cancel,review}, /api/monseo/{stop,channel,review,cancel,retry,source,opportunity,metric,experiment,memory,enqueue} | Queue and review operations. MonSEO tracks editorial evidence, produces drafts and optionally calls local Ollama. |
| Core POST /api/{idea,post,approve,cancel}, /api/publisher/{account,disable,campaign,approve,edit,pause,manual_done,metrics} | Local drafts and persistence, and approval-gated export or publishing. Publisher can use local Ollama for suggestions. Approved YouTube operations require existing authorization and connectivity. |
| Core POST /api/device/open, /api/wab/start | Conditional scrcpy process launch for an authorized ADB device, currently suspended. WAB start launches or reuses WAB. |
| WAB operator HTTP, 127.0.0.1:8768 by default | GET /health and fixed receiver assets. POST /bootstrap provides a local operator bearer after Host and Origin checks. POST /list, /add, /renew, /revoke, /config, /pause, /offer, /command require that bearer. OPTIONS serves approved local origins. |
| WAB mobile HTTPS, explicit RFC1918 address, port 8767 by default | GET mobile UI and fixed scripts. POST /device claims or reconnects a paired phone, /answer and /signal require the current transport credential. Pairing validity is 86,400 seconds. |
| Ollama HTTP, configured by the clients at 127.0.0.1:11434 | Local /api/generate calls. The Ollama process binding itself is external to this repository and was not probed. |

Core data defaults to tools/captia-local-v2/data and can be overridden with CAPTIA_DATA. It includes state.json, media, exports, credentials, publisher.sqlite3 and monseo/monseo.sqlite3. Clipper, Recorder ingest, Studio and other media workflows also use CAPTIA_CLIPPER_HOME, defaulting to E:\CAPTIA\Clipper. WAB stores its session database and TLS materials under the user-local CAPTIA/WAB directory by default. Browser-local recorder preferences persist in browser storage. No cloud synchronization is needed for these paths.

ENCENDER-CAPTIA.ps1 starts or reuses the loopback core. tools/captia-local-v2/INICIAR-CAPTIA.ps1 invokes server.py. The Recorder can start WAB through the core, and INICIAR-WAB.ps1 is the separate WAB launcher. Preserve explicit LAN HTTPS for WAB phones. The core and WAB operator already default to loopback, so no binding change was needed.

## Browser capture and machine execution

The Recorder browser owns camera, microphone and screen permissions, preview, audio mixing and MediaRecorder output. WAB uses the phone browser for microphone capture and peer audio received by the Recorder. Browser exports and diagnostics can run locally. Import crosses into the engine for filesystem writes, probe and conversion. FFmpeg/FFprobe, Clipper, Studio and Lab rendering, Ollama requests, Android control, scheduled publishing and credential use belong to the engine. A future dashboard may submit approved typed job metadata. It cannot grant capture permission to a browser or substitute for a local phone pairing.

## Phase 1 request and registry contract

Only POST requests with exact raw targets are allowed. Each call needs an explicitly provisioned device ID, a high-entropy bearer, the configured HTTPS Origin and application/json. Responses use Cache-Control no-store.

| Exact target | Device permission | JSON fields | Result |
| --- | --- | --- | --- |
| /v1/jobs/submit | submit | capability, idempotency_key | Stable job ID within the device registration and key |
| /v1/jobs/lease | lease | Empty object | Empty object or job ID, capability, opaque lease and 60-second TTL |
| /v1/jobs/complete | complete | job_id, lease | Completion for the owning device and current lease. A repeated successful completion is safe. |

The only capability is noop. Job creation, lease and completion are serialized. Expired leases may be reclaimed and their previous credentials fail. Revocation invalidates authentication immediately and a new registration cannot access jobs from the previous registration. Counts, jobs, audit entries and idempotency records are process-local. Restart resets them. A future registry must add durable transactions, retention, tenant and owner isolation, lease fencing and recovery tests before meaningful worker actions are issued.

### Local configuration example

This example is an in-process harness with an intentionally unresolvable origin. The application does not read environment switches for the gateway.

```python
from secrets import token_urlsafe
from cloud_contracts import Devices, Jobs
from cloud_gateway import Gateway

devices, jobs = Devices(), Jobs()
gateway = Gateway(devices, jobs)  # Disabled by default.

# Exercise in a local fixture only. Keep the generated value in memory.
fixture_credential = token_urlsafe(32)
devices.register("fixture-engine", fixture_credential,
                 {"submit", "lease", "complete"}, {"noop"})
fixture_gateway = Gateway(devices, jobs, enabled=True,
                          origin="https://captia.example.invalid")
```

A future transport must preserve the original request target, reject duplicate or ambiguous framing, enforce size and time limits before buffering, and use its own restricted origin. The dashboard broker should verify user and tenant authorization before making authenticated gateway calls. Gateway and worker credentials belong in protected server or device storage.
