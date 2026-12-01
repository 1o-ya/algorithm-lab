import argparse
import hashlib
import json
import re
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    ".gitignore", "README.md", "PUBLICATION_POLICY.md", "FIRST_RUN.md",
    "lab.py", "publication.py", "scripts/export_public.py",
    "scripts/build_social_drafts.py",
)
CHILD_PATTERNS = (
    "experiments/*.py", "experiments/*.json", "tests/*.py", "reports/*.md",
)
BLOCKED = re.compile(
    r"/" + r"Users/[^/\s]+|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|"
    r"\b(?:gh[opusr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})\b"
)


def allowed_files(source: Path) -> list[Path]:
    paths = [source / name for name in ROOT_FILES]
    paths += [path for pattern in CHILD_PATTERNS for path in source.glob(pattern)]
    missing = [str(path.relative_to(source)) for path in paths if not path.is_file()]
    if missing:
        raise ValueError(f"公開ファイルが不足しています: {', '.join(missing)}")
    if not any(path.parent.name == "reports" for path in paths):
        raise ValueError("公開できるレポートがありません")
    return sorted(set(paths))


def checked_content(path: Path) -> bytes:
    content = path.read_bytes()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"テキスト以外のファイルを拒否: {path.name}") from exc
    if BLOCKED.search(text):
        raise ValueError(f"個人パスまたは認証情報らしい文字列を検出: {path.name}")
    return content


def export_snapshot(source: Path, target: Path) -> dict[str, str]:
    files = allowed_files(source)
    checked = {path: checked_content(path) for path in files}
    manifest: dict[str, str] = {}
    for path, content in checked.items():
        relative = path.relative_to(source)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        manifest[str(relative)] = hashlib.sha256(content).hexdigest()
    (target / "PUBLICATION_MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    manifest = export_snapshot(SOURCE, args.target)
    print(f"公開用ファイル: {len(manifest)} 件")


if __name__ == "__main__":
    main()
