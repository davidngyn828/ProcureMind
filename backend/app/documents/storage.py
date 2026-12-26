import uuid
from pathlib import Path


def save(directory: Path, data: bytes) -> str:
    """Store under a generated name, so nothing the user typed reaches the filesystem."""
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.pdf"
    (directory / name).write_bytes(data)
    return name


def load(directory: Path, name: str) -> bytes:
    return (directory / name).read_bytes()
