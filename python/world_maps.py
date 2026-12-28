"""Worldwide region catalogue from Geofabrik."""
import fcntl
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

from map_storage import map_folder
from map_build_runtime import ensure_runtime
from urllib.parse import urlsplit
from urllib.request import urlopen

INDEX = "https://download.geofabrik.de/index-v1.json"


def catalog():
    try:
        with urlopen(INDEX, timeout=20) as response:
            payload = response.read(24 * 1024 * 1024 + 1)
        if len(payload) > 24 * 1024 * 1024:
            raise ValueError("Katalog zu groß")
        return {"entries": regions(json.loads(payload))}
    except (OSError, ValueError, KeyError, TypeError):
        return {"error": "Der Geofabrik-Katalog konnte nicht geladen werden."}


def regions(index):
    items = {feature["properties"]["id"]: feature["properties"] for feature in index["features"]}
    entries = []
    groups = {item.get("parent") for item in items.values()}
    for key, item in items.items():
        url = urlsplit(item.get("urls", {}).get("pbf", ""))
        if url.scheme != "https" or url.netloc != "download.geofabrik.de" or not url.path.endswith(".osm.pbf"):
            continue
        parents = []
        parent = item.get("parent")
        seen = {key}
        while parent in items and parent not in seen:
            seen.add(parent)
            parents.append(items[parent]["name"])
            parent = items[parent].get("parent")
        parents.reverse()
        entries.append({"key": key, "name": item["name"], "group": " › ".join(parents),
                        "parent": item.get("parent", ""), "branch": key in groups, "url": url.geturl()})
    return sorted(entries, key=lambda row: (row["group"].casefold(), row["name"].casefold()))


JOB_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "osmsail-maplibre"
JOB_FILE = JOB_DIR / "map-build.json"
UNIT = "osmsail-map-builder.service"


def write_job(job, target=None):
    target = JOB_FILE if target is None else target
    with tempfile.NamedTemporaryFile(mode="w", dir=JOB_DIR, delete=False) as file:
        pending = Path(file.name)
        try:
            json.dump(job, file)
            file.flush()
            pending.replace(target)
        finally:
            pending.unlink(missing_ok=True)


def read_job():
    try:
        return json.loads(JOB_FILE.read_text())
    except (OSError, ValueError):
        return {}


def build_steps(job):
    """Report the current region only, including after a UI restart."""
    stage = job.get("stage")
    if not job.get("key") or not stage:
        return []
    steps = ["OSM-Rohdaten herunterladen"]
    if job.get("routing_only"):
        steps.append("Routingindex erstellen")
    elif job.get("rebuild"):
        steps.append("Offline-POIs indexieren")
    else:
        if job.get("include_routing", True):
            steps.append("Routingindex erstellen")
        steps.extend(["Karte erzeugen", "Offline-Adressindex erstellen",
                      "Offline-Ortsindex erstellen", "Offline-POIs indexieren", "Karte und Adressindex installieren"])
    if stage in ("OSM-Daten einlesen", "Kartenobjekte erzeugen", "Kacheln komprimieren und schreiben"):
        stage = "Karte erzeugen"
    result = next((r for r in job.get("results", []) if r["key"] == job["key"]), {})
    done = bool(result.get("path"))
    failed = bool(result.get("error") or job.get("error"))
    current = steps.index(stage) if stage in steps else -1
    return [{"label": label, "state": "done" if done or i < current else
             "waiting" if i != current else "failed" if failed else "active"}
            for i, label in enumerate(steps)]


def job_status():
    job = read_job()
    if job.get("running"):
        active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", UNIT]).returncode == 0
        if not active:
            job.update(running=False, error="Die Kartenerstellung wurde unterbrochen.")
    job["steps"] = build_steps(job)
    job["installed"] = [path.stem for path in map_folder().glob("*.pmtiles")]
    return job


