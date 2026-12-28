"""Opt-in startup diagnostics and local export."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile

from map_storage import SETTINGS, write_setting

PREFERENCE = SETTINGS.with_name("diagnostics.json")
LOG_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "osmsail-maplibre/diagnostics"
LEVELS = ("off", "errors", "standard", "verbose")
MAX_LOG_BYTES = 2 * 1024 * 1024
HISTORY_LIMIT = 10
LOG_NAME = re.compile(r"osmsail-\d{8}-\d{6}-[A-Za-z0-9_]+\.log")


def level():
    try:
        value = json.loads(PREFERENCE.read_text())
        return value if value in LEVELS else "off"
    except (OSError, ValueError):
        return "off"


def set_level(value):
    if value not in LEVELS:
        return False
    try:
        write_setting(PREFERENCE, value)
        return True
    except OSError:
        return False


def logs():
    return sorted((p.name for p in LOG_DIR.glob("osmsail-*.log")
                   if LOG_NAME.fullmatch(p.name) and p.is_file()), reverse=True)


def status():
    return {"level": level(), "logs": logs()}


def export(name):
    if not LOG_NAME.fullmatch(name):
        return ""
    folder = Path.home() / "Documents"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (LOG_DIR / name).open("rb") as source, tempfile.NamedTemporaryFile(
            dir=folder, prefix=Path(name).stem + "-", suffix=".log", delete=False,
        ) as target:
            shutil.copyfileobj(source, target)
            return str(target.name)
    except OSError:
        return ""


def launch():
    args = ["/usr/bin/sailfish-qml", "harbour-osmsail", *sys.argv[1:]]
    mode = level()
    if mode == "off":
        os.execv(args[0], args)
    os.umask(0o077)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        for old in logs()[HISTORY_LIMIT - 1:]:
            (LOG_DIR / old).unlink(missing_ok=True)
        log = tempfile.NamedTemporaryFile(dir=LOG_DIR, prefix=datetime.now().strftime(
            "osmsail-%Y%m%d-%H%M%S-"), suffix=".log", delete=False)
    except OSError:
        os.execv(args[0], args)
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONFAULTHANDLER="1")
    env["QT_LOGGING_RULES"] = {
        "errors": "*.debug=false;*.info=false;*.warning=false",
        "standard": "*.debug=false",
        "verbose": "*.debug=true;qt.quick.*.debug=false;qt.qpa.*.debug=false",
    }[mode].replace(";", "\n")
    with log:
        log.write(f"Start {datetime.now().astimezone().isoformat()} | level={mode}\n".encode())
        log.flush()
        child = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

        def forward(signum, _frame):
            if child.poll() is None:
                child.send_signal(signum)

        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(signum, forward)
        with child.stdout as output:
            for chunk in iter(lambda: output.read1(8192), b""):
                available = MAX_LOG_BYTES - log.tell()
                if available > 0:
                    log.write(chunk[:available])
                    log.flush()
        code = child.wait()
        if log.tell() >= MAX_LOG_BYTES:
            log.write(b"\nLog size limit reached.\n")
        log.write(f"End {datetime.now().astimezone().isoformat()} | exit={code}\n".encode())
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(launch())
