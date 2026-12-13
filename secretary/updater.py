"""One-click updates from GitHub Releases (packaged app only).

check()  -> is a newer non-draft, non-prerelease release out?
start()  -> download the installer for this OS, verify it, then hand over to a small
            detached helper script that waits for this app to quit, installs the new
            version in place and relaunches it. The caller then shuts the app down.

Verification before anything is installed:
  macOS    the new .app must be signed by our Developer ID team (TEAM_ID); the DMG must
           also match SHA256SUMS.txt for every update.
  Windows  the installer must match SHA256SUMS.txt from the same release (the installer
           itself isn't code-signed), otherwise we refuse.
If an in-place install isn't possible (running from the DMG, App Translocation, no write
access), we fall back to opening the downloaded installer for a manual install.
"""
import errno
import hashlib
import http.client
import socket
import urllib.error
import json
import os
import platform
import re
import shlex
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from . import __version__, paths

REPO = "StellarStar255/stellar_central_secretary"
TEAM_ID = "3QCL9WNFBB"
API = os.environ.get("SECRETARY_UPDATE_API", f"https://api.github.com/repos/{REPO}/releases/latest")
APP_NAME = "Stellar Secretary"
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
CHECK_EVERY = 6 * 3600

_lock = threading.Lock()
_operation = threading.Lock()
_state = {"current": __version__, "latest": None, "available": False, "notes": "", "url": None,
          "checked_at": 0, "phase": "idle", "progress": 0, "error": None}
# phase: idle | checking | downloading | verifying | installing | manual | error


def supported():
    return paths.FROZEN and (MAC or WINDOWS or sys.platform.startswith('linux') and platform.machine() in ('x86_64','AMD64'))


def _windows_recovery_copy():
    if WINDOWS and paths.FROZEN:
        root = Path(sys.executable).resolve().parent
        if (root / '.stellar-recovery').is_file():
            return root
    return None


def _windows_update_log(result):
    updates = (paths.DATA_DIR / 'updates').resolve()
    version = result.get('version')
    saved_log = result.get('installer_log')
    if isinstance(saved_log, str) and saved_log:
        candidate = Path(saved_log)
    elif isinstance(version, str) and re.fullmatch(r'\d+\.\d+\.\d+', version):
        candidate = updates / version / 'installer.log'
    else:
        return None
    try:
        log = candidate.resolve(strict=True)
        if log.is_relative_to(updates) and log.name == 'installer.log' and log.is_file():
            return log
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def open_windows_update_log():
    from .windows_update import last_result
    log = _windows_update_log(last_result()) if WINDOWS else None
    if log is None:
        raise ValueError('找不到更新日志。')
    try:
        os.startfile(str(log))
    except OSError as error:
        raise ValueError('无法打开更新日志。') from error
    return {'ok': True}


def _repaired_installation(result, installation_healthy):
    if not paths.FROZEN or installation_healthy is None or result.get('phase') not in ('error','rolled_back'):
        return False
    target = result.get('version')
    failed_at = result.get('updated')
    if not isinstance(target, str) or not re.fullmatch(r'\d+\.\d+\.\d+', target):
        return False
    if not isinstance(failed_at, (int, float)) or not 0 < failed_at or _vtuple(target) > _vtuple(__version__):
        return False
    marker = Path(sys.executable).resolve().parent / '.stellar-installed-version'
    try:
        if marker.stat().st_mtime <= failed_at or marker.read_text(encoding='ascii').strip() != __version__:
            return False
    except (OSError, UnicodeError):
        return False
    return installation_healthy()


def status(installation_healthy=None):
    with _lock:
        value = {**_state, "supported": supported()}
    if WINDOWS:
        from .windows_update import last_result
        result = last_result()
        copy = _windows_recovery_copy()
        if copy is None and _repaired_installation(result, installation_healthy):
            result = {}
        if copy is not None or result.get('phase') == 'rolled_back':
            original = re.fullmatch(r'(.+)\.restore-[a-f0-9]{32}', copy.name) if copy else None
            value['recovery'] = {'kind': 'copy' if copy else 'rolled_back',
                                 'original_install_dir': str(copy.with_name(original[1])) if original else '',
                                 'has_log': _windows_update_log(result) is not None}
        elif value['phase'] in ('idle','error') and not value['error'] and result.get('phase') == 'error':
            value['error'] = '上次 Windows 更新未完成：'+str(result.get('error',''))
    if value['phase'] in ('idle','error') and not value['error'] and not value.get('recovery'):
        from .update_transaction import last_result
        result=last_result()
        if result.get('phase') in ('error','rolled_back') and not (WINDOWS and _repaired_installation(result, installation_healthy)):
            value['error']=str(result.get('error',''))
    return value


def _set(**kw):
    with _lock:
        _state.update(kw)


