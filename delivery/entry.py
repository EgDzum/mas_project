"""Launch the unchanged UI inside a shared, loopback-only Docker network."""
import os
from pathlib import Path
import sys
import urllib.request
import json

root = Path("/study")
expected = json.loads((root / "data/helsinki/snapshot/manifest.json").read_bytes())["routing"]
with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8002/status",
        data=b'{"verbose":true}', headers={"Content-Type":"application/json"}), timeout=10) as response:
    status = json.load(response)
if (status.get("version") != expected["valhalla_version"]
        or status.get("tileset_last_modified") != expected["tileset_last_modified"]
        or not status.get("has_transit_tiles") or not status.get("has_timezones")):
    raise SystemExit("Unexpected routing graph or missing transit/timezones")
print("Valhalla", status["version"], "tileset", status["tileset_last_modified"], flush=True)
if sys.argv[1:] == ["check"]:
    # Construct the exact SDK client without sending a request or using any user key.
    sys.path[:0] = [str(root), str(root / "research_ui")]
    from src.offline import deny_network
    deny_network()
    from engine import ARCH, config
    from src.llm import OpenAIClient
    os.environ["OPENROUTER_API_KEY"] = "offline"
    for arch in ARCH:
        client = OpenAIClient(config(arch)[0]["llm"], allow_api=True)
        if client.encoder is None or client.encoder.name != "o200k_base":
            raise RuntimeError("Missing tokenizer")
        client.client.close()
    print("SDK and tokenizer ready for all four architectures")
    raise SystemExit(0)

key = Path("/run/secrets/openrouter").read_text().strip()
if key and key != "offline":
    os.environ["OPENROUTER_API_KEY"] = key
os.execv(sys.executable, [sys.executable, "-m", "streamlit", "run", "research_ui/app.py",
    "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true",
    "--server.fileWatcherType=none", "--theme.base=light", "--theme.primaryColor=#204fde",
    "--theme.backgroundColor=#ffffff", "--theme.secondaryBackgroundColor=#f5f7fb",
    "--theme.textColor=#1b202b", "--global.developmentMode=false"])
