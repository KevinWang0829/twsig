"""Static checks on the files under app/web: what the pages may contain, and that the local server serves them.

The rules are written against every file of a kind (every .css, every .js/.mjs/.json/.svg/.html under app/web),
not against today's files, so they keep holding as later pages are added. Each checking function has unit tests
with planted violations, so a rule that stops catching its violation fails here first."""
import re
from pathlib import Path

import pytest
from test_serve import login, serve_mod, start, world  # noqa: F401  (fixtures and helpers reused as they are)

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "app" / "web"
TEXT_SUFFIXES = (".js", ".mjs", ".json", ".svg", ".html", ".css")
CJK = re.compile("[\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]")


# ---- comment stripping (shared by the checks below)

def strip_comments(src: str, js: bool = False) -> str:
    """Remove /* ... */ comments, and (js=True) // line comments, leaving string contents untouched.

    A `//` inside a quoted string (such as the SVG namespace) is not a comment. In js a regular-expression literal
    (recognised by what precedes the slash) is copied through whole, so a quote inside it opens no string.
    Limit: `${...}` inside a template literal is not parsed, and a slash after `)` or `}` is read as division;
    a file that confuses the reader can only produce a false failure (an unterminated string swallows the rest),
    never hide a violation behind a comment."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c in "\"'`":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1])
            i = j + 1
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        elif js and src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif js and c == "/" and regex_may_start("".join(out)):
            j, in_class = i + 1, False
            while j < n and src[j] != "\n" and (in_class or src[j] != "/"):
                if src[j] == "\\":
                    j += 1
                elif src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                j += 1
            out.append(src[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def regex_may_start(before: str) -> bool:
    """True when a `/` after this code starts a regex literal (not a division)."""
    t = before.rstrip()
    return not t or t[-1] in "(,=:[!&|?{};+-*%<>~^" or re.search(r"\b(return|typeof|case|in|of)$", t) is not None


def test_strip_comments_keeps_strings_and_drops_comments():
    js = 'const ns = "http://www.w3.org/2000/svg"; // note http://example.com\n/* a // b */ let x = 1; // end'
    t = strip_comments(js, js=True)
    assert "http://www.w3.org/2000/svg" in t and "example.com" not in t and "a // b" not in t and "let x = 1;" in t
    assert strip_comments("a { color: red } /* #fff */ b {}").count("#fff") == 0
    assert strip_comments("x = 'it\\'s // fine'; // gone", js=True).strip() == "x = 'it\\'s // fine';"
    assert "// kept" in strip_comments("a { background: url(//kept) } // kept")      # css has no line comments


def test_strip_comments_reads_a_regex_literal_with_a_quote():
    src = 'const r = /"/g; // gone "\nconst s = a / b; // gone\nconst t = x.replace(/[/"]/g, ""); // gone'
    t = strip_comments(src, js=True)
    assert 'const r = /"/g;' in t and "gone" not in t and "a / b;" in t and '/[/"]/g' in t


def files(*suffixes, under=WEB):
    found = sorted(f for f in under.rglob("*") if f.is_file() and f.suffix in suffixes)
    assert found, f"no {suffixes} files under {under}"
    return found


def code(f: Path) -> str:
    return strip_comments(f.read_text(encoding="utf-8"), js=f.suffix in {".js", ".mjs"})


def declarations(css: str):
    """(property, value) of every declaration in a stripped css text."""
    for block in re.findall(r"\{([^{}]*)\}", css):
        for prop, value in re.findall(r"(?:^|;)\s*([a-zA-Z0-9_-]+)\s*:\s*([^;]+)", block):
            yield prop, value.strip()


def tokens() -> dict:
    return {k: v for k, v in declarations(code(WEB / "css" / "tokens.css")) if k.startswith("--")}


# ---- spacing, radius, font size

SPACING_PROP = re.compile(r"^((grid-)?(row-|column-)?gap|padding[a-z-]*|margin[a-z-]*|top|right|bottom|left|inset[a-z-]*"
                          r"|scroll-margin[a-z-]*|scroll-padding[a-z-]*|--space-[a-z0-9-]+)$")
RADIUS_PROP = re.compile(r"^(border(-[a-z]+)*-radius|--radius-[a-z0-9-]+)$")
NUMBER = r"-?\d*\.?\d+"


def spacing_problems(value: str, known: dict) -> list:
    """The parts of a spacing value that are not: 0, auto, a percentage, an fr, a px multiple of 4, or a
    var(--space-*) that tokens.css defines. calc(), max() and min() are read flat; every length inside them must
    pass the same test."""
    v = value.replace("!important", "")
    v = re.sub(r"var\((--space-[a-z0-9-]+)\)", lambda m: " 0 " if m.group(1) in known else " ?var ", v)
    v = re.sub(r"\b(max|min)\(", " ", v)
    v = re.sub(r"[(),]", " ", v)
    calc = "calc" in v
    bad = []
    for tok in v.split():
        if tok in {"calc", "auto", "inherit", "initial", "unset", "0"} or (calc and tok in {"+", "-", "*", "/"}):
            continue
        if re.fullmatch(NUMBER + "(%|fr)", tok):
            continue
        m = re.fullmatch("(" + NUMBER + ")px", tok)
        if m and float(m.group(1)) % 4 == 0:
            continue
        if calc and re.fullmatch(NUMBER, tok):                 # a multiplier inside calc()
            continue
        bad.append(tok)
    return bad


def radius_problems(value: str, known: dict) -> list:
    """Every radius is px between 8 and 40, or a var(--radius-*) that tokens.css defines."""
    v = re.sub(r"var\((--radius-[a-z0-9-]+)\)", lambda m: " 8px " if m.group(1) in known else " ?var ", value)
    bad = []
    for tok in v.replace("/", " ").replace("!important", "").split():
        m = re.fullmatch("(" + NUMBER + ")px", tok)
        if not (m and 8 <= float(m.group(1)) <= 40):
            bad.append(tok)
    return bad


KNOWN = {"--space-1": "4px", "--space-4": "16px", "--radius-s": "8px"}


@pytest.mark.parametrize("value", ["0.5rem", "10em", "3vw", "5px", "1ch", "calc(100% - 5px)", "10", "var(--nope)",
                                   "min(8px, 2vw)", "0 10px", "-6px", "max(6px, 50%)",
                                   "max(var(--nope), 50%)"])
def test_spacing_rule_rejects(value):
    assert spacing_problems(value, KNOWN), value


@pytest.mark.parametrize("value", ["0", "0 auto", "-12px", "16px 4px", "50%", "1fr", "var(--space-4)",
                                   "calc(100% - 8px)", "calc(-1 * var(--space-4))", "0 -12px !important",
                                   "0 max(var(--space-4), calc((100% - 1000px) / 2))", "min(8px, 50%)"])
def test_spacing_rule_accepts(value):
    assert spacing_problems(value, KNOWN) == [], value


@pytest.mark.parametrize("value", ["0", "4px", "50%", "999px", "1rem", "0.5em", "var(--space-4)", "8px 50%"])
def test_radius_rule_rejects(value):
    assert radius_problems(value, KNOWN), value


@pytest.mark.parametrize("value", ["8px", "40px", "8px 16px 24px 40px", "var(--radius-s)"])
def test_radius_rule_accepts(value):
    assert radius_problems(value, KNOWN) == []


def test_spacing_properties_include_scroll_margin_and_padding():
    for prop in ("scroll-margin", "scroll-margin-top", "scroll-padding-inline", "padding-block", "margin-left", "inset",
                 "row-gap", "gap", "top", "--space-3"):
        assert SPACING_PROP.match(prop), prop
    assert not SPACING_PROP.match("border-top") and not SPACING_PROP.match("font-size")


# Text is 14px, 16px or 18px. The two display figures of the Today page are the only other sizes, each in its one
# rule: the account's total (32px) and the figure that leads a view of the inspector (24px).
TEXT_SIZES = {"14px", "16px", "18px"}
DISPLAY_SIZES = {".acct-value": "32px", ".insp-figure": "24px"}


def font_sizes(css: str):
    """(selectors, value) of every font-size declaration in a stripped css text."""
    for selectors, block in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for prop, value in declarations("{" + block + "}"):
            if prop == "font-size":
                yield selectors.strip(), value


def size_problems(css: str) -> list:
    """The font sizes that are neither a text size nor a display size in the rule it belongs to."""
    return [(sel, value) for sel, value in font_sizes(css) if value not in TEXT_SIZES and DISPLAY_SIZES.get(sel) != value]


def test_the_size_check_catches_planted_sizes():
    planted = (".a { font-size: 16px } .acct-value { font-size: 32px; } .b { font-size: 32px } .insp-figure { font-size: 32px }"
               " @media (min-width: 1440px) { .c { font-size: 20px; } } .d, .acct-value { font-size: 32px }")
    assert size_problems(planted) == [(".b", "32px"), (".insp-figure", "32px"), (".c", "20px"), (".d, .acct-value", "32px")]


def test_css_spacing_is_on_the_4px_grid_and_sizes_are_the_three_allowed():
    known, seen = tokens(), 0
    assert "--space-1" in known and "--radius-s" in known
    for f in files(".css"):
        text = code(f)
        assert size_problems(text) == [], f.name
        for prop, value in declarations(text):
            if SPACING_PROP.match(prop):
                assert spacing_problems(value, known) == [], (f.name, prop, value)
                seen += 1
            elif RADIUS_PROP.match(prop):
                assert radius_problems(value, known) == [], (f.name, prop, value)
            elif prop == "font":
                assert not re.search(r"\d(px|r?em|pt|%)", value), (f.name, "use font-size, not the font shorthand")
            assert "gradient" not in value, (f.name, prop, value)
            assert prop != "text-shadow", f.name
        assert "gradient" not in text, f.name
    assert seen
    # each display size is used, once
    used = [(sel, v) for sel, v in font_sizes(code(WEB / "css" / "app.css")) if v not in TEXT_SIZES]
    assert sorted(used) == sorted(DISPLAY_SIZES.items())


# ---- colours

NAMED_COLOURS = set("""aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet
brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod
darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue
firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid
mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream
mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen
paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red rosybrown royalblue
saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen
steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen
canvas canvastext buttonface buttontext field fieldtext highlight highlighttext linktext visitedtext activetext
graytext window windowtext mark marktext selecteditem selecteditemtext accentcolor accentcolortext""".split())
COLOUR_PROP = re.compile(r"^(--[a-zA-Z0-9_-]+|color|background|background-color|border(-[a-z]+)*|outline(-[a-z]+)*|fill"
                         r"|stroke|box-shadow|caret-color|accent-color|text-decoration(-[a-z]+)*|column-rule(-[a-z]+)*)$")
HEX = re.compile(r"#[0-9a-fA-F]{3,8}(?![\w-])")
PINNED_COLOURS = {"#000000", "#EDEDED", "#8C8C8C", "#141414", "#FF453A", "#32D74B"}


def colour_problems(value: str) -> list:
    """The colours in a value that are not var(--…), inherit, transparent, currentColor or none: hex colours,
    colour functions (color-mix excepted), and any CSS named colour."""
    v = re.sub(r"url\([^)]*\)", " ", value)
    v = re.sub(r"var\(\s*--[a-zA-Z0-9_-]+\s*\)", " ", v)
    bad = HEX.findall(v)
    v = HEX.sub(" ", v)
    bad += [m + "(" for m in re.findall(r"\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|light-dark)\(", v)]
    bad += [w for w in re.findall(r"[a-zA-Z][a-zA-Z-]*", v) if w.lower() in NAMED_COLOURS]
    return bad


def defined_colours(css: str) -> set:
    """Every colour a stylesheet writes out (upper-cased hex, or the offending name or function)."""
    found = set()
    for _, value in declarations(css):
        found |= {h.upper() for h in HEX.findall(value)}
        found |= {b for b in colour_problems(value) if not b.startswith("#")}
    return found


@pytest.mark.parametrize("prop,value", [
    ("color", "tomato"), ("background", "rebeccapurple"), ("border", "1px solid #fff"),
    ("border-top-color", "Red"), ("box-shadow", "0 0 4px rgba(0, 0, 0, .5)"), ("fill", "hsl(1 2% 3%)"),
    ("--accent", "#123456"), ("outline", "2px solid WHITE"), ("caret-color", "oklch(1 0 0)"),
    ("background", "linear-gradient(black, var(--bg))"), ("text-decoration-color", "gold")])
def test_colour_rule_rejects(prop, value):
    assert COLOUR_PROP.match(prop) and colour_problems(value), (prop, value)


@pytest.mark.parametrize("value", ["var(--text)", "inherit", "transparent", "currentColor", "none",
                                   "2px solid var(--text)", "url(a.png) no-repeat", "0 0 8px color-mix(in srgb, var(--bg) 50%, transparent)"])
def test_colour_rule_accepts(value):
    assert colour_problems(value) == [], value


def test_tokens_define_exactly_the_six_colours():
    assert defined_colours("a { --bg: #000000; --text: #EDEDED; --text-secondary: #8c8c8c; --hover: #141414;"
                           " --buy: #FF453A; --sell: #32D74B }") == PINNED_COLOURS
    assert defined_colours("a { --accent: #123456 }") == {"#123456"}
    assert defined_colours("a { --accent: tomato }") == {"tomato"}
    assert defined_colours("a { --x: rgb(1 2 3) }") == {"rgb("}


def test_colours_come_only_from_the_tokens():
    assert defined_colours(code(WEB / "css" / "tokens.css")) == PINNED_COLOURS
    for f in files(".css"):
        if f.name == "tokens.css":
            continue
        for prop, value in declarations(code(f)):
            if COLOUR_PROP.match(prop):
                assert colour_problems(value) == [], (f.name, prop, value)


# ---- secondary actions revealed by intent

def act_hidden_by_display(css: str) -> bool:
    return any(re.search(r"\.act(?![\w-])", sel) and re.search(r"display\s*:\s*none", body)
               for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css))


def reveals_by_intent(css: str) -> bool:
    m = re.search(r"@media\s*\(hover:\s*hover\)\s*\{(.*?\}\s*)\}", css, re.S)
    if not m:
        return False
    block = m.group(1)
    hide = re.search(r"\.act\s*\{[^{}]*opacity\s*:\s*0\s*[;}]", block)
    show = re.search(r"\.row:hover\s+\.act[^{]*\.row:focus-within\s+\.act\s*\{[^{}]*opacity\s*:\s*1", block, re.S)
    return bool(hide and show)


def test_intent_checks_catch_their_violations():
    good = "@media (hover: hover) { .act { opacity: 0; } .row:hover .act, .row:focus-within .act { opacity: 1; } }"
    assert reveals_by_intent(good) and not act_hidden_by_display(good)
    assert not reveals_by_intent(".act { opacity: 0; }")
    assert not reveals_by_intent("@media (hover: hover) { .act { opacity: 0; } }")
    assert act_hidden_by_display(".row .act { display: none; }")
    assert act_hidden_by_display("@media (hover: hover) { .act { display:none } }")
    assert not act_hidden_by_display(".actor { display: none; }")


def test_secondary_actions_appear_on_hover_or_focus_by_opacity():
    assert reveals_by_intent(code(WEB / "css" / "app.css"))
    for f in files(".css"):
        assert not act_hidden_by_display(code(f)), f


# ---- scrolling: only the page scrolls, so neither the navigation nor the header moves with an overscroll bounce

def rule(css: str, selector: str) -> dict:
    """The declarations of the rules whose selector is exactly `selector`, later ones winning."""
    out = {}
    for sel, block in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selector in [x.strip() for x in sel.split(",")]:
            out.update(dict(re.findall(r"(?:^|;)\s*([a-zA-Z0-9_-]+)\s*:\s*([^;]+?)\s*(?=;|$)", block)))
    return out


def test_only_the_page_scrolls():
    css = code(WEB / "css" / "app.css")
    for root in ("html", "body"):
        assert rule(css, root).get("overflow") == "hidden", root
        assert rule(css, root).get("overscroll-behavior") == "none", root
    assert rule(css, ".app").get("height") == "100vh" and "min-height" not in rule(css, ".app")
    # the sidebar at the window's left edge, the content column taking the rest (no centring columns)
    assert rule(css, ".app").get("grid-template-columns") == "184px minmax(0, 1fr)"
    assert rule(css, "nav").get("position") != "sticky"
    # the content column is a column: the header stays, the page under it is the one element that scrolls
    content = rule(css, ".content")
    assert content.get("display") == "flex" and content.get("flex-direction") == "column"
    assert not {"overflow", "overflow-y"} & set(content), content
    assert rule(css, "#top").get("flex") == "none" and "overflow-y" not in rule(css, "#top")
    assert rule(css, "#page").get("overflow-y") == "auto" and rule(css, "#page").get("min-height") == "0"
    # the readable measure is on what is inside, so the page's scrollbar sits at the window's edge
    assert "max-width" not in rule(css, "#page")
    assert rule(css, "#page > *").get("max-width") == "1264px" and rule(css, "#top > *").get("max-width") == "1264px"
    # running text keeps a readable measure
    assert rule(css, "#page > .help").get("max-width") == "1000px"
    # the page behind a dialog does not scroll: the lock is on the element that scrolls
    assert rule(css, "body.modal-open #page").get("overflow-y") == "hidden"
    # nothing scrolls the window itself any more, and navigation scrolls the page back to its top
    assert not [f for f in files(".js") if re.search(r"window\.scrollTo|scrollingElement", code(f))]
    assert "el.page.scrollTop = 0" in code(WEB / "js" / "app.js")


def today_css():
    """app.css as (the rules outside the wide-window query, the rules inside it)."""
    css = code(WEB / "css" / "app.css")
    blocks = re.findall(r"@media \(min-width: 1440px\) \{(.*?)\n\}", css, re.S)
    assert len(blocks) == 1, "one wide-window block"
    return css.replace(blocks[0], ""), blocks[0]


def test_today_is_one_column_in_a_window_and_two_panes_in_a_wide_one():
    css = code(WEB / "css" / "app.css")
    js = code(WEB / "js" / "pages" / "today.js")
    base, wide = today_css()
    # in a window: one column, no panes side by side, nothing sticky
    assert rule(base, ".today").get("display") == "flex" and rule(base, ".today").get("flex-direction") == "column"
    assert not {"display", "grid-template-columns"} & set(rule(base, ".today-panes"))
    assert "sticky" not in base
    # the page itself does not scroll on Today: the band stands above the panes, each pane scrolls on its own, and
    # the panes take the height the band leaves
    assert rule(base, "#page:has(> .today)") == {"overflow": "hidden", "padding-bottom": "0"}
    assert rule(base, "#page > .today").get("height") == "100%" and rule(base, "#page > .today > .t-account").get("flex") == "none"
    panes = rule(base, "#page > .today > .today-panes")
    assert (panes.get("position"), panes.get("flex"), panes.get("min-height")) == ("relative", "1 1 auto", "0")
    for pane in (".today-main", ".today-insp"):
        r = rule(base, pane)
        assert (r.get("height"), r.get("overflow-y"), r.get("overflow-anchor")) == ("100%", "auto", "none"), pane
        assert rule(base, f"body.modal-open {pane}").get("overflow-y") == "hidden", pane
    # the page in its order of importance: the account band, the list, what waits, the candidates, the market strip
    # of a window, and the inspector beside the main pane
    marks = ('class: "t-account"', 'class: "today-panes"', 'class: "today-main"', 'section("list", ', 'section("actions", ',
             'section("slots", ', 'section("market", ', "page.aside));")
    places = [js.index(m) for m in marks]
    assert places == sorted(places), places
    # in a wide window: the main pane and a 432px inspector, separated by one hairline the panes' height
    panes = rule(wide, ".today-panes")
    assert panes.get("display") == "grid" and panes.get("grid-template-columns") == "minmax(0, 1fr) 432px"
    line = rule(wide, ".today-panes::before")
    assert (line.get("position"), line.get("top"), line.get("bottom"), line.get("right"), line.get("width")) == ("absolute", "0", "0", "432px", "1px")
    assert line.get("background") == "var(--hairline)"
    # the inspector scrolls on its own (the base rule): nothing in the wide block makes it sticky or limits it
    insp = rule(wide, ".today-insp")
    assert "position" not in insp and not {"overflow", "overflow-y", "height", "max-height"} & set(insp)
    # the page chooses the layout by the same breakpoint as the stylesheet, and draws again when it is crossed
    assert 'const WIDE = "(min-width: 1440px)";' in js
    assert "matchMedia(WIDE).matches" in js and 'matchMedia(WIDE).addEventListener("change"' in js
    assert 'page.aside = page.wide ? h("aside", { class: "today-insp", "aria-label": W.inspector }) : null;' in js
    assert 'page.wide ? null : section("market", marketStrip(vm))' in js
    # the market's chart is read only for the inspector; a window's strip has none
    strip = js[js.index("function marketStrip"):js.index("function lead(")]
    assert "figures(" in strip and "/api/market" not in strip and "plot(" not in strip
    # 1440px is wider than every table rule's window, so no table rule and the two panes ever meet
    widths = [int(w) for w in re.findall(r"@media \(max-width: (\d+)px\)", css)]
    assert widths and max(widths) < 1440


def test_the_account_band_leads_the_today_page():
    js = code(WEB / "js" / "pages" / "today.js")
    base, wide = today_css()
    # full width, closed by a hairline; the value is the page's one large figure and a link to the Scorecard
    assert rule(base, ".t-account").get("border-bottom") == "1px solid var(--hairline)"
    value = rule(base, ".acct-value")
    assert (value.get("font-size"), value.get("line-height"), value.get("font-weight")) == ("32px", "40px", "600")
    assert 'h("a", { class: "acct-figure", href: "#/scorecard"' in js
    # a window: the value at the left and the make-up at the right of one line, the chart under them, 120px high
    top = rule(base, ".acct-top")
    assert top.get("display") == "flex" and top.get("justify-content") == "space-between"
    assert rule(base, ".acct-plot").get("height") == "120px"
    # a wide window: the value over the make-up in a 400px column, the chart at the right, 152px high
    assert rule(wide, ".acct-full.charted").get("grid-template-columns") == "400px minmax(0, 1fr)"
    assert rule(wide, ".acct-top").get("display") == "block" and rule(wide, ".acct-plot").get("height") == "152px"
    # the gap: red ahead, green behind (the Taiwan convention), no colour of its own otherwise
    assert rule(base, ".gap.ahead").get("color") == "var(--buy)" and rule(base, ".gap.behind").get("color") == "var(--sell)"
    assert "color" not in rule(base, ".gap") and ".gap.even" not in base
    # the same two colours tint the area between the two lines, at 18%; the chart is drawn with it, without figures
    assert rule(base, ".chart-band.ahead").get("fill") == "color-mix(in srgb, var(--buy) 18%, transparent)"
    assert rule(base, ".chart-band.behind").get("fill") == "color-mix(in srgb, var(--sell) 18%, transparent)"
    assert "{ gap: true }" in js and "{ plain: true, fit: true, ...options }" in js
    chart = code(WEB / "js" / "ui" / "chart.js")
    assert chart.index('class: "chart-band') < chart.index('class: "chart-line"') < chart.index('class: "chart-price"')


def test_the_hairline_is_one_token_used_in_three_places():
    assert tokens().get("--hairline") == "color-mix(in srgb, var(--text) 12%, transparent)"
    css = code(WEB / "css" / "app.css")
    users = [sel.strip() for sel, block in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if "var(--hairline)" in block]
    assert users == [".t-account", ".list-summary", ".today-panes::before"]
    assert rule(css, ".list-summary").get("border-top") == "1px solid var(--hairline)"


def test_the_today_pages_one_primary_button_is_the_inspectors_record():
    pages = WEB / "js" / "pages"
    js = code(pages / "today.js")
    # one primary button in the page's code: the submit of the form that records the selected row
    assert len(re.findall(r'class: "btn"', js)) == 1
    form = js[js.index("function recordForm"):js.index("function stockView")]
    assert 'type: "submit", class: "btn", "data-key": "insp:record"' in form and "T.fill.open" in form
    # it is drawn only for a selection that can be recorded, and only where there is an inspector
    assert "v.record ? recordForm(v, form) : null" in js
    # the button at the right of the heading records every row and is a neutral one
    assert 'class: "btn-neutral", "data-key": "fill", onclick: () => openFills(vm.data) }, vm.fill)' in js
    # the rows shared with the Candidates page and the page's dialogs add none (a dialog's submit is its own)
    for name in ("candidate-rows.js", "today-dialogs.js"):
        assert 'class: "btn"' not in code(pages / name), name


def test_a_row_of_the_today_page_is_selected_by_click_or_key_and_says_so():
    js = code(WEB / "js" / "pages" / "today.js")
    css = code(WEB / "css" / "app.css")
    # focusable, Enter or Space, aria-selected; a click on a control inside the row is the control's
    assert 'row.setAttribute("tabindex", "0");' in js and 'event.key === "Enter" || event.key === " "' in js
    assert 'row.setAttribute("aria-selected", page.sel === key ? "true" : "false");' in js
    assert 'event.target.closest("a, button, input, .act") !== null' in js
    # Escape clears it; the selected row keeps the hover ground
    assert 'event.key !== "Escape"' in js
    hover = [sel for sel, block in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if "background: var(--hover)" in block
             and '.today .row[aria-selected="true"]' in [x.strip() for x in sel.split(",")]]
    assert len(hover) == 1 and ".today .row:not(.head):hover" in hover[0]
    # the selection and what was typed are kept across a re-read by the model's rule
    assert "selectionOf(vm, page.sel)" in js
    # in a window a row that can be recorded opens the dialog for that row alone
    assert "openFills(vm.data, row.id, `row:${row.key}`)" in js
    assert "fills.rows(current, ctx, only)" in code(WEB / "js" / "pages" / "today-dialogs.js")


def test_share_bars_are_greys_told_apart_by_lightness():
    css = code(WEB / "css" / "app.css")
    fills = [rule(css, f".seg-{k}").get("fill") for k in ("stocks", "core", "cash", "other")]
    assert fills[0] == "var(--text)" and fills[1] == "var(--text-secondary)"
    assert all(f and f.startswith("color-mix(in srgb, var(--text) ") for f in fills[2:]) and len(set(fills)) == 4
    for k in ("stocks", "core", "cash", "other"):
        assert rule(css, f".seg-{k}").get("background") == rule(css, f".seg-{k}").get("fill"), k
    assert not re.search(r"seg-[a-z]+[^{]*\{[^}]*var\(--(buy|sell)\)", css)
    # one kind of bar on the page: 8px high, as wide as its place in the band and 160px under the list
    assert rule(css, ".share-bar").get("height") == "8px"
    assert rule(css, ".sum-mix .share-bar").get("width") == "160px"
    # its parts carry the same classes as the swatches of its key, so nothing is told by the bar alone
    assert "seg.className = `seg-${p.key}`;" in code(WEB / "js" / "ui" / "chart.js")
    assert "class: `swatch seg-${p.key}`" in code(WEB / "js" / "pages" / "today.js")


def test_a_stock_name_is_a_link_on_every_page_that_lists_stocks():
    pages = WEB / "js" / "pages"
    for name in ("today.js", "ideas.js", "scorecard.js"):
        text = code(pages / name)
        assert "stockMaybeLink(" in text and not re.search(r"(?<![A-Za-z])stock\((row|a)\b", text), name
    assert "stockLink(s, hrefOf(s.code)" in code(pages / "holdings.js")
    assert "linker(vm.data)" in code(pages / "today.js") and "linker(vm.data)" in code(pages / "ideas.js")
    # a detail view's way back leads to the page it was opened from
    for name in ("holdings.js", "candidates.js"):
        assert "page.app.from" in code(pages / name), name


def test_inside_the_app_the_toolbar_band_is_52px():
    css = code(WEB / "css" / "app.css")
    assert rule(css, "html.in-app nav").get("padding-top") == "52px"
    assert rule(css, "html.in-app .top-line").get("min-height") == "52px"
    assert rule(css, "html.in-app #top").get("padding-top") == "0"
    assert rule(css, "html.in-app").get("background") == "transparent"
    assert rule(css, "html.in-app body").get("background") == "transparent"
    assert rule(css, ".content").get("background") == "var(--bg)"
    assert "export const BAND = 52;" in code(WEB / "js" / "route.js")


def test_text_is_not_selectable_except_what_is_read_or_typed():
    css = code(WEB / "css" / "app.css")
    assert rule(css, "body").get("user-select") == "none" and rule(css, "body").get("-webkit-user-select") == "none"
    for sel in ('input:not([type="radio"]):not([type="checkbox"])', "textarea", ".help p", ".top-lines",
                ".section-problems", ".dialog-problems"):
        assert rule(css, sel).get("user-select") == "text", sel
        assert rule(css, sel).get("cursor") == "text", sel
    assert "pointer" not in css.replace("pointerdown", "")
    for sel in ("a", "img", "svg"):
        assert rule(css, sel).get("-webkit-user-drag") == "none", sel


def test_only_shell_js_talks_to_the_mac_app():
    assert [f.name for f in files(".js") if "window.webkit" in code(f) or "webkit.messageHandlers" in code(f)] == ["shell.js"]


# ---- what the server serves

@pytest.fixture
def cli(start, world):  # noqa: F811
    return login(start(world["home"], world["anchor"], web_dir=WEB))


def js_imports(f: Path):
    t = code(f)
    found = re.findall(r"""(?:\bfrom|\bimport)\s*\(?\s*["'](\.{1,2}/[^"']+)["']""", t)
    return [(f.parent / p).resolve() for p in found]


def css_references(css: str, base: Path):
    """Files a stylesheet pulls in: url(...) and both forms of @import (`url(x)` and a bare string)."""
    refs = re.findall(r"url\(\s*[\"']?([^\"')\s]+)", css) + re.findall(r"@import\s+[\"']([^\"']+)[\"']", css)
    return [(WEB / r.lstrip("/") if r.startswith("/") else base / r).resolve() for r in refs if not r.startswith("data:")]


def test_the_three_kinds_of_button_are_defined_once_in_app_css():
    css = code(WEB / "css" / "app.css")
    for name in ("btn", "btn-neutral", "btn-quiet"):
        assert re.search(r"(^|[}\s,])\." + name + r"\s*\{", css), name


def test_css_references_cover_url_and_both_import_forms(tmp_path):
    css = '@import "a.css"; @import \'missing.css\'; @import url(b.css); @import url("c.css"); x{background:url(d.woff2)}'
    assert sorted(p.name for p in css_references(css, tmp_path)) == ["a.css", "b.css", "c.css", "d.woff2", "missing.css"]


def test_index_and_every_file_it_references_is_served(cli):
    index = (WEB / "index.html").read_text(encoding="utf-8")
    wanted = {"/": "text/html"}
    for ref in re.findall(r"""(?:href|src)="([^"]+)\"""", index):
        if not ref.startswith("#"):
            wanted["/" + ref.lstrip("/")] = None
    for f in files(".js", ".mjs"):
        wanted["/" + f.relative_to(WEB).as_posix()] = "text/javascript"
        for target in js_imports(f):
            assert target.is_file(), f"{f} imports {target}, which does not exist"
            wanted["/" + target.relative_to(WEB).as_posix()] = "text/javascript"
    for f in files(".css"):
        wanted["/" + f.relative_to(WEB).as_posix()] = "text/css"
        for target in css_references(code(f), f.parent):
            assert target.is_file(), f"{f} references {target}, which does not exist"
            wanted["/" + target.relative_to(WEB.resolve()).as_posix()] = None
    types = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".woff2": "font/woff2",
             ".html": "text/html"}
    for path, ctype in wanted.items():
        r = cli.request("GET", path)
        assert r.status == 200, (path, r.status)
        ctype = ctype or types.get(Path(path).suffix)
        if ctype:
            assert (r.header("Content-Type") or "").split(";")[0] == ctype, (path, r.header("Content-Type"))
    assert "/js/app.js" in wanted and "/css/tokens.css" in wanted and "/css/app.css" in wanted
    assert any(p.endswith(".woff2") for p in wanted)


def test_no_file_reaches_outside_this_machine():
    for f in files(*TEXT_SUFFIXES):
        t = code(f).replace("http://www.w3.org/2000/svg", "")        # the SVG namespace is not an address
        assert not re.search(r"""(https?:)?//[a-z0-9.-]+\.[a-z]{2,}""", t), f
        assert not re.search(r"""(?:src|href)\s*=\s*["']\s*(?:https?:)?//""", t), f
        assert not re.search(r"""url\(\s*["']?\s*(?:https?:)?//""", t), f
        assert not re.search(r"""@import\s+["']\s*(?:https?:)?//""", t), f


