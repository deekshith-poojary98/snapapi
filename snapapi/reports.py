from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path


def write_json_report(payload, path):
    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, default=_json_default) + "\n", encoding="utf-8")


def write_junit_report(payload, path):
    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)

    suites_el = ET.Element(
        "testsuites",
        name="snapapi",
        tests=str(payload.get("total", 0)),
        failures=str(payload.get("failed", 0)),
        errors=str(sum(1 for suite in payload.get("suites", []) if suite.get("error"))),
        skipped=str(payload.get("skipped", 0)),
        time=_seconds(payload.get("duration_ms", 0)),
    )
    for suite in payload.get("suites", []):
        suite_el = ET.SubElement(
            suites_el,
            "testsuite",
            name=suite.get("name") or "suite",
            tests=str(suite.get("total", 0)),
            failures=str(suite.get("failed", 0)),
            errors="1" if suite.get("error") else "0",
            skipped=str(suite.get("skipped", 0)),
            time=_seconds(suite.get("duration_ms", 0)),
        )
        if suite.get("source"):
            suite_el.set("file", str(suite["source"]))
        if suite.get("error"):
            error_el = ET.SubElement(
                suite_el,
                "error",
                message=_xml_text(suite.get("error_name") or "SUITE-SETUP"),
            )
            error_el.text = _xml_text(suite["error"])
        for test in suite.get("tests", []):
            case = ET.SubElement(
                suite_el,
                "testcase",
                name=test.get("name") or "test",
                classname="snapapi",
                time=_seconds(test.get("duration_ms", 0)),
            )
            status = test.get("status")
            if status == "failed":
                error = test.get("error") or "failed"
                failure = ET.SubElement(case, "failure", message=_xml_text(error.splitlines()[0]))
                failure.text = _xml_text(error)
            elif status == "skipped":
                ET.SubElement(case, "skipped")

    tree = ET.ElementTree(suites_el)
    ET.indent(tree, space="  ")
    tree.write(target, encoding="utf-8", xml_declaration=True)


def write_html_report(payload, path):
    from snapapi.html_report import render_html_report

    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_html_report(payload), encoding="utf-8")


_JSON_TOKEN_RE = re.compile(
    r'("(?:\\.|[^"\\])*")(\s*:)?'
    r"|(-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"|(true|false|null)"
    r"|([\[\]{},:])"
    r"|(\s+)"
    r"|([^\s\[\]{},:\"]+)"
)


def _highlight_json(text):
    parts = []
    for match in _JSON_TOKEN_RE.finditer(text):
        string, colon, number, literal, punct, space, other = match.groups()
        if string is not None:
            klass = "tok-key" if colon else "tok-str"
            parts.append(f'<span class="{klass}">{_xml_text(string)}</span>')
            if colon:
                parts.append(f'<span class="tok-p">{_xml_text(colon)}</span>')
        elif number is not None:
            parts.append(f'<span class="tok-num">{_xml_text(number)}</span>')
        elif literal is not None:
            parts.append(f'<span class="tok-kw">{_xml_text(literal)}</span>')
        elif punct is not None:
            parts.append(f'<span class="tok-p">{_xml_text(punct)}</span>')
        elif space is not None:
            parts.append(space)
        else:
            parts.append(_xml_text(other or match.group(0)))
    return "".join(parts)


def _status_class(code):
    try:
        number = int(code)
    except (TypeError, ValueError):
        return ""
    if 200 <= number < 300:
        return "ok"
    if 300 <= number < 400:
        return "warn"
    if number >= 400:
        return "bad"
    return ""


def build_report_payload(suite_results, meta=None):
    suites = [result.to_dict() for result in suite_results]
    total = sum(item["total"] for item in suites)
    passed = sum(item["passed"] for item in suites)
    failed = sum(item["failed"] for item in suites)
    skipped = sum(item["skipped"] for item in suites)
    duration_ms = sum(item["duration_ms"] for item in suites)
    return {
        "ok": all(item.get("ok", item["failed"] == 0) for item in suites),
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "duration_ms": round(duration_ms, 3),
        **({"meta": meta} if meta else {}),
        "suites": suites,
    }


def run_meta(argv=None, profile=None, env_file=None, started=None, suite_results=()):
    """What a report says about the run: version, time, command, git, platform."""
    import platform
    import sys

    from snapapi.version import __version__

    started = started if started is not None else time.time()
    meta = {
        "version": __version__,
        "started": time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime(started)),
        "command": _command_line(argv),
        "profile": profile or None,
        "env_file": Path(env_file).name if env_file else None,
        "base_urls": sorted({result.base_url for result in suite_results if getattr(result, "base_url", None)}),
        "git": _git_info(),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}".strip(),
    }
    return {key: value for key, value in meta.items() if value}


def _command_line(argv):
    """``snapapi ...`` as run, with --variable / -D values hidden."""
    import shlex

    from snapapi.redact import REDACTED, redact_value

    if argv is None:
        return None
    out = []
    hide_next = False
    for item in argv:
        text = str(item)
        if hide_next:
            key, sep, _value = text.partition("=")
            text = f"{key}={REDACTED}" if sep else REDACTED
            hide_next = False
        elif text in ("-D", "--variable"):
            hide_next = True
        elif text.startswith("--variable=") or (text.startswith("-D") and len(text) > 2):
            flag, rest = ("--variable=", text[len("--variable="):]) if text.startswith("--variable=") else ("-D", text[2:])
            key, sep, _value = rest.partition("=")
            text = f"{flag}{key}={REDACTED}" if sep else f"{flag}{REDACTED}"
        out.append(redact_value(_local_paths(text)))
    return "snapapi " + shlex.join(out) if out else "snapapi"


def _local_paths(text):
    """Paths under the working folder become relative; the home folder becomes ``~``."""
    import os

    cwd = os.getcwd().rstrip(os.sep) + os.sep
    home = os.path.expanduser("~").rstrip(os.sep)
    text = text.replace(cwd, "")
    if home and home != os.sep:
        text = text.replace(home + os.sep, "~" + os.sep)
    return text


def _git_info():
    import subprocess

    def git(*args):
        try:
            done = subprocess.run(
                ["git", *args], capture_output=True, text=True, timeout=2, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    commit = git("rev-parse", "--short", "HEAD")
    if not commit:
        return None
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    status = git("status", "--porcelain", "--untracked-files=no")
    info = {"branch": branch if branch and branch != "HEAD" else None, "commit": commit}
    if status:
        info["dirty"] = True
    return {key: value for key, value in info.items() if value}


def _seconds(duration_ms):
    try:
        return f"{float(duration_ms) / 1000.0:.3f}"
    except (TypeError, ValueError):
        return "0.000"


def _json_default(value):
    return str(value)


def _xml_text(value):
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
