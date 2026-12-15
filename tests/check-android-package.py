"""Verify that the APK contains exactly the tested shared UI and sync modules."""
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
apk = Path(sys.argv[1])
allow_windows_crlf = sys.argv[2:] == ['--windows-crlf']
assert not sys.argv[2:] or allow_windows_crlf, 'Unexpected package check option'
with zipfile.ZipFile(apk) as archive:
    for name in ('index.html', 'platform-bridge.js', 'mirror-engine.js', 'peer-sync-engine.js', 'peer-sync-client.js'):
        expected = (root / 'shared' / name).read_bytes()
        packaged = archive.read('assets/' + name)
        # Windows checkouts can translate LF to CRLF before packaging text assets.
        # Allow this exact translation only when explicitly requested.
        assert packaged == expected or (
            allow_windows_crlf and b'\r' not in expected
            and packaged == expected.replace(b'\n', b'\r\n')
        ), name + ' differs from tested source'
print('Verified packaged Android UI, native bridge and both synchronization engines.')