def decode_escapes(text: str, css: bool = False) -> str:
    text = re.sub(r"\\u\{([0-9a-fA-F]+)\}", lambda m: chr(int(m.group(1), 16)), text)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    text = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), text)
    if css:
        text = re.sub(r"\\([0-9a-fA-F]{1,6})\s?", lambda m: chr(min(int(m.group(1), 16), 0x10FFFF)), text)
    return text


def cjk_offenders(under: Path) -> list:
    """Files under `under` (other than js/text.js) whose code, with escapes decoded, contains Chinese or Japanese."""
    return [f for f in files(*TEXT_SUFFIXES, under=under)
            if f.relative_to(under).as_posix() != "js/text.js"
            and CJK.search(decode_escapes(code(f), css=f.suffix == ".css"))]


def test_the_cjk_check_sees_every_kind_of_file_and_escape(tmp_path):
    (tmp_path / "js" / "model").mkdir(parents=True)
    (tmp_path / "js" / "text.js").write_text('export const T = {a: "買進"};', encoding="utf-8")
    (tmp_path / "js" / "ok.js").write_text('// 買進 in a comment\nconst x = "buy";', encoding="utf-8")
    (tmp_path / "js" / "model" / "a.mjs").write_text('export const w = "賣出";', encoding="utf-8")
    (tmp_path / "js" / "escaped.js").write_text('export const w = "\\u8cb7\\u9032";', encoding="utf-8")
    (tmp_path / "js" / "escaped2.js").write_text('export const w = "\\u{8cb7}";', encoding="utf-8")
    (tmp_path / "data.json").write_text('{"w": "\\u8cb7"}', encoding="utf-8")
    (tmp_path / "a.svg").write_text("<svg><text>買</text></svg>", encoding="utf-8")
    (tmp_path / "a.css").write_text('a::before { content: "\\8CB7"; }', encoding="utf-8")
    names = sorted(f.name for f in cjk_offenders(tmp_path))
    assert names == ["a.css", "a.mjs", "a.svg", "data.json", "escaped.js", "escaped2.js"]


