from pathlib import Path
from secrets import token_urlsafe


def configure(environment_path=Path(".env"), template_path=Path(".env.example")):
    if not environment_path.exists():
        environment_path.write_text(template_path.read_text(), encoding="utf-8")
    contents = environment_path.read_text(encoding="utf-8")
    missing = [
        name for name in ("STUDIO", "RESEARCH")
        if not any(line.startswith(f"{name}_API_KEY=") for line in contents.splitlines())
    ]
    if missing:
        with environment_path.open("a", encoding="utf-8") as config:
            for name in missing:
                config.write(f"{name}_API_KEY=nx_{token_urlsafe(32)}\n")
    environment_path.chmod(0o600)
    return missing


def main():
    missing = configure()
    print("Created local team keys." if missing else "Using existing local team keys.")


if __name__ == "__main__":
    main()
