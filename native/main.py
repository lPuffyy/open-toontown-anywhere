"""Entry point for the native PC Open Toontown: Anywhere client."""

import argparse
import builtins
import json
import os
import ssl
import sys
import urllib.request

from native.device import NativeDeviceSettings
from native.paths import get_bundle_dir, get_etc_dir, get_resources_dir, get_user_data_dir
from native.wsproxy import LocalWSProxy, derive_ws_url


def _link_resources(base_dir, res_dir):
    """Make `<base_dir>/resources` point at the resources folder.

    The game code looks for `resources/phase_*/...` relative to the working
    directory. When a launcher installs the client and the resources side by
    side, they are not in the same folder, so link them. Best effort: a
    failure just leaves things as they were.
    """
    link = os.path.join(base_dir, 'resources')
    try:
        if os.path.lexists(link):
            return
        if os.path.normcase(os.path.abspath(res_dir)) == os.path.normcase(os.path.abspath(link)):
            return
        if os.name == 'nt':
            import subprocess
            subprocess.run(['cmd', '/c', 'mklink', '/J', link, os.path.abspath(res_dir)],
                           check=True, capture_output=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        else:
            os.symlink(os.path.abspath(res_dir), link)
    except Exception as exc:  # noqa: BLE001
        print('could not link resources: %s' % exc, file=sys.stderr)


def _ensure_overlay_on_path():
    """Prepend docker/overlay when running from a source checkout without installed Astron direct."""
    try:
        import direct.distributed.AstronClientRepository  # noqa: F401
        return
    except ImportError:
        pass
    overlay = os.path.join(get_bundle_dir(), 'docker', 'overlay')
    if os.path.isdir(overlay) and overlay not in sys.path:
        sys.path.insert(0, overlay)


def _fetch_gameconfig(server_url, timeout=5.0):
    """Fetch <server>/gameconfig.json when available, returning a JSON string or None."""
    base = (server_url or '').strip().rstrip('/')
    if not base:
        return None
    if '://' not in base:
        base = 'https://' + base
    url = base + '/gameconfig.json'
    ctx = None
    if url.lower().startswith('https://'):
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={'User-Agent': 'ToontownAnywhere-Native/0.1'})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read().decode('utf-8')
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return json.dumps(parsed)
    except Exception as exc:
        print('native: could not fetch %s (%s); using defaults' % (url, exc), flush=True)
    return None


def _run_selftest(etc_dir, res_dir, data_dir):
    """Verify otpy installation, DC files, native modules, and loopback proxy without opening a window."""
    lines = []
    import panda3d.otp  # noqa: F401
    import panda3d.toontown  # noqa: F401
    lines.append('otpy: OK')

    from panda3d.core import Filename
    from panda3d.direct import DCFile
    dc = DCFile()
    for name in ('otp.dc', 'toon.dc'):
        dc_path = os.path.join(etc_dir, name)
        if not dc.read(Filename.fromOsSpecific(dc_path)):
            raise RuntimeError('Failed to read DC file: %s' % dc_path)
    lines.append('dc_hash: 0x%08x' % (dc.getHash() & 0xFFFFFFFF))

    import otp.settings.Settings  # noqa: F401
    import toontown.launcher.QuickLauncher  # noqa: F401
    import toontown.toonbase.GameConfig as GameConfig
    os.environ['OT_GAMECONFIG'] = '{"gag_xp_boost": 2}'
    GameConfig.resetCache()
    assert GameConfig.get('gag_xp_boost', 1) == 2
    lines.append('gameconfig: OK')

    import native.gamepad  # noqa: F401
    import native.keybinds  # noqa: F401
    device = builtins.ttaDevice
    assert len(device.rows()) >= 1
    lines.append('device_rows: %d' % len(device.rows()))

    with LocalWSProxy('ws://127.0.0.1:1/ws') as proxy:
        assert isinstance(proxy.bound_port, int) and proxy.bound_port > 0
        lines.append('wsproxy_port: %d' % proxy.bound_port)

    lines.append('etc_dir: %s' % etc_dir)
    lines.append('resources_dir: %s' % res_dir)
    lines.append('data_dir: %s' % data_dir)
    lines.append('SELFTEST OK')
    report = '\n'.join(lines) + '\n'
    print(report, end='', flush=True)

    out_path = os.environ.get('TTA_SELFTEST_OUT')
    if out_path:
        parent = os.path.dirname(os.path.abspath(out_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(report)
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Open Toontown: Anywhere native desktop client')
    parser.add_argument('--server', default=os.environ.get('TTA_SERVER', ''), help='Server base URL (https://...)')
    parser.add_argument('--ws-url', default=os.environ.get('TTA_WS_URL', ''), help='Explicit WebSocket URL (wss://.../ws)')
    parser.add_argument('--token', default=os.environ.get('LOGIN_TOKEN', ''), help='Signed login token')
    parser.add_argument('--resources', default=os.environ.get('OT_RESOURCES_DIR', ''), help='Path to extracted resources/')
    parser.add_argument('--data-dir', default=os.environ.get('OT_USER_DATA_DIR', ''), help='Writable user data directory')
    parser.add_argument('--gameconfig', default=os.environ.get('OT_GAMECONFIG', ''), help='gameconfig JSON string or file path')
    parser.add_argument('--selftest', action='store_true', help='Run headless native client self-test and exit')
    return parser.parse_args(argv)


def _ensure_std_streams():
    """A windowed (no console) Windows build has no stdout/stderr; the launcher's log tee writes to them and would crash."""
    for name in ('stdout', 'stderr'):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, 'w'))
        if getattr(sys, '__%s__' % name, None) is None:
            setattr(sys, '__%s__' % name, getattr(sys, name))


