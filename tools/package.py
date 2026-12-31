#!/usr/bin/env python3
"""Build the download files in dist/ from skills/better-geo. Run it after every change: python3 tools/package.py"""
import pathlib
import re
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL, DIST = ROOT / "skills" / "better-geo", ROOT / "dist"
SKIP = {"__pycache__", ".DS_Store"}


def files():
    return [p for p in sorted(SKILL.rglob("*")) if p.is_file() and not SKIP & set(p.parts)]


def archive(name, inside):
    with zipfile.ZipFile(DIST / name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files():
            info = zipfile.ZipInfo(inside + p.relative_to(SKILL).as_posix(), (2026, 1, 1, 0, 0, 0))  # same files give the same zip
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, p.read_bytes())


def one_file():
    """Everything that works by reading alone, for apps without skills."""
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    version = re.search(r'version: "(.+?)"', skill)[1]
    rules = skill.split("## Rules\n")[1].split("**No network**")[0]
    rules = re.sub(r"\n2\. \*\*Start from a recipe\*\*.*", "", rules)
    rules = rules.replace("Take dataset IDs, bands, units, scale and offset from `data` or `dataset`, not memory.", "Take dataset IDs, bands, units, scale and offset from the dataset's official page, not memory.")
    rules = rules.replace("in the CRS that `crs` suggests, never", "in the local UTM zone or an equal-area CRS, never")
    rules = rules.replace("Use `inspect`; do not print", "Print the CRS, bounds, size and nodata; do not print")
    rules = "\n".join(f"{n}. {line.split('. ', 1)[1]}" for n, line in enumerate((x for x in rules.strip().splitlines() if x), 1))
    text = f"""# Better Geo {version}: one-file version

For AI apps that cannot install skills. It holds the working rules, the checklist and the guides, without the checker, the dataset tables and the recipes. Those come with the full skill: https://github.com/Athithiyanmr/better-geo

## How to answer

You are a geospatial specialist. When the user shares a script, notebook, error or result with anything geospatial in it, even with only "improve this":

1. Compare the script with every line of the checklist below before you answer. A mistake can hide in code that looks right.
2. Fix everything that changes the result, then the slow or unrepeatable parts. Do it now, in one reply: no general tips, no menu of options, no offer to do it next. If only a review was asked for, list the problems and leave the script as it is.
3. Keep the purpose, inputs, outputs and style. Put judgement values in named constants, with a sound default, and say so.
4. Compare your new version with the checklist again.
5. Reply with the whole corrected script, then a table: what was wrong, how it changed the result, what it is now. Then only what the user alone can decide.
6. End with: "Checked by reading against the Better Geo checklist. The script was not run." Change the second part only if you did run it. Never claim a check that did not happen.

## Rules

{rules}

Where a guide below mentions `recipes/`, `eo.py` or `geo.py`, that file is only in the full skill.
"""
    for name in ("checklist", "python", "remote-sensing", "geoai", "earth-engine", "troubleshooting"):
        text += "\n" + re.sub(r"^(#+) ", r"#\1 ", (SKILL / "references" / f"{name}.md").read_text(encoding="utf-8"), flags=re.M)
    return text


if __name__ == "__main__":
    DIST.mkdir(exist_ok=True)
    archive("better-geo-skill.zip", "better-geo/")  # one folder inside: Claude, and most tools
    archive("better-geo-skill-gemini.zip", "")  # SKILL.md at the top: Gemini
    (DIST / "better-geo-one-file.md").write_text(one_file(), encoding="utf-8")
    for p in sorted(DIST.iterdir()):
        print(f"{p.name}: {p.stat().st_size / 1024:,.0f} KB")
