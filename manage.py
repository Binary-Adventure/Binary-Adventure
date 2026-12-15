"""CLI for profile.json CRUD (blocks, items, links, header) + rebuild.

Examples:
    python manage.py show
    python manage.py block list
    python manage.py block add "веб" --id web --items "FastAPI,HTML,CSS,JS"
    python manage.py block update lang --title "языки" --items "Python,asyncio,SQL"
    python manage.py block move bots 0
    python manage.py block rm tools
    python manage.py item add data polars [--at 1]
    python manage.py item update data 1 polars
    python manage.py item rm data pandas
    python manage.py link add "https://github.com/Binary-Adventure" [--at 0]
    python manage.py link update 1 "https://kwork.ru/user/_milat2"
    python manage.py link rm "https://kwork.ru/user/_milat"
    python manage.py header --tagline "..." --columns 3
    python manage.py build

Every mutating command saves profile.json and rebuilds assets/header.svg,
README.md and preview.html (pass --no-build to skip the rebuild).
"""
import argparse
import sys

from build import build
from store import DATA_PATH, Profile, ProfileError


def parse_items(value):
    items = [part.strip() for part in value.split(",")]
    if not all(items):
        raise ProfileError("--items must be a comma-separated list of non-empty items")
    return items


def rebuild(profile, enabled=True):
    profile.save()
    if enabled:
        default = profile.path.parent / "profile.json"
        target = default if default.exists() else profile.path
        build(data_path=target, out_dir=profile.path.parent)


