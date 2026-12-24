"""Creates .env with new random keys. setup.bat runs it before Django can start, because Django needs .env."""
import secrets
from pathlib import Path

from cryptography.fernet import Fernet


def make_env(folder: Path) -> bool:
    """Returns False when there is one already. That one is never changed."""
    path = folder / ".env"
    if path.exists():
        return False
    if any((folder / "private" / "faces").glob("*.bin")):
        raise SystemExit(
            "There are registered faces in private\\faces, but no .env. Only the FACE_KEY in the old .env can read "
            "them. Put the old .env back, then run setup.bat again."
        )
    text = (folder / ".env.example").read_text(encoding="utf8")
    for name, key in (("SECRET_KEY", secrets.token_urlsafe(50)), ("FACE_KEY", Fernet.generate_key().decode())):
        text = text.replace(f"\n{name}=\n", f"\n{name}={key}\n")
    with path.open("x", encoding="utf8") as file:
        file.write(text)
    return True


if __name__ == "__main__":
    made = make_env(Path(__file__).resolve().parent.parent)
    print("Created .env with new random keys." if made else "There is a .env already. It stays as it is.")
