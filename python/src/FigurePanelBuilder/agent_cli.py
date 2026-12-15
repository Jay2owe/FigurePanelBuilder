"""JSON entry point for headless FigurePanelBuilder requests."""
import json
from pathlib import Path
import sys
from . import actions, context


def main():
    args = sys.argv[1:]
    try:
        root = Path.cwd()
        if "--root" in args:
            i = args.index("--root")
            root = Path(args[i+1]).resolve(strict=True)
            del args[i:i+2]
        verb = args.pop(0) if args else "discover"
        if verb == "discover" and not args:
            out = actions.discover()
        elif verb == "describe" and len(args) == 1:
            out = actions.describe(args[0])
        elif verb == "context":
            out = (context.search(" ".join(args[1:])) if args[:1] == ["search"] else
                   context.read(" ".join(args) or "overview", format="json"))
        elif verb == "inspect" and len(args) <= 1:
            out = actions.dispatch({"action": "analyze", "params": {
                "source": args[0] if args else ":demo:"}}, root=root)
        elif verb in ("run", "submit", "script") and len(args) == 1:
            raw = args[0]
            if raw == "-":
                raw = sys.stdin.buffer.read().decode("utf-8-sig")
            elif raw.startswith("@"):
                raw = actions._path(root, raw[1:]).read_text(encoding="utf-8-sig")
            out = actions.dispatch(json.loads(raw), root=root, script=verb == "script")
        else:
            raise ValueError("Use discover, describe ACTION, context TOPIC, inspect [SOURCE], script or run JSON")
        text = json.dumps(out, ensure_ascii=False, allow_nan=False)
    except Exception as e:
        out = {"ok": False, "error": str(e)}
        text = json.dumps(out)
    sys.stdout.buffer.write((text + "\n").encode("utf8"))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