def _vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _transient(error):
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (408, 429, 500, 502, 503, 504)
    reason = getattr(error, 'reason', error)
    if isinstance(reason, OSError) and reason.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
        return True
    return isinstance(reason, (TimeoutError, ConnectionError, socket.gaierror,
                               http.client.IncompleteRead, ssl.SSLEOFError))


def _retry(operation):
    # Retry network reads only. Never replay verification, backup or installation.
    for attempt in range(3):
        try:
            return operation()
        except (OSError, http.client.IncompleteRead) as exc:
            if not _transient(exc):
                raise
            delay = 2 ** attempt
            if isinstance(exc, urllib.error.HTTPError):
                hint = (exc.headers or {}).get('Retry-After')
                exc.close()
                if hint:
                    if not hint.isdigit() or len(hint)>2 or int(hint)>15:
                        raise
                    delay = max(delay, int(hint))
            if attempt==2:
                raise RuntimeError('连接更新服务器失败。请检查网络或代理后重试。') from exc
            time.sleep(delay)


def _read(url):
    def fetch():
        with _get(url) as response:
            return response.read()
    return _retry(fetch)


def _get(url, timeout=20, offset=0):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": f"{APP_NAME}/{__version__}"})
    if offset:
        req.add_header('Range',f'bytes={offset}-')
    return urllib.request.urlopen(req, timeout=timeout)


def _asset_pattern():
    if MAC:
        return re.compile(r"-macos-" + ("arm64" if platform.machine() == "arm64" else "x64") + r"\.dmg$")
    if sys.platform.startswith('linux'):
        from .linux_update import install_kind
        suffix=r'\.deb' if install_kind()=='deb' else r'\.tar\.gz'
        return re.compile(r'-linux-x64'+suffix+'$')
    return re.compile(r"-windows-x64-setup\.exe$")


def check():
    """Ask GitHub for the latest release. Never raises; errors land in status()."""
    if not _operation.acquire(blocking=False):
        return status()
    _set(phase="checking", error=None)
    try:
        rel = json.loads(_read(API))
        if rel.get("draft") or rel.get("prerelease"):
            raise RuntimeError("没有可用的正式版本")
        latest = rel["tag_name"].lstrip("v")
        if not re.fullmatch(r"\d+\.\d+\.\d+", latest):
            raise RuntimeError("无效的版本号")
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        pattern = _asset_pattern()
        assets = {n: u for n, u in assets.items() if Path(n).name == n and '/' not in n and '\\' not in n}
        installer = next((u for n, u in assets.items() if pattern.search(n)), None)
        _set(latest=latest, notes=rel.get("body") or "", url=rel.get("html_url"),
             available=_vtuple(latest) > _vtuple(__version__) and installer is not None and "SHA256SUMS.txt" in assets,
             installer=installer, sums=assets.get("SHA256SUMS.txt"),
             installer_name=next((n for n in assets if pattern.search(n)), None),
             checked_at=time.time(), phase="idle")
    except Exception as e:
        reason = getattr(e, 'reason', e)
        if isinstance(e, RuntimeError):
            message = str(e)
        elif isinstance(reason, ssl.SSLCertVerificationError):
            print('Update certificate validation failed:', e, file=sys.stderr, flush=True)
            message = '无法验证更新服务器证书。请检查系统证书或代理设置。'
        else:
            message = f"检查更新失败：{e}"
        _set(phase="idle", available=False, error=message, checked_at=time.time())
    finally:
        _operation.release()
    return status()


def check_periodically():
    """Background loop for the packaged app: check shortly after launch, then every few hours."""
    if not supported():
        return

    def loop():
        time.sleep(15)
        while True:
            if _state["phase"] in ("idle", "error"):
                check()
            time.sleep(CHECK_EVERY)
    threading.Thread(target=loop, daemon=True).start()


# ---------- download & verify ----------

