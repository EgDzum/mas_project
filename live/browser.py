"""Read-only browser actions grounded in the current accessibility snapshot."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .common import ROOT, save, utc

DENY = re.compile(
    r"checkout(?! date)|\bbuy\b|\bbook\b|confirm|submit|send\b|\badd\b|reserve|purchase|pay\b|order now|confirm booking|add (?:from|room|ticket)|cart|basket|remove|delete|log ?in|register|subscribe|account|upload|download|password|accept all|sign ?in|captcha|human|заброни|оплат|корзин",
    re.IGNORECASE,
)
BLOCK = re.compile(
    r"HTTP status: (?:403|429)|verify you are human|prove you are human|unusual traffic|security verification|just a moment\W|access denied|403 forbidden|too many requests|captcha challenge|are you a robot|Page Title: (?:captcha|Один момент)|please complete the following challenge",
    re.IGNORECASE,
)
SAFE = re.compile(
    r"opening hours|hours and prices|visit us|how to get|room types|menu|tickets and prices|schedule|fares|directions|accommodation|search|find|calendar|date|month|day|tomorrow|today|week|adult|passenger|guest|destination|from|arrival|departure|^to\b|time|station|check.?in|check.?out|availability|next|previous|close|reject|decline|necessary|essential|deny|dismiss|refuse|language|english|price|timetable|journey|show|view|more info|details|return|round trip|one.way|opposite|earlier|later|^done$|^[+\-−]$|^\d{1,2}$|^\w{3} \d{1,2},|поиск|найти|откуда|куда|календар|отправлен|пассажир",
    re.IGNORECASE,
)
NO_FIELD = re.compile(
    r"password|e.?mail|phone|first name|last name|payment|card|message|newsletter|passport|coupon|promo|contact|address line",
    re.IGNORECASE,
)


def public_url(s):
    u = urlsplit(s)
    host = u.hostname or ""
    if (
        u.scheme != "https"
        or u.port not in (443, None)
        or u.username is not None
        or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host)
        or host.endswith((".local", ".internal", ".localhost"))
        or re.search(r"[\s\\]|[A-Za-z0-9_-]{50,}", s)
        or DENY.search(unquote(u.path).replace("-", " "))
    ):
        raise ValueError("Unsafe URL")
    return "https://" + host + (u.path or "/")


def clean(text):
    text = re.sub(r"(https?://[^\s?#]+|/url: /[^\s?#]*)[?#]\S+", r"\1", text)
    text = re.sub(r"[\w.+-]+@[\w.-]+\.\w+|[a-zA-Z0-9_=-]{45,}", "[redacted]", text)
    return re.sub(r"\x1b\[[\d;]*m", "", text)


def compact(text):
    lines = []
    for raw in text.splitlines():
        s = raw.strip().removeprefix("- ")
        if not s or s.startswith(
            (
                chr(96),
                "###",
                "/baseURI",
                "Console:",
                "img ",
                "/url:",
                "separator ",
                "rowgroup ",
            )
        ):
            continue
        if "[disabled]" in s or "[aria-hidden]" in s:
            continue
        if (
            s.endswith(":")
            and '"' not in s
            and "[cursor=pointer]" not in raw
            and not s.startswith(("textbox", "combobox", "searchbox"))
        ):
            continue
        s = re.sub(r" \[(?:cursor=pointer|active|level=\d+)\]", "", s)
        if (
            s.startswith(("generic ", "paragraph ", "text: ", "strong "))
            and "[cursor=pointer]" not in raw
        ):
            s = re.sub(r"^[^:]*: ", "", s)
        lines.append(s[:340])
    return lines


def view(lines, focus=""):
    if focus:
        hits = [
            i for i, line in enumerate(lines) if focus.casefold() in line.casefold()
        ]
        if hits:
            keep = {j for i in hits for j in range(max(0, i - 5), i + 10)}
            return "\n".join(x for i, x in enumerate(lines) if i in keep)[:9000]
    txt = "\n".join(lines)
    if len(txt) <= 12500:
        return txt
    controls = "\n".join(
        s
        for s in lines
        if re.search(
            r"button |combobox|textbox|searchbox|dialog |calendar|spinbutton|option |gridcell ",
            s,
        )
    )
    return (
        txt[:3700] + "\n[partial, use focus]\n" + controls[:3800] + "\n" + txt[-4100:]
    )


def guard(action, target, value, lines):
    if action not in ("click", "fill", "select"):
        raise ValueError("Unsupported action")
    if not re.fullmatch(r"(?:f\d+)?e\d+", target):
        raise ValueError("Expected current element ref")
    line = next((x for x in lines if f"[ref={target}]" in x), None)
    # A return-date picker changes only the search query. Never allow adding an offer.
    calendar = action == "click" and re.fullmatch(
        r'button "Add return(?: journey| date)?, open calendar" \[ref=(?:f\d+)?e\d+\](?:: Add return)?',
        line or "",
        re.I,
    )
    if (
        not line
        or (not calendar and DENY.search(line.replace("-", " ")))
        or NO_FIELD.search(line)
    ):
        raise ValueError("Forbidden or stale control")
    label = line.split('"')[1] if '"' in line else line.split(" [")[0]
    # Playwright may quote a whole YAML label containing a colon. Only accept
    # actual date buttons, never generic nodes or unlabelled controls.
    if (
        action == "click"
        and line.lstrip("'").startswith('button "')
        and re.fullmatch(
            r"Depart|Voir les tarifs|Continuer sans accepter|(?:\w+,? )?\d{1,2} \w+ 20\d{2}|Selected Range: [\w ,]+20\d{2}, \w+, \d{1,2} \w+ 20\d{2} selected",
            label,
            re.I,
        )
    ):
        return line
    # Only an exact adult quantity field in a search widget, never free text.
    if (
        action == "fill"
        and re.fullmatch(r"[1-9]", value)
        and re.fullmatch(
            r"""'?textbox "Passengers: \d+ adults? selected" \[ref=(?:f\d+)?e\d+\]'?: "\d+" """.strip(),
            line,
        )
    ):
        return line
    if action == "click":
        if re.fullmatch(
            r"""'?img "Passengers: \d+ adults? selected, (?:Increase|Decrease) by one" \[ref=(?:f\d+)?e\d+\]'?""",
            line,
        ):
            return line
        if label == "OK" and line.startswith('button "OK"'):
            before = lines[max(0, lines.index(line) - 65) : lines.index(line)]
            if any(
                re.match(r'region "\d+ adults?, Select passengers"', v) for v in before
            ) and not any(
                DENY.search(v) or NO_FIELD.search(v)
                for v in before[
                    before.index(
                        next(
                            v
                            for v in before
                            if v.startswith('region "') and "Select passengers" in v
                        )
                    ) :
                ]
            ):
                return line
        if not (
            (
                line.startswith('button "')
                and label.casefold() == "continue without accepting"
            )
            or line.startswith(
                ('option "', 'gridcell "', 'cell "', "combobox", "textbox", "searchbox")
            )
            or (
                line.startswith(
                    ("link ", "button ", "menuitem ", "tab ", "radio ", "checkbox ")
                )
                and SAFE.search(label)
            )
        ):
            raise ValueError("Only navigation and search controls permitted")
    elif not (
        line.startswith(("textbox", "combobox", "searchbox", "spinbutton"))
        and re.fullmatch(r"[\w .,'/\-:]{1,80}", value)
    ):
        raise ValueError("Only plain short search fields permitted")
    return line


@contextmanager
def browser():
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "PATHEXT",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "HOME",
            "TEMP",
            "TMP",
            "LANG",
            "COMSPEC",
        }
    }
    chrome = os.getenv("LIVE_CHROME")
    if not chrome:
        cache = Path(os.getenv("LOCALAPPDATA", ".")) / "ms-playwright"
        chrome = next(
            (
                str(f)
                for f in sorted(
                    cache.glob("chromium-*/chrome-win*/chrome.exe"), reverse=True
                )
            ),
            "",
        )
    with tempfile.TemporaryDirectory(prefix="live-mcp-") as work:
        proc = subprocess.Popen(
            ["node", "bridge.mjs", work, chrome],
            cwd=ROOT / "live",
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
        try:
            if not json.loads(proc.stdout.readline()).get("ready"):
                raise RuntimeError("MCP startup failed")

            def invoke(action, target="", value=""):
                proc.stdin.write(
                    json.dumps({"action": action, "target": target, "value": value})
                    + "\n"
                )
                proc.stdin.flush()
                result = json.loads(proc.stdout.readline())
                text = clean(result["text"])
                url = re.search(r"Page URL: (https://\S+)", text)
                return {
                    "checked_at": utc(),
                    "url": public_url(url[1]) if url else None,
                    "blocked": bool(BLOCK.search(text)),
                    "error": clean(result["error"]),
                    "lines": compact(text),
                }

            yield invoke
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()


def snapshot(d, page):
    proof = d / "evidence"
    proof.mkdir(exist_ok=True)
    file = proof / f"{len(list(proof.glob('*.json'))) + 1:03}.json"
    save(file, page)
    return {
        "file": str(file.relative_to(d)),
        "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
        "source_url": page["url"],
        "checked_at": page["checked_at"],
        **({"channel": page["channel"]} if page.get("channel") else {}),
    }
