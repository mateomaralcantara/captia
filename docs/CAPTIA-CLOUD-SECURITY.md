# CAPTIA CLOUD OS security

## Threat model

| Threat | Phase 1 control | Required before remote access |
| --- | --- | --- |
| Anonymous calls, impersonation and stolen credentials | Gateway disabled by default. Per-device digest verification, independent action and capability checks, revocation, no bootstrap route. | Verify Access assertions and tenant/device mapping. Provision and rotate device credentials through an operator-approved channel. |
| CSRF and cross-origin calls | Exact HTTPS Origin, explicit Authorization, JSON POST, cookie and duplicate-header rejection, no CORS. | Protect the browser-to-dashboard session with CSRF tokens or equivalent framework controls plus exact Origin. Keep gateway credentials server-side. |
| Raw path traversal, file exfiltration, arbitrary execution | Exact raw route matching, strict JSON shapes, opaque identifiers and noop only. The gateway has no legacy forwarding, file access or subprocess dispatch. | Validate transport normalization and framing. Review any future capability against constrained media IDs and a least-privilege engine adapter. |
| Cross-device or replayed jobs | Device-registered ownership, idempotency keys, scoped leases, expiry and completion validation. | Persist state with atomic constraints and fence worker side effects. Verify revocation, failover and ambiguous completion across restarts. |
| DoS and log leaks | 240 enabled requests globally and 30 authenticated requests per device per monotonic minute bucket, 2 KiB JSON limit, bounded registries and 1,024 audit events. Fixed action/outcome, authenticated device ID, status and timestamp only. | Add transport timeouts and pre-body limits, edge admission/rate limits, durable restricted audit, retention and alerting. Ensure every proxy and error path omits credentials, raw URLs, bodies, SDP and ICE candidates. |
| Legacy loopback or LAN exposed through a proxy | Phase 1 has no listener or ingress. Legacy CAPTIA and WAB bootstrap only belong to their local trust boundary. | Verify isolated gateway origin and unmatched-route denial. Exclude core port 8766, WAB operator 8768, LAN WAB listener and Ollama 11434 from ingress. |
| Pairing theft, camera/mic misuse and media metadata leaks | Existing WAB LAN workflow retains its 24-hour lifecycle. | Require independent remote invitation, explicit capture consent, scoped signaling and relay credentials, revocation and cross-network media tests. |

The gateway is a single-process contract. A global rate bucket can be exhausted by anonymous traffic. It is not a production availability or intrusion boundary.

## Cloudflare Access and origin verification

Use a dedicated gateway hostname protected by an explicit Access policy, with a default-deny ingress fallback. Enable cloudflared Access verification with the expected team and application audience. At the gateway origin independently validate the signed Cf-Access-Jwt-Assertion against the configured team's trusted signing keys and expected algorithm. Enforce issuer, audience, expiry and applicable not-before claims. Bound clock skew and key refresh, and fail closed on invalid assertions or unknown keys. Map the verified stable subject to an authorized user or service and tenant/device grants. Forwarded identity headers, unsigned claims and the Origin request header cannot establish identity. [Cloudflare JWT validation](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/) · [Tunnel origin settings](https://developers.cloudflare.com/tunnel/reference/origin-parameters/)

Limit connector reachability to a dedicated gateway origin. Verify origin TLS and hostname where HTTPS is used. Prevent direct public and LAN bypasses and strip spoofable forwarded headers at the trusted boundary. Keep Access admission, dashboard session and the application's per-device checks distinct. A future trusted broker should consume the Access cookie at its browser-facing boundary and pass a separately authenticated server request to the contract, which rejects cookies. Test untrusted Origin and missing, expired, wrong-issuer and wrong-audience assertions.

## Mobile pairing and WebRTC

Keep local WAB QR issuance, expiry, replacement and reconnect behavior. Future remote pairing starts from an authenticated operator who grants a narrowly scoped microphone invitation. Generate a short-lived, single-use random invitation, store a digest and exchange it over dedicated HTTPS after the user opens the invitation and consents. Keep the invitation out of query strings and server logs. Bind claims atomically to the intended receiver/session. Give the phone short-lived signaling credentials with only session-specific grants. Support operator revocation and rate-limit guesses and reconnects. Remote pairing does not grant operator, cloud dashboard or engine privileges.

Keep signaling authenticated and authorize each offer, answer and ICE exchange against an active session and peer role. Bound message count, size and lifetime. Treat SDP and ICE candidates as sensitive and exclude them from logs. Use WebRTC DTLS-SRTP for media, planned STUN for candidate discovery and TURN with expiring scoped credentials and traffic limits for restrictive networks. Offer relay-only policy when peer address privacy is required. Test microphone consent, direct and TURN-relayed audio, UDP-blocked fallback, expiry, revocation, reconnection and receiver isolation using different physical networks. Current source initializes peers with an empty ICE server list. Remote media remains unverified.

## Go/no-go for any future ingress

**Decision now is NO-GO.** A future go requires evidence for every applicable item and explicit owner authorization.

- [ ] Dedicated gateway adapter rejects non-allowlisted raw targets, ambiguous framing, oversized requests and slow clients under end-to-end tests.
- [ ] Access assertions and origin isolation are verified with valid, forged, expired, wrong-issuer and wrong-audience requests and direct-origin attempts.
- [ ] Tenant and device isolation, credential provisioning/rotation/revocation, dashboard CSRF controls and durable job transactions pass tests.
- [ ] Production rate limits, audit retention and redaction cover the edge, adapter and workers. Backup and rollback are rehearsed with test fixtures.
- [ ] Ingress review confirms legacy CAPTIA, WAB operator and mobile listeners, Ollama and arbitrary command/file access are unreachable.
- [ ] Remote WAB stays disabled until authenticated signaling and TURN media pass separate-network testing. Mobile pairing has a separate operator-approved rollout.