def test_the_two_sentences_are_nowhere():
    for f in WEB.rglob("*"):
        if f.is_file() and f.suffix != ".woff2":
            t = f.read_text(encoding="utf-8")
            assert "回測未通過" not in t and "不是投資建議" not in t, f
            t = decode_escapes(t)
            assert "回測未通過" not in t and "不是投資建議" not in t, f


MARKUP_WRITE = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function\b")


def test_scripts_never_write_markup_from_data():
    icon_js = WEB / "js" / "ui" / "icon.js"
    for f in files(*TEXT_SUFFIXES, under=WEB / "js"):
        if f != icon_js:
            assert not MARKUP_WRITE.search(code(f)), f


def test_icons_are_plain_18px_current_colour_markup():
    t = (WEB / "js" / "ui" / "icon.js").read_text(encoding="utf-8")
    assert "Reicon 1.2.5" in t and "MIT" in t
    assert not re.search(r"""(?:fill|stroke)="(?!none"|currentColor")""", t)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", strip_comments(t, js=True))
    assert (WEB / "vendor" / "reicon" / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    assert "SIL OPEN FONT LICENSE" in (WEB / "vendor" / "geist" / "LICENSE").read_text(encoding="utf-8").upper()


def test_chinese_text_lives_only_in_text_js():
    assert cjk_offenders(WEB) == []


def test_index_has_the_content_security_policy_and_no_inline_script_or_style():
    index = (WEB / "index.html").read_text(encoding="utf-8")
    meta = ('<meta http-equiv="Content-Security-Policy" '
            'content="default-src \'self\'; base-uri \'none\'; form-action \'none\'">')
    assert meta in index
    for tag in re.findall(r"<script\b[^>]*>", index):
        assert " src=" in tag, tag
    assert not re.search(r"<script\b[^>]*>(?!\s*</script>)", index)
    assert "<style" not in index and not re.search(r"\sstyle\s*=", index)
    assert not re.search(r"\son[a-z]+\s*=", index)
    for part in ('<nav', '<header id="top"', '<main id="page"', '<div id="dialog-root"'):
        assert part in index, part


def api_paths(text: str) -> list:
    return re.findall(r"""["'`](/api/[A-Za-z0-9_/.-]*)""", text)


def test_every_api_path_in_the_scripts_is_a_real_route():
    routes = {p for _, p in serve_mod().ROUTES}
    assert api_paths('fetch("/api/nope?x=1"); get(`/api/book`)') == ["/api/nope", "/api/book"]
    for f in files(*TEXT_SUFFIXES, under=WEB / "js"):
        for path in api_paths(code(f)):
            assert path in routes, (f, path)


# Cells that carry 未測, 自行管理 or the day of a stale price, by the source fragment that draws each (ruling R23).
NEVER_DROPPED = {
    "js/pages/candidate-rows.js": ["cell(c.kindLabel"],
    "js/pages/today.js": ['cell(row.reason, "reason")'],
    # a lot's breach day and whether it was bought under its line: the only place each lot's fact is shown
    "js/pages/holdings.js": ["stockCell(s, [s.untested && H.untested, s.managed && H.managed])", "closeCell(s),",
                             'cell(l.breach, "num")', 'cell(l.atEntry, "num c-atentry")'],
    "js/pages/ideas.js": ["words(r),"],
    # the list day, the stock, the result words (with 清單為事後補寫 under them), the stock's return and the higher
    # or beat word: a dash in place of a figure is told apart from a figure at any width
    "js/pages/scorecard.js": ['cell(r.day, "secondary")', "resultCell(r),", 'cell(r.stock, "num")', 'cell(r.core, "num")',
                             'cell(r.higher, "higher")', 'cell(r.beat, "beat")'],
    # 事後探索 and 目前 on a share option, 目前 on the trend rule, 登記的主要組合 on a combination; no column of these
    # tables ever drops
    "js/pages/settings.js": ["marks(r.marks)", "marks(r.current ? [S.current] : [])"],
}


def hidden_classes() -> set:
    """Every class a rule of app.css hides (the last class of a selector whose block says display: none)."""
    css = strip_comments((WEB / "css" / "app.css").read_text(encoding="utf-8"))
    out = set()
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if re.search(r"display\s*:\s*none", body):
            for sel in selectors.split(","):
                classes = re.findall(r"\.([\w-]+)", sel)
                if classes and not sel.strip().startswith("@"):
                    out.add(classes[-1])
    return out


def test_untested_managed_and_a_stale_day_sit_in_cells_that_never_drop():
    hidden = hidden_classes() - {"more", "act-wide"}            # the two forms of a row's actions swap places
    assert not {"st-marks", "st-share", "st-trend", "st-combo", "settings", "setup"} & hidden
    assert {"c-level", "c-distance", "c-since", "i-rank", "s-shares", "s-close", "s-fill", "s-source", "s-vsopen"} <= hidden
    for name, fragments in NEVER_DROPPED.items():
        lines = (WEB / name).read_text(encoding="utf-8").splitlines()
        for fragment in fragments:
            found = [ln for ln in lines if fragment in ln]
            assert found, (name, fragment)
            for ln in found:
                assert not set(re.findall(r"[\w-]+", ln)) & hidden, (name, ln)
    cand = (WEB / "js/pages/candidate-rows.js").read_text(encoding="utf-8")
    assert re.search(r"cell\(c\.level, \"[^\"]*c-level", cand)                # the level may drop: it holds no mark


STRUCTURAL = re.compile(r":nth-child|:nth-of-type|:nth-last-child|:nth-last-of-type|:first-child|:last-child|"
                        r":first-of-type|:last-of-type|:only-child|[+~]")


def structural_hiding(css: str) -> list:
    """Selectors of rules that hide (display: none or visibility: hidden) by position rather than by class."""
    out = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", strip_comments(css)):
        if re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", body):
            out += [sel.strip() for sel in selectors.split(",") if STRUCTURAL.search(sel)]
    return out


def test_the_structural_hiding_check_catches_a_planted_rule():
    planted = "@media (max-width: 799px) { .cand > div:nth-child(2) { display: none; } .a ~ .b { visibility: hidden } }"
    assert structural_hiding(planted) == [".cand > div:nth-child(2)", ".a ~ .b"]
    assert structural_hiding(".cand .c-level { display: none; } .x:first-child { color: red }") == []


# The elements that hold a mark (未測, 自行管理, the kind word with 未測, an idea's state words), and every element that
# contains one: the cell, its row and the page's own blocks. A clipping rule (overflow other than visible, an
# ellipsis, nowrap) may reach none of them: by one of these classes, or by a bare element or `*` (any `div`, `span`
# or `*` may be one of them) unless it excludes the mark cells with :not(.<class>). The one rule allowed to clip is
# the name's own ellipsis (.stock-name), which holds no mark.
MARK_CLASSES = {"stock-cell", "mark", "marks", "kind", "st-marks"}
HOLDS_MARKS = MARK_CLASSES | {"row", "stocks", "sold-grid", "cand", "ideas-grid", "rank", "list", "holdings", "ideas",
                              "candidates", "today", "scorecard", "content", "app", "settings", "setup", "st-table",
                              "st-share", "st-trend", "st-combo"}
CLIPS = re.compile(r"overflow(-[xy])?\s*:\s*(?!visible)[a-z]+|text-overflow\s*:|white-space\s*:\s*nowrap")


def clipping_marks(css: str) -> list:
    """Selectors of clipping rules that can reach an element holding marks."""
    out = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", strip_comments(css)):
        if not CLIPS.search(body):
            continue
        for sel in (x.strip() for x in selectors.split(",")):
            if sel.startswith("@") or not sel:
                continue
            last = re.split(r"\s+|>|\+|~", sel)[-1]
            classes = set(re.findall(r"(?<!:not\()\.([\w-]+)", re.sub(r":not\([^)]*\)", "", last)))
            excluded = set(re.findall(r":not\(\.([\w-]+)\)", last))
            bare = re.fullmatch(r"(div|span|\*)?(:not\(\.[\w-]+\))*", last) is not None and not classes
            if classes & HOLDS_MARKS:
                out.append(sel)
            elif bare and not MARK_CLASSES <= excluded:
                out.append(sel)
    return out


def test_the_mark_clipping_check_catches_planted_rules():
    planted = (".stock-cell { overflow: hidden; } .ideas .marks { white-space: nowrap; } .cand > div { text-overflow: ellipsis; }"
               " .cand > div:not(.kind) { overflow: hidden; } .stock-name { overflow: hidden; } .mark { flex: none; }"
               " .row > div { overflow: hidden; } .stock-cell > * { overflow: hidden; } .holdings .row div { white-space: nowrap; }"
               " .x > div:not(.kind):not(.marks):not(.stock-cell):not(.mark):not(.st-marks) { overflow: hidden; } .a .b { overflow: visible; }")
    assert clipping_marks(planted) == [".stock-cell", ".ideas .marks", ".cand > div", ".cand > div:not(.kind)",
                                       ".row > div", ".stock-cell > *", ".holdings .row div"]


def test_marks_are_never_cut_or_ellipsized():
    # a name may ellipsize (it has a title); a mark, a code and the kind word with 未測 may not (ruling R23)
    # the one exception is the page that scrolls (and its lock behind a dialog): it cuts nothing, what does not fit
    # is reached by scrolling; it may set overflow-y and no other clipping property
    # Today's page does not scroll at all (it holds the band and the two panes, which scroll themselves)
    scroller = {"#page", "body.modal-open #page"}
    still = {"#page:has(> .today)"}
    found = clipping_marks((WEB / "css" / "app.css").read_text(encoding="utf-8"))
    assert [s for s in found if s not in scroller | still] == []
    for sel in scroller:
        assert not {"overflow", "overflow-x", "text-overflow", "white-space"} & set(rule(code(WEB / "css" / "app.css"), sel)), sel
    for sel in still:
        assert rule(code(WEB / "css" / "app.css"), sel).get("overflow") == "hidden", sel
    cand = (WEB / "js/pages/candidate-rows.js").read_text(encoding="utf-8")
    assert 'cell(c.kindLabel, "kind")' in cand


def test_columns_are_hidden_by_class_only():
    assert structural_hiding((WEB / "css" / "app.css").read_text(encoding="utf-8")) == []


# ---- nothing dead: every module is reached and every fixed word is used

def test_every_page_module_is_reachable_from_the_shell():
    index = (WEB / "index.html").read_text(encoding="utf-8")
    todo = [(WEB / s).resolve() for s in re.findall(r"""<script[^>]*\bsrc="([^"]+)\"""", index)]
    assert todo, "index.html loads no script"
    seen = set()
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        todo.extend(t for t in js_imports(f) if t not in seen)
    every = {f.resolve() for f in (WEB / "js").rglob("*.js")}
    unreached = sorted(f.relative_to(WEB.resolve()).as_posix() for f in every - seen)
    assert unreached == [], f"no script imports {unreached}"
    for name in ("today", "holdings", "candidates", "ideas", "scorecard", "settings", "help", "setup"):
        assert (WEB / "js" / "pages" / f"{name}.js").resolve() in seen, name
        assert (WEB / "js" / "model" / f"{name}.js").resolve() in seen, name


def text_keys():
    """The top-level keys of T in text.js, and for each group (an object value) the keys one level down."""
    src = strip_comments((WEB / "js" / "text.js").read_text(encoding="utf-8"), js=True)
    body = src[src.index("export const T = {") + len("export const T = {"):]
    top, groups, depth, i, current = [], {}, 0, 0, None
    while i < len(body):
        c = body[i]
        if c in "\"'`":                                       # skip a string (template literals hold no nested `)
            j = i + 1
            while body[j] != c:
                j += 2 if body[j] == "\\" else 1
            i = j + 1
            continue
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
            if depth < 0:
                break
        else:
            m = re.match(r"([A-Za-z_]\w*)\s*:", body[i:])
            if m and (i == 0 or not re.match(r"[\w.]", body[i - 1])):
                if depth == 0:
                    current = m.group(1)
                    top.append(current)
                    rest = body[i + m.end():].lstrip()
                    if rest.startswith("{"):
                        groups[current] = []
                elif depth == 1 and current in groups:
                    groups[current].append(m.group(1))
                i += m.end()
                continue
        i += 1
    return top, groups


def test_text_keys_are_read_from_the_object():
    top, groups = text_keys()
    assert top[:3] == ["app", "dash", "offline"] and top[-1] == "nav"
    assert groups["nav"] == ["today", "holdings", "candidates", "ideas", "scorecard", "settings", "help"]
    assert "section" in groups["today"] and "joiner" in groups["today"] and "weekdays" not in groups


def test_every_fixed_string_is_used():
    top, groups = text_keys()
    sources = {f: code(f) for f in (WEB / "js").rglob("*.js") if f.name != "text.js"}
    unused = []
    for key in top:
        if not any(re.search(r"\bT\." + key + r"\b", s) for s in sources.values()):
            unused.append(key)
    for group, keys in groups.items():
        names = {f: [r"\bT\." + group]                # per file: the group itself and the aliases bound to it there
                 + [r"\b" + a + r"\b" for a in re.findall(r"\b(?:const|let)\s+(\w+)\s*=\s*T\." + group + r"\s*;", s)]
                 for f, s in sources.items()}
        if any(re.search(n + r"\s*\[", sources[f]) for f in sources for n in names[f]):
            continue                                   # T.issue[status]: every key of the group may be read
        for key in keys:
            if not any(re.search(n + r"\s*\.\s*" + key + r"\b", sources[f]) for f in sources for n in names[f]):
                unused.append(f"{group}.{key}")
    assert unused == [], f"text.js keys no script uses: {unused}"


# ---- the explanations live on the Help page only

# Every explanatory sentence (the caveats and the differences from the back-test): the 說明 page shows them, and no
# working page does. (group, key) of text.js; group None is a top-level key.
EXPLAIN = [
    (None, "ideaNotInBacktest"),
    ("holdings", "coreNone"), ("holdings", "exitHoldout"), ("holdings", "exitOtc"), ("holdings", "exitCost"),
    ("holdings", "exitTested"), ("holdings", "exitBacktest"), ("holdings", "exitProceeds"),
    ("holdings", "noticesUntested"), ("holdings", "crowdNotSell"), ("holdings", "crowdFigures"),
    ("holdings", "crowdReference"),
    ("today", "shockHistory"), ("today", "shockSide"), ("today", "sentenceEnd"), ("today", "falseStart"),
    ("today", "limitUpEvidence"),
    ("candidates", "revenueNote"), ("candidates", "revenueNoteBare"),
    ("scorecard", "sourcesNote"), ("scorecard", "buysNote"),
    ("settings", "shakenOut"), ("settings", "trendLevel"), ("settings", "trendTrade"), ("settings", "trendTradeEnd"),
    ("settings", "rebuyLevel"), ("settings", "rebuyChosen"), ("settings", "rebuyFigures"), ("settings", "differences"),
    ("help", "appUpdate"),
]
HELP_FILES = ("js/model/help.js", "js/pages/help.js")


def explain_reads(src: str) -> list[str]:
    """The EXPLAIN keys a script reads: through T.<group>.<key>, T.<key>, or a const bound to T.<group> in it."""
    found = []
    for group, key in EXPLAIN:
        if group is None:
            names = [r"\bT"]
        else:
            names = [r"\bT\s*\.\s*" + group] + [r"\b" + a for a in re.findall(r"\b(?:const|let)\s+(\w+)\s*=\s*T\." + group + r"\s*;", src)]
        if any(re.search(n + r"\s*\.\s*" + key + r"\b", src) for n in names):
            found.append(key if group is None else f"{group}.{key}")
    return found


def test_the_explanation_check_catches_a_caveat_on_a_working_page():
    assert explain_reads('const H = T.holdings;\nfacts.push(H.coreNone);') == ["holdings.coreNone"]
    assert explain_reads('lines.push(T.today.falseStart(a, b));') == ["today.falseStart"]
    assert explain_reads('facts: [["", T.ideaNotInBacktest]]') == ["ideaNotInBacktest"]
    assert explain_reads('const H = T.holdings;\nH.fact.exit; T.today.shockOn(day); T.settings.differencesX') == []


def test_the_explanations_are_read_by_the_help_page_and_no_other():
    every = {f.relative_to(WEB).as_posix(): code(f) for f in (WEB / "js").rglob("*.js") if f.name != "text.js"}
    elsewhere = {path: reads for path, src in every.items() if path not in HELP_FILES and (reads := explain_reads(src))}
    assert elsewhere == {}, f"explanations on a working page: {elsewhere}"
    on_help = set().union(*(explain_reads(every[p]) for p in HELP_FILES))
    missing = [k if g is None else f"{g}.{k}" for g, k in EXPLAIN if (k if g is None else f"{g}.{k}") not in on_help]
    assert missing == [], f"explanations the Help page does not show: {missing}"