def start_job(keys, hidden=None, rebuild=False, routing_only=False, include_routing=True):
    rebuild = rebuild or routing_only
    if not keys or not all(isinstance(key, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key, re.I)
                           for key in keys):
        return {"error": "Ungültige Kartenauswahl."}
    JOB_DIR.mkdir(parents=True, exist_ok=True)
    with (JOB_DIR / "map-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = job_status()
        if current.get("running"):
            return current
        job = {"keys": list(dict.fromkeys(keys)), "excluded": hidden or [], "rebuild": rebuild, "routing_only": routing_only, "running": True, "started": time.time(),
               "include_routing": bool(include_routing), "stage": "Kartenerstellung starten", "results": []}
        write_job(job)
        try:
            subprocess.run(["systemd-run", "--user", "--collect", "--unit=" + UNIT,
                            "/usr/bin/python3", str(Path(__file__).resolve()), "--worker"],
                           check=True, capture_output=True, text=True)
        except (OSError, subprocess.SubprocessError):
            job.update(running=False, error="Der Hintergrunddienst konnte nicht gestartet werden.")
            write_job(job)
        return job_status()


def cancel_job():
    with (JOB_DIR / "map-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = job_status()
        if job.get("running"):
            stopped = subprocess.run(["systemctl", "--user", "stop", UNIT], capture_output=True)
            if stopped.returncode:
                return {**job_status(), "error": "Die Kartenerstellung konnte nicht abgebrochen werden."}
            job = read_job()
            job.update(running=False, error="Kartenerstellung abgebrochen.")
            write_job(job)
        return job_status()


class BuildCancelled(Exception):
    pass


def cancel_worker(*_):
    raise BuildCancelled


def run_job():
    job = read_job()
    if not job.get("running"):
        return

    signal.signal(signal.SIGTERM, cancel_worker)

    history_path = JOB_DIR / "map-build-times.json"
    try:
        history = json.loads(history_path.read_text())
    except (OSError, ValueError):
        history = {}

    def record_stage(now):
        if stage_started is not None:
            stage = job["stage"]
            durations[stage] = durations.get(stage, 0) + now - stage_started

    def progress(stage, received=0, total=0):
        nonlocal stage_started, input_bytes
        if stage == "OSM-Rohdaten herunterladen":
            input_bytes = max(input_bytes, total, received)
        if stage_started is None or job.get("stage") != stage:
            now = time.monotonic()
            record_stage(now)
            stage_started = now
            estimate = history.get(key, {}).get(stage)
            scaled = False
            if estimate is None and input_bytes and stage not in (
                "Katalog prüfen", "Planetiler herunterladen", "Osmium herunterladen",
                "OSM-Rohdaten herunterladen", "Karte und Adressindex installieren",
            ):
                candidates = [sample for sample in history.values()
                              if sample.get("_input_bytes", 0) > 0 and sample.get(stage, 0) > 0]
                if candidates:
                    sample = min(candidates, key=lambda item: abs(math.log(input_bytes / item["_input_bytes"])))
                    estimate = sample[stage] * input_bytes / sample["_input_bytes"]
                    scaled = True
            job.update(stage_started=time.time(), stage_estimate=estimate, stage_estimate_scaled=scaled)
        job.update(stage=stage, received=received, total=total)
        write_job(job)

    try:
        for index, key in enumerate(job["keys"], 1):
            durations = {}
            input_bytes = 0
            stage_started = None
            job.update(key=key, position=index)
            progress("Katalog prüfen")
            result = (build(key, progress, job["excluded"], job.get("rebuild", False), job.get("routing_only", False),
                            job.get("include_routing", True))
                      if "excluded" in job else build(key, progress))
            record_stage(time.monotonic())
            if "path" in result and not job.get("rebuild"):
                history[key] = {stage: round(seconds, 1) for stage, seconds in durations.items()}
                history[key]["_input_bytes"] = input_bytes
                write_job(history, history_path)
            job["results"].append({"key": key, **result})
            write_job(job)
    except BuildCancelled:
        job["error"] = "Kartenerstellung abgebrochen."
    except Exception as error:
        job["error"] = f"Kartenerstellung fehlgeschlagen: {error}"
    finally:
        job["running"] = False
        write_job(job)


def build(key, report=lambda *_: None, hidden=None, rebuild=False, routing_only=False, include_routing=True):
    rebuild = rebuild or routing_only
    indexer = Path(__file__).resolve().parent.parent / "tools/build-address-index.py"
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key, re.I):
        return {"error": "Ungültige Region."}
    folder = map_folder().resolve()
    target = folder / (key + ".pmtiles")
    addresses = target.with_suffix(".addresses.sqlite")
    routing = target.with_suffix(".routing.sqlite")
    pois = target.with_suffix(".pois.sqlite")
    if rebuild and not target.is_file():
        return {"error": "Region nicht gefunden."}
    if not rebuild and (target.exists() or addresses.exists() or pois.exists() or routing.exists()):
        return {"error": "Karte oder Adressindex ist bereits vorhanden."}
    report("Katalog prüfen")
    listing = catalog()
    entry = next((entry for entry in listing.get("entries", []) if entry["key"] == key), None)
    if entry is None:
        return {"error": listing.get("error", "Region nicht gefunden.")}
    if entry.get("branch") and not rebuild:
        return {"error": "Ungültige Kartenauswahl."}
    started = time.monotonic()
    try:
        runtime = ensure_runtime(report)
        generator = runtime / "planetiler"
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".osmsail-build-", dir=folder) as directory:
            work = Path(directory)
            extract = work / "region.osm.pbf"
            report("OSM-Rohdaten herunterladen")
            with urlopen(entry["url"], timeout=45) as response, extract.open("wb") as file:
                total = int(response.headers.get("Content-Length", 0))
                count = 0
                last_report = 0
                while chunk := response.read(1024 * 1024):
                    file.write(chunk)
                    count += len(chunk)
                    now = time.monotonic()
                    if now - last_report >= 0.25:
                        report("OSM-Rohdaten herunterladen", count, total)
                        last_report = now
            if routing_only or (not rebuild and include_routing):
                report("Routingindex erstellen")
                script = Path(__file__).with_name("street_graph.py")
                subprocess.run(["/usr/bin/python3", str(script), str(extract), str(work / "routing.sqlite")],
                               env=dict(os.environ, PYTHONPATH=str(runtime / "wheel")), check=True)
                if routing_only:
                    if not target.is_file():
                        raise ValueError("Region nicht gefunden.")
                    (work / "routing.sqlite").replace(routing)
                    return {"path": str(target), "seconds": round(time.monotonic() - started)}
            if not rebuild:
                archive = work / "region.pmtiles"
                report("Karte erzeugen")
                with subprocess.Popen(
                    [str(generator), "shortbread", "--osm-path=" + str(extract),
                     "--output=" + str(archive), "--storage=mmap", "--threads=4"],
                    cwd=runtime, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                ) as process:
                    phases = {"osm_pass1": "OSM-Daten einlesen", "osm_pass2": "Kartenobjekte erzeugen",
                              "archive": "Kacheln komprimieren und schreiben"}
                    last = ""
                    for line in process.stdout:
                        phase = next((label for key, label in phases.items() if f"[{key}]" in line), "")
                        if phase and phase != last:
                            report(phase)
                            last = phase
                    if process.wait():
                        raise ValueError("Planetiler konnte die Karte nicht erzeugen.")
                report("Offline-Adressindex erstellen")
                subprocess.run([sys.executable if Path(sys.executable).name.startswith("python") else "/usr/bin/python3",
                                str(indexer), str(extract), str(work / "addresses.sqlite")],
                               env=dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (runtime / "wheel", indexer.parent.parent / "python")))),
                               check=True)
                report("Offline-Ortsindex erstellen")
                subprocess.run(["/usr/bin/python3", str(indexer.with_name("build-place-index.py")),
                                str(extract), str(work / "addresses.sqlite")],
                               env=dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (runtime / "wheel", indexer.parent.parent / "python")))),
                               check=True)
            report("Offline-POIs indexieren")
            selection = work / "selection.json"
            selection.write_text(json.dumps(hidden or []))
            subprocess.run(["/usr/bin/python3", str(indexer.with_name("build-poi-index.py")),
                            str(extract), str(work / "pois.sqlite"), str(selection)],
                           env=dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (runtime / "wheel", indexer.parent.parent / "python")))),
                           check=True)
            if rebuild:
                if not target.is_file():
                    raise ValueError("Region nicht gefunden.")
                (work / "pois.sqlite").replace(pois)
                return {"path": str(target), "seconds": round(time.monotonic() - started)}
            report("Karte und Adressindex installieren")
            os.link(work / "addresses.sqlite", addresses)
            try:
                os.link(work / "pois.sqlite", pois)
                try:
                    if include_routing:
                        os.link(work / "routing.sqlite", routing)
                    try:
                        os.link(archive, target)
                    except OSError:
                        if include_routing:
                            routing.unlink()
                        raise
                except OSError:
                    pois.unlink()
                    raise
            except OSError:
                addresses.unlink()
                raise
        return {"path": str(target), "seconds": round(time.monotonic() - started)}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {"error": f"Kartenerstellung fehlgeschlagen: {error}"}


if __name__ == "__main__" and sys.argv[1:] == ["--worker"]:
    run_job()
