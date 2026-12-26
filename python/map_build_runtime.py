"""Install pinned upstream map-building tools for Sailfish ARM64."""
import hashlib
from pathlib import Path
import platform
import shutil
import sys
import tarfile
import tempfile
from urllib.request import urlopen
import zipfile

RUNTIME = Path.home() / ".cache/osmsail-bw"
PLANETILER = (
    "https://github.com/onthegomap/planetiler/releases/download/v0.12.0/planetiler_linux_arm64.tar.gz",
    "4e7206e9aaa21941945fe9f98724041c872d61fb398d0bdf6954f801e495b813",
)
OSMIUM = (
    "https://files.pythonhosted.org/packages/23/bf/91594a92bfd5b3a8575643e02744cc7ecde5de082b001c7f3c7a5917417f/"
    "osmium-4.4.0-cp311-cp311-manylinux_2_26_aarch64.manylinux_2_28_aarch64.whl",
    "05576e9122fc29e40e7853afd6e43bf7223d8ae68a6c01a329c7d0e0b738d190",
)


def download(asset, path, report, stage):
    digest = hashlib.sha256()
    count = 0
    with urlopen(asset[0], timeout=45) as response, path.open("wb") as target:
        total = int(response.headers.get("Content-Length", "0"))
        while chunk := response.read(1024 * 1024):
            target.write(chunk)
            digest.update(chunk)
            count += len(chunk)
            report(stage, count, total)
    if digest.hexdigest() != asset[1]:
        raise ValueError(f"{stage}: Prüfsumme stimmt nicht überein.")


def ensure_runtime(report, runtime=RUNTIME):
    generator = runtime / "planetiler"
    wheel = runtime / "wheel"
    if generator.is_file() and (wheel / "osmium").is_dir():
        return runtime
    if platform.machine() != "aarch64" or sys.version_info[:2] != (3, 11):
        raise ValueError("Der Kartenbau benötigt ARM64 und Python 3.11.")
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".setup-", dir=runtime) as directory:
        work = Path(directory)
        if not generator.is_file():
            archive = work / "planetiler.tar.gz"
            download(PLANETILER, archive, report, "Planetiler herunterladen")
            with tarfile.open(archive, "r:gz") as bundle:
                with bundle.extractfile("planetiler") as source, (work / "planetiler").open("wb") as target:
                    shutil.copyfileobj(source, target)
            (work / "planetiler").chmod(0o755)
            (work / "planetiler").replace(generator)
        if not (wheel / "osmium").is_dir():
            archive = work / "osmium.whl"
            download(OSMIUM, archive, report, "Osmium herunterladen")
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(work / "wheel")
            if not wheel.exists():
                (work / "wheel").replace(wheel)
            else:
                shutil.copytree(work / "wheel", wheel, dirs_exist_ok=True)
    return runtime
