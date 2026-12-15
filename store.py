"""Profile data model and CRUD for profile.json (header, skill blocks, links).

Library use:
    from store import Profile
    p = Profile()                       # loads profile.json beside this file
    p.add_block("веб", ["FastAPI", "HTML", "CSS", "JS"])
    p.update_block("lang", items=["Python", "asyncio", "SQL"])
    p.move_block("bots", 0)
    p.add_item("data", "polars")
    p.remove_item("lang", index=2)
    p.remove_block("tools")
    p.add_link("https://github.com/Binary-Adventure")
    p.remove_link(index=0)
    p.save()                            # validate + write profile.json

CLI: python manage.py --help
"""
import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "profile.json"

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


class ProfileError(ValueError):
    pass


def slugify(text):
    parts = []
    for ch in text.lower():
        if ch in _TRANSLIT:
            parts.append(_TRANSLIT[ch])
        elif ch.isascii() and ch.isalnum():
            parts.append(ch)
        elif ch in " -_/\t":
            parts.append("-")
    slug = re.sub(r"-+", "-", "".join(parts)).strip("-")
    return slug or "block"


def clean_url(url):
    if not isinstance(url, str) or not url.strip():
        raise ProfileError("link URL must be a non-empty string")
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ProfileError(f"not an http(s) URL: {url}")
    return url


def clean_items(items):
    if not isinstance(items, list) or not items:
        raise ProfileError("items must be a non-empty list")
    out = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ProfileError("every item must be a non-empty string")
        out.append(item.strip())
    return out


def validate(data):
    """Validate and normalise the profile data in place; returns data."""
    if not isinstance(data, dict):
        raise ProfileError("profile root must be a JSON object")
    locale = data.get("locale")
    if not isinstance(locale, str) or not re.fullmatch(r"[a-z]{2,3}", locale):
        raise ProfileError("locale must be a short language code (e.g. en, ru)")
    strings = data.get("strings", {})
    if not isinstance(strings, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in strings.items()):
        raise ProfileError("strings must be an object of strings")
    data["strings"] = strings
    profile = data.get("profile")
    if not isinstance(profile, dict):
        raise ProfileError("profile section is required")
    for key in ("name", "tagline"):
        value = profile.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ProfileError(f"profile.{key} must be a non-empty string")
        profile[key] = value.strip()
    profile.pop("handle", None)
    suffix = profile.get("suffix", "")
    if not isinstance(suffix, str):
        raise ProfileError("profile.suffix must be a string")
    profile["suffix"] = suffix
    note = profile.get("note", "")
    if not isinstance(note, str):
        raise ProfileError("profile.note must be a string (empty hides it)")
    profile["note"] = note.strip()

    layout = data.get("layout")
    if layout is None:
        layout = {}
    if not isinstance(layout, dict):
        raise ProfileError("layout must be an object")
    columns = layout.get("columns", 3)
    if isinstance(columns, bool) or not isinstance(columns, int) or not 2 <= columns <= 4:
        raise ProfileError("layout.columns must be an integer from 2 to 4")
    for key in ("pad_x", "pad_y"):
        value = layout.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 400:
            raise ProfileError(f"layout.{key} must be an integer from 0 to 400")
        layout[key] = value
    layout["columns"] = columns
    data["layout"] = layout

    blocks = data.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise ProfileError("at least one block is required")
    seen = set()
    clean_blocks = []
    for i, block in enumerate(blocks, 1):
        if not isinstance(block, dict):
            raise ProfileError(f"blocks[{i}] must be an object")
        block_id = block.get("id")
        if not isinstance(block_id, str) or not block_id.strip():
            raise ProfileError(f"blocks[{i}].id must be a non-empty string")
        block_id = block_id.strip()
        if block_id in seen:
            raise ProfileError(f"duplicate block id: {block_id}")
        seen.add(block_id)
        title = block.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ProfileError(f"blocks[{i}].title must be a non-empty string")
        clean_blocks.append({
            "id": block_id,
            "title": title.strip(),
            "items": clean_items(block.get("items")),
        })
    data["blocks"] = clean_blocks

    contacts = data.get("contacts")
    if contacts is not None:
        if not isinstance(contacts, dict):
            raise ProfileError("contacts must be an object")
        title = contacts.get("title", "связь")
        if not isinstance(title, str) or not title.strip():
            raise ProfileError("contacts.title must be a non-empty string")
        links = contacts.get("links")
        if not isinstance(links, list) or not links:
            raise ProfileError("contacts.links must be a non-empty list of URLs")
        clean_links = []
        for url in links:
            url = clean_url(url)
            if url in clean_links:
                raise ProfileError(f"duplicate link: {url}")
            clean_links.append(url)
        data["contacts"] = {"title": title.strip(), "links": clean_links}
    else:
        data.pop("contacts", None)
    return data


