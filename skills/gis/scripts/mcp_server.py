#!/usr/bin/env python3
"""Optional MCP server (stdio, standard library only) for apps that do not load Claude Code plugins.

It offers one tool that takes the same commands as geo.py, so it adds very little to the model's context.
"""
import contextlib
import io
import json
import shlex
import sys

import geo

TOOL = {
    "name": "geo",
    "description": (
        "Geospatial lookups, offline unless noted. Commands: 'data WORDS [--at LON,LAT] [--year Y] [--max-gsd M]' finds datasets, open sources first; "
        "'scenes landsat|s2|s1 --at LON LAT --km 20 --from DATE --to DATE' lists real images (online); 'recipe' lists ready-made analyses; "
        "'dataset ID [--band B]' gives bands, scale, offset, QA bits; 'fn NAME' gives an Earth Engine signature; "
        "'crs LON LAT' or 'crs W S E N' picks a projection; 'review FILE' says what a script does, its mistakes and what to settle: run it first for any request to improve or fix one; 'check FILE' lists only the mistakes; "
        "'inspect FILE' summarises a raster or vector file; 'env' lists installed packages. "
        "Use it instead of recalling dataset IDs, bands or functions."
    ),
    "inputSchema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}


def run(command):
    out = io.StringIO()
    argv = shlex.split(command, posix=sys.platform != "win32")
    if argv[:1] == ["hook"]:
        return "Unknown command.", True
    if "-" in argv:  # standard input carries the protocol here
        return "Save the code to a file and give its path.", True
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            geo.main(argv)
        except SystemExit as e:  # argparse reports bad usage this way
            return out.getvalue(), bool(e.code)
        except Exception as e:
            return f"{out.getvalue()}{type(e).__name__}: {e}", True
    return out.getvalue(), False


def answer(msg):
    method = msg.get("method")
    if method == "initialize":
        return {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                "serverInfo": {"name": "better-geo", "version": "0.1.0"}}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        text, failed = run(str(msg["params"].get("arguments", {}).get("command", "")))
        return {"content": [{"type": "text", "text": text}], "isError": failed}
    if method == "ping":
        return {}
    return None


def main():
    wire = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        if "id" not in msg:
            continue  # a notification needs no reply
        result = answer(msg)
        reply = {"jsonrpc": "2.0", "id": msg["id"]}
        reply.update({"result": result} if result is not None else {"error": {"code": -32601, "message": "Method not found"}})
        wire.write(json.dumps(reply) + "\n")
        wire.flush()


if __name__ == "__main__":
    main()
