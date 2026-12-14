"""
protect.py — Run ONCE to encrypt all scraping source files into scraper.enc
After running this, you can delete the original .py files.
Usage: python protect.py
"""
import sys
import json
import getpass
import secrets
import base64
from pathlib import Path

try:
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
except ImportError:
    print("Run: pip install cryptography")
    sys.exit(1)

# Files to bundle — ORDER MATTERS (dependencies first)
FILES = [
    "config.py",
    "database.py",
    "cleaner.py",
    "deduplicator.py",
    "sources.py",
    "email_finder.py",
    "exporter.py",
    "main.py",
]

HERE = Path(__file__).parent
OUT = HERE / "scraper.enc"

def main():
    print("=== Scraper Source Protector ===\n")

    # Collect all source files
    bundle = {}
    missing = []
    for fname in FILES:
        p = HERE / fname
        if p.exists():
            bundle[fname] = p.read_text(encoding="utf-8")
            print(f"  + {fname} ({len(bundle[fname])} chars)")
        else:
            missing.append(fname)
            print(f"  ! {fname} NOT FOUND — skipping")

    if missing:
        print(f"\nWarning: {len(missing)} file(s) missing. Continue anyway? (y/n): ", end="")
        if input().strip().lower() != "y":
            sys.exit(0)

    if not bundle:
        print("No files to bundle. Exiting.")
        sys.exit(1)

    print()
    # Get password
    while True:
        password = getpass.getpass("Set encryption password: ").encode("utf-8")
        if len(password) < 6:
            print("Password must be at least 6 characters. Try again.")
            continue
        confirm = getpass.getpass("Confirm password: ").encode("utf-8")
        if password != confirm:
            print("Passwords do not match. Try again.\n")
        else:
            break

    # Derive encryption key from password using PBKDF2
    salt = secrets.token_bytes(16)
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480_000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(password))
    fernet = Fernet(key)

    # Encrypt the bundle
    payload = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
    encrypted = fernet.encrypt(payload)

    # Write: 16-byte salt + encrypted data
    OUT.write_bytes(salt + encrypted)

    size_kb = OUT.stat().st_size / 1024
    print(f"\n✓ Created scraper.enc ({size_kb:.1f} KB)")
    print(f"✓ Contains {len(bundle)} files")
    print()
    print("Next steps:")
    print("  1. Test it:  python run.py --help")
    print("  2. If it works, delete the original .py files:")
    for f in FILES:
        if f in bundle:
            print(f"     del {f}")
    print()
    print("From now on use:  python run.py [same args as before]")

if __name__ == "__main__":
    main()
