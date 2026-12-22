# CAPTIA CLOUD OS phase 0 and phase 1 report

| Status | Result |
| --- | --- |
| Existing | Core and WAB operator default to loopback. WAB uses an explicit private-LAN HTTPS listener for phones. Recorder, MonSEO, Publisher, FFmpeg, Ollama clients, local storage and launcher entry points were audited in source. |
| Proposed | Vercel dashboard, Supabase identity and task persistence, Cloudflare Access and Tunnel, and separate remote WAB signaling and TURN. |
| Implemented | A disabled, socket-free gateway with a three-route deny-by-default allowlist, independent device permissions and capabilities, exact-origin and explicit bearer checks, JSON limits, bounded rate counters, redacted audit events, and in-memory jobs with idempotency and leases. No existing product entry point is rewired. |
| Verified | Seven phase tests and six existing WAB tests passed. The phase tests use a temporary core data directory or in-memory fixtures. WAB used temporary session databases. |

## Files added

- tools/captia-local-v2/cloud_contracts.py provides device registration and revocation, capability allowlisting, the job registry and lease validation.
- tools/captia-local-v2/cloud_gateway.py provides the disabled-by-default request boundary and audit ring.
- tools/captia-local-v2/test_cloud_gateway.py covers anonymous denial, exact raw path matching, credentials, permissions, lifecycle, limits and redaction.
- tools/captia-local-v2/test_cloud_offline.py exercises the legacy state reads and writes, Recorder and Publisher responses, and expected core bind address without a socket.
- docs/CAPTIA-CLOUD-ARCHITECTURE.md contains endpoint, privilege, launcher and storage inventories, and configuration and contract examples.
- docs/CAPTIA-CLOUD-SECURITY.md contains the threat model, prerequisites for Access and origin verification, mobile pairing and WebRTC design, and go/no-go checklist.
- docs/CAPTIA-CLOUD-REPORT.md records results and rollback.

Existing source and working tree changes were preserved. Binding changes were unnecessary for the core and WAB operator. Changing the explicitly private WAB mobile listener to loopback would break phone pairing and was skipped.

## Test commands and results

Run from the repository root in PowerShell.

```powershell
python -B -m unittest discover -s tools/captia-local-v2 -p test_cloud_gateway.py -v
python -B -m unittest discover -s tools/captia-local-v2/wireless-audio-bridge -p test_sessions.py -v
python -B -m unittest discover -s tools/captia-local-v2 -p 'test_cloud_*.py' -v
```

- Initial gateway suite passed 6/6. The final combined run supersedes it and passed 7/7.
- Existing WAB suite passed 6/6, including expiry at the 86,400-second boundary and restart recovery. One existing HTTP test briefly bound an OS-assigned loopback port. This was a deviation from the no-port instruction. The suite closed the listener on exit. The phase tests open no listening sockets.
- The final combined run verified the mocked loopback bind, temporary local writes, foreign Host and anonymous write denial, Recorder and Publisher route responses, and absence of the gateway route on the legacy server.
- The full socket-based local FFmpeg workflow and WAB browser suite were skipped. Live browser capture, production publishing, Android, Ollama runtime and cross-network media were not exercised. Real databases, recordings and credentials were untouched. No public port, tunnel, deployment or cloud account was created.

## Blockers and next steps

Remote access is **NO-GO**. The gateway lacks a production HTTP transport, Access assertion validation, durable tenant/device state, persistent rate and audit controls, and full offline browser regression evidence. WebRTC currently has no configured STUN/TURN or separate-network test evidence.

1. Create a dedicated gateway adapter in a test harness. Verify raw-target preservation, duplicate headers and ambiguous framing, pre-body limits, timeouts and isolation from the legacy listeners.
2. Implement and test Access assertion verification with synthetic keys and claims. Model tenant/device grants and perform transactional persistence and job fencing tests against temporary fixtures.
3. Add durable audit and edge rate controls. Exercise recovery, idempotency after restart, credential provisioning and rotation, and the rollback procedure.
4. With explicit authorization for network tests, verify the local browser and FFmpeg regressions and rehearse isolated ingress with temporary data. Require owner signoff against the security checklist before enabling any externally reachable route.
5. Design and verify the independent remote phone enrollment and signaling service. Test STUN/TURN and relay fallback across separate networks before any remote media rollout.

## Rollback

The gateway is opt-in only in the test fixture and writes no persistent state. Stop using an explicitly enabled gateway instance to disable it. To remove phase 0 and phase 1 from the working tree, remove only the seven added files listed above. The existing launchers, local data and WAB session lifecycle require no migration or rollback.