def _download(url, dest):
    # Only resume bytes received during this attempt. A 200 means the server
    # ignored Range, so truncate the partial copy before reading from byte zero.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='download-') as folder:
        partial = Path(folder)/'installer.part'
        def transfer():
            offset = partial.stat().st_size if partial.exists() else 0
            try:
                response = _get(url, timeout=60, offset=offset)
            except urllib.error.HTTPError as exc:
                if not offset or exc.code!=416:
                    raise
                exc.close()
                partial.unlink()
                raise ConnectionResetError('Range rejected') from exc
            with response as r:
                length = int(r.headers.get('Content-Length') or 0)
                if r.status==206:
                    span = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
                    if (not span or int(span[1])!=offset or int(span[2])+1!=int(span[3])
                            or int(span[3])<=offset or (length and offset+length!=int(span[3]))):
                        partial.unlink(missing_ok=True)
                        raise ConnectionResetError('Unexpected download range')
                    total = int(span[3])
                elif r.status==200:
                    total,offset = length,0
                else:
                    raise RuntimeError('连接更新服务器失败。请检查网络或代理后重试。')
                done = offset
                with partial.open('ab' if offset else 'wb') as f:
                    while chunk := r.read(1 << 16):
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            _set(progress=min(99,done*100//total))
                if not done or (total and done!=total):
                    raise ConnectionResetError('Incomplete download')
        _retry(transfer)
        partial.replace(dest)
        _set(progress=100)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _expected_sha(sums_url, name):
    if not sums_url:
        return None
    for line in _read(sums_url).decode().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    return None


def _verify_mac_app(app):
    """The app must be validly signed by our team."""
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True,
                   capture_output=True)
    info = subprocess.run(["codesign", "-dv", str(app)], capture_output=True, text=True).stderr
    if f"TeamIdentifier={TEAM_ID}" not in info:
        raise RuntimeError("新版本的签名不是本项目的开发者，已拒绝安装")


# ---------- install ----------

def _current_app_bundle():
    """/…/Stellar Secretary.app for the running app (macOS)."""
    exe = Path(sys.executable).resolve()
    for p in exe.parents:
        if p.suffix == ".app":
            return p
    return None


def _can_replace_in_place(bundle):
    s = str(bundle)
    return bool(bundle) and "/AppTranslocation/" not in s and not s.startswith("/Volumes/") \
        and os.access(bundle.parent, os.W_OK)


def _mac_install(dmg, work, expected_sha, desktop=True, before_handoff=None):
    bundle = _current_app_bundle()
    if not _can_replace_in_place(bundle):
        subprocess.Popen(["open", str(dmg)])  # let the user drag it to Applications
        _set(phase="manual", error=None)
        return False
    from .update_transaction import prepare
    return prepare(dmg,work,expected_sha,status()['latest'],desktop=desktop,kind='mac',before_handoff=before_handoff)


def _windows_install(setup, work, expected_sha, desktop=False, before_handoff=None):
    from .update_transaction import prepare
    return prepare(setup,work,expected_sha,status()['latest'],desktop=desktop,kind='windows',before_handoff=before_handoff)


def start(on_ready_to_quit, desktop=False, before_install=None, before_handoff=None):
    """Download + verify + hand over to the installer helper, in the background.
    Calls on_ready_to_quit() once the helper is waiting for us to exit."""
    if _windows_recovery_copy() is not None:
        raise ValueError('当前正在运行恢复副本，请先修复原安装。')
    if not supported():
        raise RuntimeError("只有安装版支持自动更新；源码运行请用 git pull")
    st = status()
    if not st["available"]:
        raise RuntimeError("没有可用的新版本")
    if st["phase"] in ("downloading", "verifying", "installing"):
        return

    if not _operation.acquire(blocking=False):
        return
    _set(phase="downloading", progress=0, error=None)

    def run():
        try:
            work = paths.DATA_DIR / "updates" / st["latest"]
            work.mkdir(parents=True, exist_ok=True)
            name = st["installer_name"]
            if Path(name).name != name or '/' in name or '\\' in name:
                raise RuntimeError("无效的安装包文件名")
            dest = work / name
            _set(phase="downloading", progress=0, error=None)
            expected = _expected_sha(st.get("sums"), st["installer_name"])
            if not expected:
                raise RuntimeError("这个版本没有提供校验文件，为了安全不自动安装，请到 Release 页面手动下载")
            if not dest.is_file() or dest.is_symlink() or _sha256(dest)!=expected:
                _download(st["installer"], dest)
            _set(phase="verifying")
            if _sha256(dest) != expected:
                raise RuntimeError("下载的文件校验失败（SHA256 不一致），已删除，请稍后重试")
            if before_install:
                before_install()
            _set(phase="installing")
            if MAC:ready=_mac_install(dest,work,expected,desktop=desktop,before_handoff=before_handoff)
            elif WINDOWS:ready=_windows_install(dest,work,expected,desktop=desktop,before_handoff=before_handoff)
            else:
                from .linux_update import install_kind,ManualInstall
                from .update_transaction import prepare
                try:ready=prepare(dest,work,expected,st['latest'],desktop=desktop,kind=install_kind(),before_handoff=before_handoff)
                except ManualInstall as error:
                    from .system_integration import open_browser
                    open_browser(work.as_uri());_set(phase='manual',error=str(error));ready=False
            if ready:
                on_ready_to_quit()
        except Exception as e:
            reason = getattr(e,'reason',e)
            message = ('无法验证更新服务器证书。请检查系统证书或代理设置。'
                       if isinstance(reason,ssl.SSLCertVerificationError) else str(e))
            _set(phase="error", error=message)
            print('Update failed:', str(e), file=sys.stderr, flush=True)
            try:
                if "dest" in locals() and "校验失败" in str(e):
                    dest.unlink(missing_ok=True)
            except OSError:
                pass
        finally:
            _operation.release()
    threading.Thread(target=run, daemon=True).start()
