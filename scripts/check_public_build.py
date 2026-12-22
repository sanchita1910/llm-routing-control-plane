"""Fail the static demo build if private service references or secrets leak."""
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web/dist-public"
FORBIDDEN = {
    "loopback or local port": re.compile(rb"(?:localhost|127\.0\.0\.1|\[::1\]|2800[0-6])", re.I),
    "provider/API key pattern": re.compile(rb"(?:sk-[A-Za-z0-9]{20,}|nx_[A-Za-z0-9_-]{24,})"),
    "local identity pattern": re.compile(rb"sanchita\.suryavanshi", re.I),
}


def main():
    assets = list(OUTPUT.rglob("*.js")) + list(OUTPUT.rglob("*.css"))
    if not (OUTPUT / "index.html").is_file() or not assets:
        raise SystemExit("Public build output is incomplete.")
    issues = []
    for asset in [OUTPUT / "index.html", *assets, OUTPUT.parent / "src/data/public-demo.json"]:
        if not asset.is_file():
            continue
        content = asset.read_bytes()
        for label, pattern in FORBIDDEN.items():
            if pattern.search(content):
                issues.append(f"{label}: {asset.relative_to(ROOT)}")
    scripts = b"\n".join(path.read_bytes() for path in OUTPUT.rglob("*.js"))
    for view in (b"Overview", b"Playground", b"Failure lab", b"Request inspector", b"Teams & limits", b"Observability lab"):
        if view not in scripts:
            issues.append(f"missing dashboard view: {view.decode()}")
    if issues:
        raise SystemExit("Public build check failed:\n" + "\n".join(issues))
    print(f"Public static build check passed ({len(assets)} assets; no local service URLs, credentials, or personal identifier patterns).")


if __name__ == "__main__":
    main()
