"""Use the on-device Speech Note service without taking over other apps' tasks."""

import directions
import json
import re
import shutil
import subprocess


SERVICE = "org.mkiol.Speech"
task = None


def call(method, *args):
    if not shutil.which("gdbus"):
        return ""
    try:
        result = subprocess.run(
            ["gdbus", "call", "--session", "--dest", SERVICE, "--object-path", "/",
             "--method", method, "--timeout", "2", "--", *args],
            capture_output=True, text=True, timeout=3, check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def property_value(name):
    return call("org.freedesktop.DBus.Properties.Get", SERVICE, name)


def poll():
    global task
    if task is not None:
        reply = call(SERVICE + ".KeepAliveTask", str(task))
        match = re.fullmatch(r"\(([1-9]\d*),\)", reply)
        if not match:
            task = None
    return task is not None


def voice_models(language="de"):
    models = property_value("TtsModels")
    prefix = language if language in directions.LOCALES else "en"
    entries = re.findall(r"'(" + prefix + r"_[a-z0-9_]*piper_[a-z0-9_]+)':\s*<\[\s*'[^']*'(?:,\s*(['\"])(.*?)\2)?", models)
    return [{"id": model, "label": label or model} for model, _, label in entries]


def speak(text, selected="", language="de"):
    global task
    if poll():
        return "busy"
    available = [entry["id"] for entry in voice_models(language)]
    preferred = "de_piper_lama_ole_155"
    model = selected if selected in available else (
        preferred if preferred in available else next(iter(available), "")
    )
    if not model:
        return "unavailable"
    if property_value("CurrentTask") != "(<-1>,)":
        return "busy"
    result = call(SERVICE + ".TtsPlaySpeech", json.dumps(text[:240], ensure_ascii=False), model)
    match = re.fullmatch(r"\((\d+),\)", result)
    if not match:
        return "unavailable"
    task = int(match[1])
    return "playing"


def stop():
    global task
    if task is not None:
        call(SERVICE + ".TtsStopSpeech", str(task))
        task = None
