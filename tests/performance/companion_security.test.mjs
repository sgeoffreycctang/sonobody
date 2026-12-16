import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import {
  COMPANION_PROTOCOL_VERSION,
  SequenceDeduplicator,
  estimateClockOffsetFromRtt,
  isPrivateHostUrl,
} from '../../src/companion/protocol.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..', '..');

test('COMPANION_PROTOCOL_VERSION is v4', () => {
  assert.equal(COMPANION_PROTOCOL_VERSION, 4);
});

test('isPrivateHostUrl validates IPv4, IPv6, hostnames, and rejects injection attempts', () => {
  const privateCases = [
    'https://localhost:5174',
    'http://localhost/path?x=1',
    'https://127.0.0.1:8443',
    'https://10.0.0.5:8443/?controller=1',
    'https://172.16.0.1:8443',
    'https://172.31.255.254:8443',
    'https://192.168.1.42:8443',
    'https://169.254.10.20',
    'https://probe-host.local:8443',
    'https://[::1]:8443',
    'https://[fe80::1]:8443',
    'https://[fc00::1234]:8443',
    'https://[fd12:3456:789a::1]:8443',
    '192.168.0.10',
  ];
  for (const input of privateCases) {
    const res = isPrivateHostUrl(input);
    assert.equal(res.validUrl, true, `Expected validUrl for ${input}`);
    assert.equal(res.isPrivate, true, `Expected isPrivate=true for ${input}, got ${JSON.stringify(res)}`);
  }

  const publicOrInjectionCases = [
    'https://example.com',
    'https://8.8.8.8',
    'https://1.1.1.1:8443',
    'https://172.15.0.1',
    'https://172.32.0.1',
    'https://192.169.1.1',
    'https://11.0.0.1',
    'https://evil.com/192.168.1.1',
    'https://evil.com/?redirect=https://localhost',
    'https://192.168.1.1.evil.com',
    'https://localhost.attacker.org',
    'https://mybox.local.attacker.org',
    'https://user:127.0.0.1@evil.com:8443',
    'https://127.0.0.1@evil.com',
    'javascript:alert(1)//192.168.1.1',
  ];
  for (const input of publicOrInjectionCases) {
    const res = isPrivateHostUrl(input);
    assert.equal(res.isPrivate, false, `Expected isPrivate=false for ${input}, got ${JSON.stringify(res)}`);
  }

  const invalidCases = [
    '',
    'https://999.168.1.1',
    'https://256.0.0.1',
    'http://[invalid-ipv6',
  ];
  for (const input of invalidCases) {
    const res = isPrivateHostUrl(input);
    assert.equal(res.isPrivate, false, `Expected isPrivate=false for invalid ${input}`);
    assert.equal(res.validUrl, false, `Expected validUrl=false for invalid ${input}`);
  }
});

test('SequenceDeduplicator enforces monotonic seq per session+source and activeSessionId', () => {
  const deduper = new SequenceDeduplicator();
  assert.equal(deduper.accept('sessA', 'imu', 1, 'sessA'), true);
  assert.equal(deduper.accept('sessA', 'imu', 1, 'sessA'), false); // duplicate
  assert.equal(deduper.accept('sessA', 'imu', 0, 'sessA'), false); // stale
  assert.equal(deduper.accept('sessA', 'imu', 2, 'sessA'), true);
  assert.equal(deduper.accept('sessA', 'webxr', 1, 'sessA'), true); // distinct source
  assert.equal(deduper.accept('sessB', 'imu', 10, 'sessA'), false); // wrong active session
  assert.equal(deduper.accept('', 'imu', 5), false);
  assert.equal(deduper.accept('sessA', 'imu', Number.NaN), false);

  deduper.reset('sessA');
  assert.equal(deduper.accept('sessA', 'imu', 1, 'sessA'), true);
  deduper.reset();
  assert.equal(deduper.accept('sessA', 'imu', 1), true);
});

test('estimateClockOffsetFromRtt handles positive, zero, negative, and clamped RTT', () => {
  // Positive offset: server clock 500 ms ahead of client
  const pos = estimateClockOffsetFromRtt(1000, 1520, 1040);
  assert.equal(pos.rttMs, 40);
  assert.equal(pos.offsetMs, 500);

  // Zero offset: clocks synchronized
  const zero = estimateClockOffsetFromRtt(2000, 2015, 2030);
  assert.equal(zero.rttMs, 30);
  assert.equal(zero.offsetMs, 0);

  // Negative offset: server clock 120 ms behind client
  const neg = estimateClockOffsetFromRtt(5000, 4890, 5020);
  assert.equal(neg.rttMs, 20);
  assert.equal(neg.offsetMs, -120);

  // Rewound receive timestamp clamps RTT to 0
  const rewound = estimateClockOffsetFromRtt(1000, 950, 990);
  assert.equal(rewound.rttMs, 0);
  assert.equal(rewound.offsetMs, -50);
});

test('serve_https.py contains zero hardcoded private keys or fallback certificates', () => {
  const src = fs.readFileSync(path.join(ROOT, 'serve_https.py'), 'utf8');
  assert.equal(src.includes('BEGIN PRIVATE KEY'), false, 'Found BEGIN PRIVATE KEY in serve_https.py');
  assert.equal(src.includes('BEGIN RSA PRIVATE KEY'), false, 'Found BEGIN RSA PRIVATE KEY in serve_https.py');
  assert.equal(src.includes('BEGIN CERTIFICATE'), false, 'Found BEGIN CERTIFICATE in serve_https.py');
  assert.equal(src.includes('FALLBACK_KEY_PEM'), false, 'Found FALLBACK_KEY_PEM in serve_https.py');
  assert.equal(src.includes('FALLBACK_CERT_PEM'), false, 'Found FALLBACK_CERT_PEM in serve_https.py');
});

