"""The app draws a player, an injury, a team, a choice and a sortable column in one place, app/ui.js
(plan ui-components.md): these fail when a screen draws its own."""

import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
SCREENS = sorted(p for p in APP.glob("*.js") if p.name not in ("ui.js", "sw.js"))
# What only ui.js writes -> the part to use instead.
OWN_COPIES = {
    r"href=\$?\{?[`\"']#/player/": "PlayerLink or PlayerName",
    r"class=[^>]*\b(plink|pn-name)\b": "PlayerLink or PlayerName",
    r"href=\$?\{?[`\"']#/team/|class=\"tlink": "TeamLink",
    r"class=[^>]*\bhurt\b|'Day to day'|\bDTD:": "InjuryTag",
    r"class=\"owner\b": "Owner",
    r"assets\.nhle\.com/logos|class=[^>]*\blogo-img\b": "Logo",
    r"class=\"seg\"": "Switch",
    r"class=\"toggle\b|class=\$\{`toggle": "Toggle",
    r"class=\"pl-tabs\"": "PageTabs",
    r"aria-sort=": "SortHead",
    r"class=\"pl-(head|box|day)\b|class=\$\{`pl-(box|day)": "PageHead, StatBox or DayBox",
    r"class=\"[^\"]*\bpoints\b": "Points",
    r"Loading…": "Busy, or a shape from shapes.js",
    r"^const store = ": "store",
}


@pytest.mark.parametrize("screen", SCREENS, ids=lambda p: p.name)
def test_screen_uses_the_shared_parts(screen):
    text = screen.read_text(encoding="utf-8")
    found = [f"{screen.name}:{text[:m.start()].count(chr(10)) + 1} draws its own: use {part} from ui.js"
             for pattern, part in OWN_COPIES.items() for m in re.finditer(pattern, text, re.M)]
    assert not found, "\n".join(found)


def test_every_module_is_kept_offline():
    """A module missing from the service worker's shell leaves the app blank offline."""
    shell = (APP / "sw.js").read_text(encoding="utf-8")
    assert [p.name for p in APP.glob("*.js") if p.name != "sw.js" and f"'{p.name}'" not in shell] == []


def test_imports_name_what_the_module_exports():
    """A name no module exports stops the whole app from loading."""
    exports = {p.name: set(re.findall(r"^export (?:async )?(?:function|const) (\w+)", p.read_text(encoding="utf-8"), re.M))
               for p in APP.glob("*.js")}
    for p in APP.glob("*.js"):
        for names, module in re.findall(r"^import \{([^}]*)\} from '\./(\w+\.js)'", p.read_text(encoding="utf-8"), re.M):
            wanted = {n.split(" as ")[0].strip() for n in names.split(",") if n.strip()}
            assert wanted <= exports[module], f"{p.name} imports {wanted - exports[module]} from {module}"


def test_shared_names_are_imported_where_used():
    """A shared name used without its import only fails once that screen draws, in the browser."""
    text = {p.name: p.read_text(encoding="utf-8") for p in APP.glob("*.js") if p.name != "sw.js"}
    shared = {n for name in ("ui.js", "layout.js", "vendor") if name in text
              for n in re.findall(r"^export (?:async )?(?:function|const) (\w+)", text[name], re.M)} | {"useState", "useEffect", "useRef", "useCallback"}
    for name, body in text.items():
        code = re.sub(r"(?m)^\s*//.*$|(?<=\s)// .*$", "", body)
        known = {n.split(" as ")[-1].strip() for names in re.findall(r"^import \{([^}]*)\}", code, re.M) for n in names.split(",")}
        known |= set(re.findall(r"(?:function|const|let) (\w+)", code)) | {n.strip() for group in re.findall(r"(?:const|let) \{([^}=]*)\}", code) for n in group.split(",")}
        used = {n for n in shared if re.search(rf"\b{n}\(|<\$\{{{n}\}}|\$\{{{n}\b", code)}
        assert used <= known, f"{name} uses {sorted(used - known)} without importing it"


# Names a screen writes for its own reading, with no style meant.
NO_STYLE = {"pulled", "sum-side", "badge", "np", "career", "teams", "season", "more-shape", "busy"}


def test_every_class_has_a_style():
    """A style removed as unused while another screen still has it breaks that screen's layout
    (2026-12-31: Free agents on a PC stopped scrolling when Plan's old styles went)."""
    css = re.sub(r"/\*.*?\*/", "", (APP / "app.css").read_text(encoding="utf-8"), flags=re.S)
    styled = set(re.findall(r"\.([a-zA-Z][\w-]*)", css)) | NO_STYLE
    missing = set()
    for p in SCREENS + [APP / "ui.js"]:
        text = p.read_text(encoding="utf-8")
        plain = re.findall(r'\b(?:class|cls)="([^"$]*)"', text)
        chosen = [s for x in re.findall(r"\b(?:class|cls)=\$\{([^{}`]*)\}", text) for s in re.findall(r"'([\w -]+)'", re.sub(r"===?\s*'[^']*'", "", x))]
        missing |= {f"{p.name}: {c}" for names in plain + chosen for c in names.split() if c not in styled}
    assert not missing, sorted(missing)
