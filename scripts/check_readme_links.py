"""Check links as rendered in a repository README. Network checks run only with --online."""

import argparse
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
README_FILES = ("README.md", "mobile/README.md")


class Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.destinations: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {"a": "href", "img": "src"}.get(tag)
        value = dict(attrs).get(attr) if attr else None
        if value is not None:
            self.destinations.append(value)


def destinations(document: Path) -> list[str]:
    links = Links()
    links.feed(MarkdownIt().render(document.read_text(encoding="utf-8")))
    return links.destinations


def fragments(document: Path) -> set[str]:
    tokens = MarkdownIt().parse(document.read_text(encoding="utf-8"))
    headings: set[str] = set()
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        label = "".join(
            t.content for t in tokens[index + 1].children or [] if t.type in {"text", "code_inline"}
        )
        slug = re.sub(r"[^\w -]", "", label.lower()).replace(" ", "-")
        candidate = slug
        suffix = 0
        while candidate in headings:
            suffix += 1
            candidate = f"{slug}-{suffix}"
        headings.add(candidate)
    return headings


def resolve(root: Path, document: Path, link: str, repo: str) -> str | None:
    source = document.relative_to(root).as_posix()
    prefix = f"https://github.com/{repo}"
    target = urlsplit(urljoin(f"{prefix}/blob/REF/{source}", link))
    if target.scheme != "https" or not target.hostname or target.username or target.password:
        raise ValueError("expected a repository file or HTTPS link")
    blob_path = f"/{repo}/blob/REF/"
    if target.hostname == "github.com" and target.path.startswith(blob_path):
        local = (root / unquote(target.path.removeprefix(blob_path))).resolve()
        if not local.is_relative_to(root) or not local.exists():
            raise ValueError("missing local destination")
        if (
            target.fragment
            and local.suffix.lower() == ".md"
            and unquote(target.fragment) not in fragments(local)
        ):
            raise ValueError("missing heading")
        return None
    if not urlsplit(link).netloc and target.path != f"/{repo}/releases":
        raise ValueError("relative link leaves the repository file tree")
    return target._replace(fragment="").geturl()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", "example/CFV"))
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repository):
        parser.error("invalid GitHub repository")
    remotes: set[str] = set()
    errors = []
    count = 0
    for name in README_FILES:
        document = ROOT / name
        for link in destinations(document):
            count += 1
            try:
                remote = resolve(ROOT, document, link, args.repository)
                if remote:
                    remotes.add(remote)
            except ValueError as error:
                errors.append(f"{name}: {link}: {error}")
    if args.online:
        with httpx.Client(timeout=20, transport=httpx.HTTPTransport(retries=2)) as client:
            for remote in sorted(remotes):
                try:
                    with client.stream("GET", remote, follow_redirects=True) as result:
                        result.raise_for_status()
                except httpx.HTTPError as error:
                    errors.append(f"{remote}: {error}")
    print(f"{count} rendered links; {len(remotes)} distinct remote destinations; {len(errors)} errors")
    for message in errors:
        print(message)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