def main(argv=None):
    _ensure_std_streams()
    os.environ['OT_NATIVE_CLIENT'] = '1'
    args = parse_args(argv)
    _ensure_overlay_on_path()

    try:
        data_dir = get_user_data_dir(args.data_dir or None)
    except OSError:
        if not args.selftest:
            raise
        import tempfile
        data_dir = os.path.join(tempfile.gettempdir(), 'ToontownAnywhere-selftest')
        os.makedirs(data_dir, exist_ok=True)
    os.environ['OT_USER_DATA_DIR'] = data_dir

    etc_dir = get_etc_dir()
    res_dir = get_resources_dir(args.resources or None)
    os.environ['OT_RESOURCES_DIR'] = res_dir

    if args.token:
        os.environ['LOGIN_TOKEN'] = args.token
    elif not os.environ.get('LOGIN_TOKEN'):
        os.environ['LOGIN_TOKEN'] = 'dev'

    if args.gameconfig:
        if os.path.isfile(args.gameconfig):
            with open(args.gameconfig, 'r', encoding='utf-8') as f:
                os.environ['OT_GAMECONFIG'] = f.read()
        else:
            os.environ['OT_GAMECONFIG'] = args.gameconfig
    elif args.server and not args.selftest:
        fetched = _fetch_gameconfig(args.server)
        if fetched:
            os.environ['OT_GAMECONFIG'] = fetched

    import otpy.install
    otpy.install.install()

    from panda3d.core import Filename, loadPrcFileData

    prc_path = os.path.join(etc_dir, 'Configrc.prc')
    if os.path.isfile(prc_path):
        with open(prc_path, 'r', encoding='utf-8') as f:
            prc_lines = [
                line for line in f
                if not line.lstrip().startswith(('dc-file ', 'model-path '))
            ]
        loadPrcFileData('Configrc.prc', ''.join(prc_lines))

    etc_parent = os.path.dirname(etc_dir)
    if os.path.isfile(os.path.join(etc_dir, 'twhitelist.dat')) and not args.selftest:
        _link_resources(etc_parent, res_dir)
        try:
            os.chdir(etc_parent)
            # Panda keeps its own working folder and ignores os.chdir, so the
            # game's relative etc/ and resources/ paths need this as well.
            from panda3d.core import VirtualFileSystem
            VirtualFileSystem.get_global_ptr().chdir(Filename.from_os_specific(etc_parent))
        except OSError:
            pass

    etc_panda = Filename.fromOsSpecific(etc_dir).getFullpath()
    res_panda = Filename.fromOsSpecific(res_dir).getFullpath()
    # A packaged build ships etc/Configrc.prc next to the exe, which Panda loads
    # on its own and which already names the DC files; adding them again would
    # read each DC file twice ("Duplicate typedef name").
    from panda3d.core import ConfigVariableList
    prc_lines = [
        'window-title Toontown: Anywhere',
        'aspect-ratio 0',
        'model-path %s' % res_panda,
    ]
    if ConfigVariableList('dc-file').getNumUniqueValues() == 0:
        prc_lines += [
            'dc-file %s/toon.dc' % etc_panda,
            'dc-file %s/otp.dc' % etc_panda,
        ]
    loadPrcFileData('native-client-paths', '\n'.join(prc_lines))

    device = NativeDeviceSettings(os.path.join(data_dir, 'device_settings.json'))
    device.apply_startup_prc()
    builtins.ttaDevice = device

    if args.selftest:
        return _run_selftest(etc_dir, res_dir, data_dir)

    ws_url = args.ws_url.strip() or derive_ws_url(args.server)
    proxy = None
    if ws_url:
        proxy = LocalWSProxy(ws_url)
        port = proxy.start()
        os.environ['GAME_SERVER'] = '127.0.0.1:%d' % port
        loadPrcFileData('native-ws-proxy', 'server-failover')

    try:
        from toontown.launcher.QuickLauncher import QuickLauncher
        launcher = QuickLauncher()
        launcher.notify.info('Reached end of native.main.')
    finally:
        if proxy is not None:
            proxy.stop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