def print_profile(profile):
    data = profile.data
    prof = data["profile"]
    print(f"[{data['locale']}] {prof['name']}{prof['suffix']} — {prof['tagline']}   cols={data['layout']['columns']}")
    for i, block in enumerate(data["blocks"]):
        print(f"[{i}] {block['id']:<12} {block['title']:<13} " + " · ".join(block["items"]))
    if data.get("contacts"):
        c = data["contacts"]
        print(f"[contacts] {c['title']}: " + ", ".join(c["links"]))
    else:
        print("[contacts] none")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manage profile.json blocks, items, links and rebuild the header")
    ap.add_argument("--data", default=str(DATA_PATH), help="path to profile.json (default: beside this script)")
    ap.add_argument("--no-build", action="store_true", help="save changes without rebuilding the header")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("show", help="print current profile data")

    b = sub.add_parser("block", help="block CRUD")
    bs = b.add_subparsers(dest="action", required=True)
    bs.add_parser("list", help="list blocks")
    ba = bs.add_parser("add", help="add a block (id is auto-derived from title unless --id is given)")
    ba.add_argument("title")
    ba.add_argument("--id", dest="block_id")
    ba.add_argument("--items", required=True, help="comma-separated items")
    ba.add_argument("--at", type=int, help="insert position (default: end)")
    bu = bs.add_parser("update", help="update block title, items and/or id")
    bu.add_argument("block_id")
    bu.add_argument("--title")
    bu.add_argument("--items", help="comma-separated items")
    bu.add_argument("--new-id")
    br = bs.add_parser("rm", help="remove a block")
    br.add_argument("block_id")
    bm = bs.add_parser("move", help="move a block to index")
    bm.add_argument("block_id")
    bm.add_argument("index", type=int)

    it = sub.add_parser("item", help="block item CRUD")
    its = it.add_subparsers(dest="action", required=True)
    ia = its.add_parser("add", help="add an item to a block")
    ia.add_argument("block_id")
    ia.add_argument("item")
    ia.add_argument("--at", type=int)
    iu = its.add_parser("update", help="replace an item by index")
    iu.add_argument("block_id")
    iu.add_argument("index", type=int)
    iu.add_argument("item")
    ir = its.add_parser("rm", help="remove an item (by text or --at index)")
    ir.add_argument("block_id")
    ir.add_argument("item", nargs="?")
    ir.add_argument("--at", type=int)

    ln = sub.add_parser("link", help="contact link CRUD")
    lns = ln.add_subparsers(dest="action", required=True)
    la = lns.add_parser("add", help="add a contact URL")
    la.add_argument("url")
    la.add_argument("--at", type=int)
    lu = lns.add_parser("update", help="replace a contact URL by index")
    lu.add_argument("index", type=int)
    lu.add_argument("url")
    lr = lns.add_parser("rm", help="remove a contact URL by text or --at index")
    lr.add_argument("url", nargs="?")
    lr.add_argument("--at", type=int)
    lt = lns.add_parser("title", help="set contacts tile title")
    lt.add_argument("title")

    h = sub.add_parser("header", help="update name/suffix/tagline/note/columns/frame padding")
    h.add_argument("--name")
    h.add_argument("--suffix")
    h.add_argument("--tagline")
    h.add_argument("--note", help="optional top-right slot text; empty string hides it")
    h.add_argument("--clear-note", action="store_true", help="hide the optional top-right note")
    h.add_argument("--columns", type=int)
    h.add_argument("--pad-x", type=int, help="extra frame padding left/right in logical px (shrinks content on GitHub)")
    h.add_argument("--pad-y", type=int, help="extra frame padding top/bottom in logical px")

    sub.add_parser("build", help="rebuild assets/header.svg, README.md, preview.html")

    args = ap.parse_args(argv)
    try:
        profile = Profile(args.data)
        changed = False
        if args.cmd == "show":
            print_profile(profile)
            return 0
        if args.cmd == "build":
            build(data_path=profile.path, out_dir=profile.path.parent)
            return 0
        if args.cmd == "block":
            if args.action == "list":
                print_profile(profile)
                return 0
            if args.action == "add":
                block = profile.add_block(args.title, parse_items(args.items), block_id=args.block_id, index=args.at)
                print(f"added block {block['id']}: {block['title']} — {', '.join(block['items'])}")
            elif args.action == "update":
                block = profile.update_block(args.block_id, title=args.title,
                                             items=parse_items(args.items) if args.items is not None else None,
                                             new_id=args.new_id)
                print(f"updated block {block['id']}: {block['title']} — {', '.join(block['items'])}")
            elif args.action == "rm":
                block = profile.remove_block(args.block_id)
                print(f"removed block {block['id']}")
            elif args.action == "move":
                block = profile.move_block(args.block_id, args.index)
                print(f"moved block {block['id']} to index {args.index}")
            changed = True
        elif args.cmd == "item":
            if args.action == "add":
                item = profile.add_item(args.block_id, args.item, args.at)
                print(f"added item {item!r} to {args.block_id}")
            elif args.action == "update":
                item = profile.update_item(args.block_id, args.index, args.item)
                print(f"updated item {args.index} in {args.block_id}: {item!r}")
            elif args.action == "rm":
                removed = profile.remove_item(args.block_id, item=args.item, index=args.at)
                print(f"removed item {removed!r} from {args.block_id}")
            changed = True
        elif args.cmd == "link":
            if args.action == "add":
                url = profile.add_link(args.url, args.at)
                print(f"added link {url}")
            elif args.action == "update":
                url = profile.update_link(args.index, args.url)
                print(f"updated link {args.index}: {url}")
            elif args.action == "rm":
                removed = profile.remove_link(url=args.url, index=args.at)
                print(f"removed link {removed}")
            elif args.action == "title":
                title = profile.set_contacts_title(args.title)
                print(f"contacts title: {title}")
            changed = True
        elif args.cmd == "header":
            if args.clear_note and args.note is not None:
                raise ProfileError("header: pass either --note or --clear-note, not both")
            if all(v is None for v in (args.name, args.suffix, args.tagline, args.note, args.columns,
                                       args.pad_x, args.pad_y)) and not args.clear_note:
                raise ProfileError("header: pass at least one of --name/--suffix/--tagline/--note/"
                                   "--clear-note/--columns/--pad-x/--pad-y")
            note = "" if args.clear_note else args.note
            profile.set_header(name=args.name, suffix=args.suffix, tagline=args.tagline,
                               note=note, columns=args.columns, pad_x=args.pad_x, pad_y=args.pad_y)
            print("header updated")
            changed = True
        if changed:
            rebuild(profile, enabled=not args.no_build)
        return 0
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
