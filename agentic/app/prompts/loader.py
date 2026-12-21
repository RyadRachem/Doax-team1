"""Resolve a version and verify the complete prompt file before returning its body."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

DIRECTORY = Path(__file__).resolve().parent
_NAME = re.compile(r"[a-z][a-z0-9_]*")
_FILE = re.compile(r"([a-z][a-z0-9_]*)\.v([1-9][0-9]*)\.md")


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    hash: str
    text: str
    purpose: str
    expected_output_schema: str
    created_date: str
    author: str
    changelog: str

    @property
    def filename(self):
        return f"{self.name}.v{self.version}.md"


def _mapping(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise PromptError(f"Expected a mapping in {path.name}")
    return data


def registry(root: Path = DIRECTORY) -> dict[str, int]:
    active = _mapping(root / "registry.json")
    if not active or any(not _NAME.fullmatch(k) or type(v) is not int or v < 1
                         for k, v in active.items()):
        raise PromptError("Invalid prompt registry")
    return active


def _read(path: Path, pins: dict, *, allow_new=False) -> Prompt:
    match = _FILE.fullmatch(path.name)
    if not match or not path.is_file():
        raise PromptError(f"Missing or invalid prompt file: {path.name}")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if path.name in pins:
        if pins[path.name] != digest:
            raise PromptError(f"Immutable prompt changed: {path.name}. Create a new version.")
    elif not allow_new:
        raise PromptError(f"Unregistered prompt hash: {path.name}")

    # Flat front matter with one unquoted value per line. Only the body reaches the model.
    source = raw.decode("utf-8")
    header, delimiter, body = source.removeprefix("---\n").partition("\n---\n")
    fields = {}
    for line in header.splitlines():
        key, sep, value = line.partition(": ")
        if not sep or not value.strip() or key in fields:
            raise PromptError(f"Invalid prompt header: {path.name}")
        fields[key] = value.strip()
    if (not source.startswith("---\n") or not delimiter or not body.strip()
            or fields.pop("name", None) != match[1] or fields.pop("version", None) != match[2]
            or set(fields) != {"purpose", "expected_output_schema", "created_date", "author", "changelog"}):
        raise PromptError(f"Header does not match {path.name}")
    date.fromisoformat(fields["created_date"])
    return Prompt(match[1], int(match[2]), digest, body.strip(), **fields)


def load_prompt(name: str, version: int | None = None, *, root: Path = DIRECTORY) -> Prompt:
    """An explicit positive version overrides this load only. The registry stays unchanged."""
    active = registry(root)
    if name not in active:
        raise PromptError("Unknown prompt name")
    selected = active[name] if version is None else version
    if type(selected) is not int or selected < 1:
        raise PromptError("Expected a positive integer prompt version")
    return _read(root / f"{name}.v{selected}.md", _mapping(root / "hashes.json"))


def catalog(root: Path = DIRECTORY, *, register_new=False) -> list[Prompt]:
    """Check active and historical releases. Never replace a pinned digest."""
    active = registry(root)
    path = root / "hashes.json"
    # A missing manifest must be restored, never regenerated over possibly edited files.
    pins = _mapping(path)
    files = {file.name: file for file in root.glob("*.md")}
    missing = (set(pins) | {f"{k}.v{v}.md" for k, v in active.items()}) - files.keys()
    if missing:
        raise PromptError(f"Missing prompt files: {sorted(missing)}")
    prompts = [_read(file, pins, allow_new=register_new) for file in files.values()]
    if any(p.name not in active for p in prompts):
        raise PromptError("Each prompt name must have an active registry entry")
    if register_new:
        updated = {p.filename: p.hash for p in prompts}
        if pins != updated:
            temporary = path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(updated, indent=2, sort_keys=True) + "\n",
                                 encoding="utf-8", newline="\n")
            temporary.replace(path)
    return sorted(prompts, key=lambda p: (p.name, p.version))