def load(path=DATA_PATH):
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ProfileError(f"profile data not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ProfileError(f"{path.name}: invalid JSON: {exc}") from exc
    return validate(raw)


def save(data, path=DATA_PATH):
    validate(data)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


class Profile:
    """In-memory profile data with block/item/link CRUD; call save() to persist."""

    def __init__(self, path=DATA_PATH):
        self.path = Path(path)
        self.data = load(self.path)

    def save(self):
        save(self.data, self.path)
        return self

    @property
    def blocks(self):
        return self.data["blocks"]

    def block(self, block_id):
        for block in self.data["blocks"]:
            if block["id"] == block_id:
                return block
        known = ", ".join(b["id"] for b in self.data["blocks"])
        raise ProfileError(f"unknown block id: {block_id!r} (known: {known})")

    def _block_ids(self):
        return {b["id"] for b in self.data["blocks"]}

    def add_block(self, title, items, block_id=None, index=None):
        if not isinstance(title, str) or not title.strip():
            raise ProfileError("block title must be a non-empty string")
        items = clean_items(items)
        if block_id is None:
            base = slugify(title)
            block_id = base
            n = 2
            while block_id in self._block_ids():
                block_id = f"{base}-{n}"
                n += 1
        else:
            block_id = block_id.strip()
            if not block_id:
                raise ProfileError("block id must be a non-empty string")
            if block_id in self._block_ids():
                raise ProfileError(f"block id already exists: {block_id}")
        block = {"id": block_id, "title": title.strip(), "items": items}
        blocks = self.data["blocks"]
        if index is None:
            blocks.append(block)
        else:
            self._check_index(index, len(blocks), "block index")
            blocks.insert(index, block)
        return block

    def update_block(self, block_id, title=None, items=None, new_id=None):
        block = self.block(block_id)
        if title is not None:
            if not isinstance(title, str) or not title.strip():
                raise ProfileError("block title must be a non-empty string")
            block["title"] = title.strip()
        if items is not None:
            block["items"] = clean_items(items)
        if new_id is not None:
            new_id = new_id.strip()
            if not new_id:
                raise ProfileError("new block id must be a non-empty string")
            if new_id != block_id and new_id in self._block_ids():
                raise ProfileError(f"block id already exists: {new_id}")
            block["id"] = new_id
        return block

    def remove_block(self, block_id):
        block = self.block(block_id)
        if len(self.data["blocks"]) == 1:
            raise ProfileError("at least one block must remain")
        self.data["blocks"].remove(block)
        return block

    def move_block(self, block_id, index):
        block = self.block(block_id)
        blocks = self.data["blocks"]
        blocks.remove(block)
        self._check_index(index, len(blocks), "block index", allow_end=True)
        blocks.insert(index, block)
        return block

    def add_item(self, block_id, item, index=None):
        if not isinstance(item, str) or not item.strip():
            raise ProfileError("item must be a non-empty string")
        block = self.block(block_id)
        items = block["items"]
        if index is None:
            items.append(item.strip())
        else:
            self._check_index(index, len(items), "item index", allow_end=True)
            items.insert(index, item.strip())
        return item.strip()

    def update_item(self, block_id, index, item):
        if not isinstance(item, str) or not item.strip():
            raise ProfileError("item must be a non-empty string")
        block = self.block(block_id)
        self._check_index(index, len(block["items"]), "item index")
        block["items"][index] = item.strip()
        return item.strip()

    def remove_item(self, block_id, item=None, index=None):
        if (item is None) == (index is None):
            raise ProfileError("pass exactly one of item or index")
        block = self.block(block_id)
        items = block["items"]
        if index is not None:
            self._check_index(index, len(items), "item index")
            pos = index
        else:
            try:
                pos = items.index(item)
            except ValueError as exc:
                raise ProfileError(f"item not found in {block_id!r}: {item!r}") from exc
        if len(items) == 1:
            raise ProfileError("a block must keep at least one item")
        return items.pop(pos)

    def set_header(self, name=None, suffix=None, tagline=None, note=None, columns=None, pad_x=None, pad_y=None):
        profile = self.data["profile"]
        for key, value in (("name", name), ("suffix", suffix), ("tagline", tagline)):
            if value is not None:
                if not isinstance(value, str) or (key != "suffix" and not value.strip()):
                    raise ProfileError(f"profile.{key} must be a non-empty string")
                profile[key] = value.strip() if key != "suffix" else value
        if note is not None:
            if not isinstance(note, str):
                raise ProfileError("profile.note must be a string")
            profile["note"] = note.strip()
        layout = self.data.setdefault("layout", {})
        if columns is not None:
            layout["columns"] = columns
        if pad_x is not None:
            layout["pad_x"] = pad_x
        if pad_y is not None:
            layout["pad_y"] = pad_y
        validate(self.data)
        return profile

    def add_link(self, url, index=None):
        url = clean_url(url)
        if "contacts" not in self.data:
            self.data["contacts"] = {"title": "связь", "links": []}
        links = self.data["contacts"]["links"]
        if url in links:
            raise ProfileError(f"link already exists: {url}")
        if index is None:
            links.append(url)
        else:
            self._check_index(index, len(links), "link index", allow_end=True)
            links.insert(index, url)
        return url

    def remove_link(self, url=None, index=None):
        if (url is None) == (index is None):
            raise ProfileError("pass exactly one of url or index")
        contacts = self.data.get("contacts")
        if not contacts:
            raise ProfileError("no contact links")
        links = contacts["links"]
        if index is not None:
            self._check_index(index, len(links), "link index")
            pos = index
        else:
            try:
                pos = links.index(url)
            except ValueError as exc:
                raise ProfileError(f"link not found: {url!r}") from exc
        removed = links.pop(pos)
        if not links:
            del self.data["contacts"]
        return removed

    def update_link(self, index, url):
        url = clean_url(url)
        contacts = self.data.get("contacts")
        if not contacts:
            raise ProfileError("no contact links")
        links = contacts["links"]
        self._check_index(index, len(links), "link index")
        if url in links and links[index] != url:
            raise ProfileError(f"link already exists: {url}")
        links[index] = url
        return url

    def set_contacts_title(self, title):
        contacts = self.data.get("contacts")
        if not contacts:
            raise ProfileError("no contact links")
        if not isinstance(title, str) or not title.strip():
            raise ProfileError("contacts title must be a non-empty string")
        contacts["title"] = title.strip()
        return contacts["title"]

    @staticmethod
    def _check_index(index, length, label, allow_end=False):
        if isinstance(index, bool) or not isinstance(index, int):
            raise ProfileError(f"{label} must be an integer")
        max_index = length if allow_end else length - 1
        if not 0 <= index <= max_index:
            raise ProfileError(f"{label} out of range 0..{max_index}: {index}")
