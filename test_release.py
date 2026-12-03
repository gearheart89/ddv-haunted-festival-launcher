"""Exercise the real packaged verifier using isolated negative-test copies."""
import argparse
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import uuid

from core import EXPECTED_BUILD, load_manifest


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True, type=Path)
    parser.add_argument('--launcher', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    game, launcher = args.game.resolve(), args.launcher.resolve()
    output = args.output.resolve() / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
    output.mkdir(parents=True)
    manifest = load_manifest()
    if (game / 'FullVersion.txt').read_text().strip() != EXPECTED_BUILD:
        raise ValueError('The control installation is not the supported build')
    if next(iter(manifest['hashes'])) != 'ddv.exe':
        raise ValueError('Review test fixture for changed manifest ordering')
    source_hashes = {name: digest(game / name) for name in ['FullVersion.txt', 'ddv.exe']}
    if source_hashes['ddv.exe'] != manifest['hashes']['ddv.exe']:
        raise ValueError('Control executable checksum differs')

    bad_version = output / 'wrong-version'
    bad_version.mkdir()
    (bad_version / 'FullVersion.txt').write_text(EXPECTED_BUILD + '-UNTESTED-COPY', encoding='utf-8')
    # Deliberately omit all hash targets: version rejection must happen first.

    bad_hash = output / 'wrong-checksum'
    bad_hash.mkdir()
    shutil.copyfile(game / 'FullVersion.txt', bad_hash / 'FullVersion.txt')
    shutil.copyfile(game / 'ddv.exe', bad_hash / 'ddv.exe')
    with (bad_hash / 'ddv.exe').open('r+b') as stream:
        stream.seek(4096)
        original = stream.read(1)
        stream.seek(4096)
        stream.write(bytes([original[0] ^ 1]))
    assert (bad_hash / 'ddv.exe').stat().st_size == (game / 'ddv.exe').stat().st_size
    changed_bytes = sum(a != b for a, b in zip((game / 'ddv.exe').read_bytes(), (bad_hash / 'ddv.exe').read_bytes()))
    assert changed_bytes == 1
    assert digest(bad_hash / 'ddv.exe') != source_hashes['ddv.exe']
    negative_hashes = {'wrong-version': digest(bad_version / 'FullVersion.txt'),
                       'wrong-checksum': digest(bad_hash / 'ddv.exe')}
    results = []
    for name, installation, expected_code, expected_text, checks_started in [
        ('wrong-version', bad_version, 3, 'different version', False),
        ('wrong-checksum', bad_hash, 3, 'differs from the tested build: ddv.exe', True),
        ('matching-installation', game, 0, None, True),
    ]:
        report = output / (name + '.json')
        started = datetime.now(timezone.utc)
        process = subprocess.run([str(launcher), '--verify-installation', str(installation),
                                  '--verification-report', str(report)], timeout=240,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        result = json.loads(report.read_text(encoding='utf-8'))
        assert process.returncode == expected_code, (name, process.returncode, result)
        assert result['status'] == ('accepted' if expected_code == 0 else 'refused'), (name, result)
        assert result['checksumVerificationStarted'] == checks_started, (name, result)
        if expected_text:
            assert expected_text in result['reason'], (name, result)
        result.update({'case': name, 'exitCode': process.returncode,
                       'seconds': round((datetime.now(timezone.utc) - started).total_seconds(), 2)})
        results.append(result)
        print(json.dumps({k: result[k] for k in ['case', 'status', 'exitCode', 'checksumVerificationStarted', 'seconds']}), flush=True)
    after = {name: digest(game / name) for name in source_hashes}
    assert source_hashes == after, 'Control installation changed during tests'
    assert negative_hashes['wrong-version'] == digest(bad_version / 'FullVersion.txt')
    assert negative_hashes['wrong-checksum'] == digest(bad_hash / 'ddv.exe')
    summary = {'launcherSha256': digest(launcher), 'results': results,
               'controlFilesUnchanged': True, 'fixtureFilesUnchangedDuringVerification': True,
               'controlFilesCheckedForChanges': list(source_hashes),
               'checksumTestChangedBytes': changed_bytes, 'checksumTestPreservedFileSize': True,
               'mode': 'packaged executable read-only verification; no patch or game launch requested'}
    (output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print('Evidence: ' + str(output / 'summary.json'), flush=True)


if __name__ == '__main__':
    main()
