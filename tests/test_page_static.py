"""Static checks on the page files (TESTING section 3, T20): no markup injection, no inline code
under the `default-src 'self'` policy, no third-party requests, required copy present."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
EVAL = Path(__file__).resolve().parent.parent / "eval_out" / "eval-names-2026-11-29.txt"
CSS = (STATIC / "style.css").read_text(encoding="utf-8")


def test_script_never_writes_markup() -> None:
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert banned not in JS


def test_no_inline_script_style_or_handlers() -> None:
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", HTML)
    assert "<style" not in HTML
    assert not re.search(r"\sstyle\s*=", HTML)
    assert not re.search(r"\son[a-z]+\s*=", HTML)


def test_no_third_party_requests() -> None:
    for text in (HTML, CSS, JS):
        for host in re.findall(r"https?://([A-Za-z0-9.-]+)", text):
            assert host in {"www.w3.org", "github.com"}, host
    assert "localStorage" not in JS and "document.cookie" not in JS


def test_required_copy_present() -> None:
    for phrase in (
        "Not directed at children.",
        "No cookies, no analytics",
        "To check it, the site name (never the full link) is sent to rdap.org, URLhaus and "
        "Cloudflare.",
        "GitHub Issues",
        "Do not paste sign-in, password-reset or unsubscribe links",
    ):
        assert phrase in HTML


def test_page_never_says_safe() -> None:
    for text in (HTML, JS):
        assert not re.search(r"\bsafe\b", text, re.IGNORECASE)


def _works_rows() -> dict[str, tuple[str, str]]:
    section = HTML.split('class="works"', 1)[1].split("</section>", 1)[0]
    rows = re.findall(
        r'<tr><td>([^<]+)</td><td class="res"[^>]*>([^<]+)</td>'
        r'<td class="when">([^<]+)</td></tr>',
        section,
    )
    return {name: (res, when) for name, res, when in rows}


def test_works_section_has_no_script_or_third_party() -> None:
    section = HTML.split('class="works"', 1)[1].split("</section>", 1)[0]
    assert "<script" not in section
    assert not re.search(r"https?://", section)


@pytest.mark.skipif(not EVAL.exists(), reason="local eval_out file missing")
def test_works_numbers_match_eval_file() -> None:
    text = EVAL.read_text(encoding="utf-8")
    made = re.search(r"^all\s+(\d+)\s+(\d+)\s+([\d.]+)%", text, re.M)
    # ADR-022: ranks 1-10,000 are the skip list, so the held-out band is the false-alarm figure
    held_out = re.search(r"^ranks 10,001-20,000: \d+ names, \d+ flagged \(([\d.]+)%\)", text, re.M)
    assert made and held_out
    total, caught, rate = made.groups()
    rows = _works_rows()
    res, when = rows["Lookalikes caught"]
    assert f"{int(caught):,} of {int(total):,}" in res and f"{rate}%" in res
    assert when == "29 November 2026"
    res, when = rows["False alarms on well-known sites"]
    assert f"{held_out.group(1)}%" in res and "10,001-20,000" in res
    assert "1-5,000" not in res
    assert when == "29 November 2026"


def test_speed_row_stays_pending() -> None:
    assert 'data-pending="T26">measured Nov 23' in HTML


def test_destination_line_rendered_from_api() -> None:
    assert "data.destination" in JS
    assert '"Ends at"' in JS
    assert (
        'el("code", null, ' in JS.split("function destinationLine", 1)[1].split("function ", 1)[0]
    )
    assert ".dest-label" in CSS and ".dest-line" in CSS


def test_screen_line_is_plain_text_under_the_destination() -> None:
    where = JS.split("function whereItGoes", 1)[1].split("function ", 1)[0]
    assert 'el("p", "dest-line", data.destination.screen)' in where
    assert 'typeof data.destination.screen === "string"' in where


_DOM_STUB = """
class Node { constructor(tag, text) { this.tag = tag; this.kids = []; this._t = text ?? ""; }
  append(...n) { this.kids.push(...n); }
  set textContent(v) { this.kids = [new Node("#text", String(v))]; }
  get textContent() {
    return this.tag === "#text" ? this._t : this.kids.map(k => k.textContent).join("");
  } }
const document = { createElement: t => new Node(t), createTextNode: t => new Node("#text", t) };
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize(
    ("dest", "parts"),
    [
        (
            {"sentence": "Ends on abc.pages.dev, a free hosting site.", "mono": "abc.pages.dev"},
            [["#text", "Ends on "], ["code", "abc.pages.dev"], ["#text", ", a free hosting site."]],
        ),
        ({"sentence": "Not followed.", "mono": None}, [["#text", "Not followed."]]),
        ({"sentence": "Ends at a.com.", "mono": "b.com"}, [["#text", "Ends at a.com."]]),
        (
            {"sentence": "<b>x</b>", "mono": "<b>"},
            [["#text", ""], ["code", "<b>"], ["#text", "x</b>"]],
        ),
    ],
)
def test_destination_line_runs_and_builds_text_nodes_only(dest: dict, parts: list) -> None:
    def body(name: str) -> str:
        return "function " + JS.split(f"function {name}(", 1)[1].split("\n  }\n", 1)[0] + "\n}"

    script = (
        _DOM_STUB
        + body("el").replace("function ", "function el(", 1).replace("el(el(", "el(", 1)
        + "\n"
        + body("destinationLine").replace("function ", "function destinationLine(", 1)
        + "\nconst line = destinationLine("
        + json.dumps(dest)
        + ");\nconsole.log(JSON.stringify([line.tag, line.kids.map(k => [k.tag, k.textContent])]));"
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == ["p", parts]


def test_desktop_check_list_fits_two_columns() -> None:
    # 16 checks in 7 fixed rows spilled into a squeezed third column (seen in a screenshot)
    from app.check.service import LABELS

    rows = re.search(r"\.checks \{[^}]*grid-template-rows: repeat\((\d+), auto\)", CSS)
    assert rows and int(rows.group(1)) * 2 >= len(LABELS)
