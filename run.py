"""
run.py — Password-protected launcher for the scraper.
Usage: python run.py [--states TX FL ...] [--categories "Plumbing" ...]
       python run.py --export-only
       python run.py --help
"""
import os
import sys
import json
import base64
import getpass
import types
from pathlib import Path

# When compiled by PyInstaller, bundled files live in sys._MEIPASS
if getattr(sys, "frozen", False):
    ENC_FILE = Path(sys._MEIPASS) / "scraper.enc"
    os.environ.setdefault("SCRAPER_BASE_DIR", str(Path(sys.executable).parent))
else:
    ENC_FILE = Path(__file__).parent / "scraper.enc"


def _derive_key(password: bytes, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(password))


def main():
    if not ENC_FILE.exists():
        print("scraper.enc not found.")
        print("Run 'python protect.py' first to create it.")
        sys.exit(1)

    try:
        from cryptography.fernet import Fernet, InvalidToken
    except ImportError:
        print("Missing dependency. Run: pip install cryptography")
        sys.exit(1)

    env_pw = os.environ.get("SCRAPER_PASSWORD", "")
    password = env_pw.encode("utf-8") if env_pw else getpass.getpass("Password: ").encode("utf-8")

    raw = ENC_FILE.read_bytes()
    salt, encrypted = raw[:16], raw[16:]

    key = _derive_key(password, salt)
    try:
        payload = Fernet(key).decrypt(encrypted)
    except InvalidToken:
        print("Wrong password.")
        sys.exit(1)

    bundle: dict = json.loads(payload.decode("utf-8"))
    base_dir = str(ENC_FILE.parent)

    # Register all modules in sys.modules FIRST (empty shells)
    # so cross-module imports resolve correctly during execution
    for filename in bundle:
        modname = filename[:-3]  # strip .py
        mod = types.ModuleType(modname)
        mod.__file__ = str(ENC_FILE.parent / filename)
        mod.__spec__ = None
        sys.modules[modname] = mod

    # Execute each module's code into its namespace (dependency order preserved)
    for filename, source in bundle.items():
        modname = filename[:-3]
        try:
            code = compile(source, filename, "exec")
            exec(code, sys.modules[modname].__dict__)
        except Exception as exc:
            print(f"Error loading {filename}: {exc}")
            sys.exit(1)

    # Run the scraper's main() — sys.argv is already set by the shell,
    # so argparse inside main.py will pick up the user's flags correctly.
    try:
        sys.modules["main"].main()
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(0)


if __name__ == "__main__":
    main()