test('serve_https.py generates per-install 0600 certs in --cert-dir and fails clearly without openssl', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sb-cert-test-'));
  try {
    const out = execFileSync('python3', ['serve_https.py', '--cert-dir', tmpDir, '--init-certs-only'], {
      cwd: ROOT,
      encoding: 'utf8',
    });
    assert.match(out, /Per-install TLS cert:/);
    assert.match(out, /Cert SHA-256:/);
    const keyStat = fs.statSync(path.join(tmpDir, 'https_key.pem'));
    assert.equal(keyStat.mode & 0o777, 0o600, 'Private key must have strict 0600 permissions');
    const certPem = fs.readFileSync(path.join(tmpDir, 'https_cert.pem'), 'utf8');
    assert.match(certPem, /BEGIN CERTIFICATE/);

    // Verify clear failure when openssl is unavailable
    const emptyBin = fs.mkdtempSync(path.join(os.tmpdir(), 'sb-no-ssl-'));
    const pythonBin = execFileSync('python3', ['-c', 'import sys; print(sys.executable)'], { encoding: 'utf8' }).trim();
    try {
      const failDir = path.join(tmpDir, 'missing_ssl');
      const res = spawnSync(pythonBin, ['serve_https.py', '--cert-dir', failDir, '--init-certs-only'], {
        cwd: ROOT,
        env: { ...process.env, PATH: emptyBin },
        encoding: 'utf8',
      });
      assert.notEqual(res.status, 0, 'Expected non-zero exit when openssl is missing');
      assert.match(res.stderr, /OpenSSL/i);
    } finally {
      fs.rmSync(emptyBin, { recursive: true, force: true });
    }
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('serve_https.py RoomRelay enforces short-lived room/session tokens', () => {
  const pyCheck = `
import json, urllib.request, urllib.error, threading, ssl
from serve_https import RoomRelay, make_handler, ThreadingHTTPServer, ROOT

relay = RoomRelay(default_ttl_sec=60)
tok, ttl = relay.issue_token('ROOM1', ttl_sec=60)
assert len(tok) >= 16

ok, _ = relay.validate_token('ROOM1', tok, require_token=True)
assert ok
bad, _ = relay.validate_token('ROOM1', 'wrong-token', require_token=True)
assert not bad
missing, _ = relay.validate_token('ROOM1', None, require_token=True)
assert not missing
wrong_room, _ = relay.validate_token('ROOM2', tok, require_token=True)
assert not wrong_room

# Test HTTP handler enforcement
handler = make_handler(relay, ROOT / 'public', 'index.html', ['https://127.0.0.1:0'], 0, require_token=True)
srv = ThreadingHTTPServer(('127.0.0.1', 0), handler)
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
port = srv.server_address[1]
try:
    req_bad = urllib.request.Request(
        f'http://127.0.0.1:{port}/api/imu?room=ROOM1',
        data=b'{"room":"ROOM1","seq":1}',
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        urllib.request.urlopen(req_bad)
        raise AssertionError('Expected 403 without token')
    except urllib.error.HTTPError as e:
        assert e.code == 403

    req_ok = urllib.request.Request(
        f'http://127.0.0.1:{port}/api/imu?room=ROOM1&token={tok}',
        data=b'{"room":"ROOM1","seq":1}',
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req_ok) as r:
        body = json.loads(r.read().decode())
        assert body['ok'] is True
finally:
    srv.shutdown()
    srv.server_close()
print('RELAY_OK')
`;
  const out = execFileSync('python3', ['-c', pyCheck], { cwd: ROOT, encoding: 'utf8' });
  assert.match(out, /RELAY_OK/);
});

test('public/sw.js, public/asset_manifest.json, and public/sonobody_phone_probe.html uphold v4 integrity rules', () => {
  const swSrc = fs.readFileSync(path.join(ROOT, 'public', 'sw.js'), 'utf8');
  assert.match(swSrc, /sonobody-cache-v5-/);
  assert.match(swSrc, /LKG_NAME/);
  assert.match(swSrc, /SONOBODY_OFFLINE_STATUS/);
  assert.match(swSrc, /k\.startsWith\('sonobody-cache-'\)/);
  assert.equal(/addAll\([^)]*\)\s*\.catch\s*\(/.test(swSrc), false, 'sw.js must never catch and silence cache.addAll() errors');

  const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'public', 'asset_manifest.json'), 'utf8'));
  assert.ok(manifest.version);
  assert.ok(manifest.gitCommit);
  assert.ok(Array.isArray(manifest.files) && manifest.files.length >= 15);
  for (const f of manifest.files) {
    assert.match(f.sha256, /^[0-9a-f]{64}$/);
    assert.ok(Number.isInteger(f.size) && f.size > 0);
  }

  const companionHtml = fs.readFileSync(path.join(ROOT, 'public', 'sonobody_phone_probe.html'), 'utf8');
  assert.match(companionHtml, /SBProtocol/);
  assert.match(companionHtml, /Local 6-DoF ARCore/);
  assert.match(companionHtml, /depthSensing:\s*"unavailable"|depthSensing:\s*'unavailable'/);
  assert.equal(/6-DoF\s+ToF|ToF\s+calibration/i.test(companionHtml), false, 'Companion HTML must never claim hardware ToF calibration');
});
