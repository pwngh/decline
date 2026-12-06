"""Exercise the operator's registration and Compose lifecycle on disposable Docker images."""
from contextlib import ExitStack
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urljoin
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
PINS = [sys.executable, '-B', ROOT / 'scripts/http_pins.py']
# Two actual service revisions share the .65 catalog but implement different HTTP contracts.
RELEASE = 'fc6761e86c09e722bfce7fa7d3c6658ab1fa1226'
EARLIER_SERVICE = 'f6eb1a68d0b1a93c2ab85f31d8dc89982b992da9'
CATALOG_64 = '44587173e151021dd67c7555cb33675c9f38e5c2'
CATALOG_63 = '9a90e445a6de87f308afad593cf08ae762bc947d'
V64, V65 = '0.64.0-dev.1', '0.65.0-dev.1'
STATUS_FIELD = '/authorize.net/json/transactionResponse.responseCode/'
KNOWN = STATUS_FIELD + '4'
UNKNOWN = STATUS_FIELD + '04'
ADDED = '/authorize.net/card-present-nvp/Reason%20Code/1'


def output(*args):
    return subprocess.check_output(args, cwd=ROOT)


def run(*args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def extract(revision, dest):
    dest.mkdir()
    archive = dest.parent / 'source.tar'
    run('git', 'archive', '-o', archive, revision)
    run('tar', '-xf', archive, '-C', dest)


def request(port, path, method='GET', body=None, headers=None):
    connection = HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        reply = connection.getresponse()
        return reply.status, reply.read(), reply.headers
    finally:
        connection.close()


def ready(compose, version):
    host, port = output(*compose, 'port', 'gateway', '8080').decode().strip().rsplit(':', 1)
    assert host == '127.0.0.1', host
    deadline = monotonic() + 45
    while monotonic() < deadline:
        try:
            status, body, _ = request(port, '/healthz')
            if status == 200 and json.loads(body)['dataVersion'] == version:
                # Compose starts origins independently. Wait for the retained service too.
                if request(port, '/v1@' + V64 + KNOWN)[0] == 200:
                    return port
        except OSError:
            pass
        sleep(0.25)
    run(*compose, 'logs', '--tail=30')
    raise RuntimeError(f'live HTTP service did not become ready for {version}')


def check_pin(port, version, known, unknown, changelog):
    prefix = '/v1@' + version
    status, body, headers = request(port, prefix + KNOWN)
    assert (status, body, headers['ETag']) == (200, known[1], known[2]['ETag'])
    assert headers['ETag']
    status, body, _ = request(port, prefix + KNOWN, headers={'If-None-Match': headers['ETag']})
    assert (status, body) == (304, b'')
    status, body, headers = request(port, prefix + UNKNOWN)
    assert (status, body) == (404, unknown[1])
    assert headers['Cache-Control'] == 'no-store'
    endpoint = prefix + '/version'
    status, body, _ = request(port, endpoint)
    assert status == 200 and json.loads(body)['dataVersion'] == version
    target = urljoin(endpoint, json.loads(body)['changelog'])
    assert target.startswith(prefix + '/')
    assert request(port, target)[:2] == (200, changelog)
    status, body, headers = request(port, prefix + '/inspect', 'POST', json.dumps({
        'processor': 'authorize.net', 'operation': 'getTransactionDetails',
        'response': {'ErrorResponse': {'messages': {'resultCode': 'Error', 'message': {'code': 'E00007'}}}},
    }), {'Content-Type': 'application/json'})
    assert status == 200 and json.loads(body)['primary']['dataVersion'] == version
    assert headers['Cache-Control'] == 'no-store'


def check_origin_contract(port, image, compose, services):
    # Publish a separate copy of the pinned origin on loopback for an independent HTTP oracle.
    container = output('docker', 'run', '--detach', '--pull=never', '--read-only',
                       '--publish', '127.0.0.1::3000', image).decode().strip()
    differences = []
    try:
        direct = output('docker', 'port', container, '3000/tcp').decode().strip().rsplit(':', 1)[1]
        deadline = monotonic() + 30
        while True:
            try:
                if request(direct, '/healthz')[0] == 200:
                    break
            except OSError:
                pass
            if monotonic() >= deadline:
                raise RuntimeError('direct historical HTTP process did not start')
            sleep(0.25)
        def representation(reply):
            status, body, headers = reply
            return status, body, headers['Content-Type'], headers['Allow']

        for method, path, payload, expected_status in (
            ('GET', KNOWN, None, 200),
            ('POST', '/inspect', '{"processor":"authorize.net","operation":"getTransactionDetails","response":{}}', 200),
            ('GET', STATUS_FIELD + '%00', None, 400),
            ('GET', STATUS_FIELD + '%', None, 400),
            ('TRACE', KNOWN, None, 405),
        ):
            options = {'Content-Type': 'application/json'} if payload else {}
            direct_reply = request(direct, '/v1' + path, method, payload, options)
            pinned_reply = request(port, '/v1@' + V65 + path, method, payload, options)
            assert direct_reply[0] == expected_status, (method, path, direct_reply[0])
            expected, actual = representation(direct_reply), representation(pinned_reply)
            if actual != expected:
                differences.append(f'{method} {path}: direct {expected!r}, pinned {actual!r}')
    finally:
        run('docker', 'rm', '--force', container)
    container_ids = output(*compose, 'ps', '--quiet').decode().split()
    containers = json.loads(output('docker', 'inspect', *container_ids))
    policies = {c['Config']['Labels']['com.docker.compose.service']: c['HostConfig']['RestartPolicy']['Name']
                for c in containers}
    if policies != dict.fromkeys(services, 'unless-stopped'):
        differences.append(f'Effective container restart policies: {policies}')
    assert not differences, '\n'.join(differences)


def main():
    project = 'decline-pins-' + uuid4().hex
    with TemporaryDirectory() as temporary, ExitStack() as cleanup:
        scratch = Path(temporary)
        record_dir = scratch / 'pins'
        spec = scratch / 'compose.json'
        compose = ['docker', 'compose']
        if subprocess.run([*compose, 'version'], capture_output=True).returncode:
            compose = ['docker-compose']
        compose += ['--project-name', project, '--file', str(spec)]

        def build(source, name):
            tag = f'{project}:{name}'
            run('docker', 'build', '--tag', tag, '--label', f'decline.test-project={project}', source)
            cleanup.callback(subprocess.run, ['docker', 'image', 'rm', tag], check=False)
            return output('docker', 'image', 'inspect', '--format={{.Id}}', tag).decode().strip()

        source = scratch / 'release'
        extract(RELEASE, source)
        current = build(source, 'release-65')
        # The .64 fixture uses actual historical data with the .65 self-hosted service and changelog contract.
        earlier = scratch / 'previous.json'
        earlier.write_bytes(output('git', 'cat-file', 'blob', f'{CATALOG_63}:data/catalog.json'))
        (source / 'data/catalog.json').write_bytes(output('git', 'cat-file', 'blob', f'{CATALOG_64}:data/catalog.json'))
        (source / f'api/changelogs/{V65}.json').unlink()
        run(sys.executable, '-B', source / 'scripts/build_changelog.py', '--before', earlier)
        old = build(source, 'fixture-64')
        old_report = (source / f'api/changelogs/{V64}.json').read_bytes()
        prior_source = scratch / 'earlier-service'
        extract(EARLIER_SERVICE, prior_source)
        prior_service = build(prior_source, 'prior-service-65')

        def configure(live):
            spec.write_bytes(output(*PINS, 'compose', record_dir, live, '--port', '0'))
            run(*compose, 'up', '--detach', '--remove-orphans')

        run(*PINS, 'add', record_dir, old)
        cleanup.callback(subprocess.run, [*compose, 'down', '--remove-orphans'], check=False)
        configure(old)
        port = ready(compose, V64)
        known = request(port, '/v1' + KNOWN)
        unknown = request(port, '/v1' + UNKNOWN)
        assert known[0] == 200 and json.loads(known[1])['reason'] == 'held_for_review'
        assert known[2]['Cache-Control'] == 'no-cache'
        assert unknown[0] == 404 and json.loads(unknown[1])['reason'] == 'unknown'
        added_before = request(port, '/v1' + ADDED)[:2]
        assert added_before[0] == 404
        check_pin(port, V64, known, unknown, old_report)

        # The earlier .65 service lacks /v1/version. Capture its actual HTTP status and body
        # before replacing the live service with a later, catalog-identical revision.
        run(*PINS, 'add', record_dir, prior_service)
        configure(prior_service)
        port = ready(compose, V65)
        missing_resource = request(port, '/v1/version')[:2]
        assert missing_resource == (404, b'{"error":"route_not_found"}')
        assert request(port, '/v1@' + V65 + '/version')[:2] == missing_resource
        run(*compose, 'restart', '--timeout', '1')
        port = ready(compose, V65)
        check_pin(port, V64, known, unknown, old_report)
        assert request(port, '/v1@' + V65 + '/version')[:2] == missing_resource
        configure(current)
        port = ready(compose, V65)
        check_pin(port, V64, known, unknown, old_report)
        assert request(port, '/v1@' + V65 + '/version')[:2] == missing_resource
        status, body, _ = request(port, '/v1/version')
        assert status == 200 and json.loads(body)['dataVersion'] == V65
        assert request(port, '/v1@' + V64 + ADDED)[:2] == added_before
        status, body, _ = request(port, '/v1' + ADDED)
        assert status == 200 and json.loads(body)['reason'] == 'approved'
        assert request(port, '/v1@' + V65 + ADDED)[:2] == (status, body)
        status, _, headers = request(port, '/v1@unregistered' + ADDED)
        assert status == 404 and headers['Cache-Control'] == 'no-store'
        run(*PINS, 'add', record_dir, prior_service)  # Exact registration is idempotent.
        collision = subprocess.run([*PINS, 'add', record_dir, current], capture_output=True)
        assert collision.returncode and b'already pinned' in collision.stderr, collision.stderr
        assert output(*PINS, 'compose', record_dir, current, '--port', '0') == spec.read_bytes()
        services = json.loads(spec.read_bytes())['services']
        check_origin_contract(port, prior_service, compose, services)
        old_service = next(name for name, config in services.items() if config['image'] == old)
        run(*compose, 'stop', '--timeout', '1', old_service)
        status, body, headers = request(port, '/v1@' + V64 + KNOWN)
        assert 500 <= status < 600 and body != known[1], (status, body)
        assert headers['Cache-Control'] == 'no-store', headers
        assert request(port, '/v1' + KNOWN)[0] == 200
        print(f'Docker pins passed restart, live upgrades and retained-origin outage ({status}). '
              'Pinned/live version under identical .65 catalog returned 404/200.')


if __name__ == '__main__':
    main()
