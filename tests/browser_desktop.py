"""Real Chromium proof of the existing command deck and local planner.

Run with `python -m pip install -r tests/requirements-browser.txt`,
`python -m playwright install chromium`, then `python tests/browser_desktop.py`.
No live provider, spending or publication is involved.
"""

from __future__ import annotations

import json
import sys
import threading
import traceback
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from supersub_agency.desktop.server import DesktopHandler  # noqa: E402


def main() -> None:
    output = ROOT / "artifacts" / "desktop-browser"
    output.mkdir(parents=True, exist_ok=True)
    report = {"cases": [], "ok": False}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), DesktopHandler)
    httpd.quiet = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=[
                "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            ])
            try:
                cases = [
                    ("desktop-keyboard", 1440, 900, False, False, False),
                    ("phone-touch", 390, 844, True, False, False),
                    ("narrow-phone", 320, 740, True, False, False),
                    ("reduced-motion", 390, 844, True, True, False),
                    ("graphics-unavailable", 390, 844, True, True, True),
                ]
                for name, width, height, touch, reduced, graphics_unavailable in cases:
                    context = browser.new_context(
                        viewport={"width": width, "height": height},
                        has_touch=touch, is_mobile=touch,
                        reduced_motion="reduce" if reduced else "no-preference",
                    )
                    # Fonts are optional; application scripts, models and API
                    # remain on the actual local server for this proof.
                    context.route("https://fonts.googleapis.com/**", lambda route: route.abort())
                    context.route("https://fonts.gstatic.com/**", lambda route: route.abort())
                    if graphics_unavailable:
                        context.route("**/static/vendor/three.module.min.js", lambda route: route.abort())
                    context.add_init_script("""(() => {
                      window.__deckProof = { frames: 0, contexts: new Set() };
                      const getContext = HTMLCanvasElement.prototype.getContext;
                      HTMLCanvasElement.prototype.getContext = function(kind, ...args) {
                        const result = getContext.call(this, kind, ...args);
                        if (/^webgl/.test(kind) && result) window.__deckProof.contexts.add(result);
                        return result;
                      };
                      const raf = window.requestAnimationFrame.bind(window);
                      window.requestAnimationFrame = callback => raf(time => {
                        window.__deckProof.frames++;
                        callback(time);
                      });
                    })();""")
                    page = context.new_page()
                    page.set_default_timeout(15_000)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    result = {"name": name, "viewport": [width, height], "ok": False}
                    report["cases"].append(result)
                    try:
                        page.goto(base, wait_until="domcontentloaded")
                        expect(page.locator("#status-text")).to_contain_text("local adapter stubs")
                        expect(page.locator("#hyperspace")).to_have_attribute(
                            "data-state", "unavailable" if graphics_unavailable else "ready")
                        expect(page.locator("#panel-mission")).to_be_visible()
                        expect(page.locator("#panel-capabilities")).to_be_hidden()
                        expect(page.locator("#panel-response")).to_be_hidden()

                        def activate(label):
                            button = page.get_by_role("button", name=label, exact=True)
                            if touch:
                                button.tap()
                            else:
                                button.focus()
                                page.keyboard.press("Enter")

                        activate("Lanes")
                        expect(page.locator("#capabilities-heading")).to_be_focused()
                        expect(page.locator("#panel-mission")).to_be_hidden()
                        assert page.locator("#lane-grid .lane-card").count() >= 5
                        activate("Core")
                        expect(page.locator("#mission-heading")).to_be_focused()
                        expect(page.locator("#panel-capabilities")).to_be_hidden()
                        page.get_by_label("Your mission").fill("research stocks and simulate a plan")
                        page.get_by_label("Budget cap (USD)").fill("-1")
                        activate("Launch mission")
                        expect(page.locator("#status-text")).to_contain_text("finite, nonnegative")
                        expect(page.locator("#panel-mission")).to_be_visible()
                        page.get_by_label("Budget cap (USD)").fill("12.50")
                        if touch:
                            activate("Finance sim")
                        else:
                            page.get_by_label("Your mission").focus()
                            page.keyboard.press("Control+Enter")
                        expect(page.locator("#hero-intent")).to_have_text("finance")
                        expect(page.locator("#panel-response")).to_be_visible()
                        expect(page.locator("#response-heading")).to_be_focused()
                        expect(page.locator("#status-text")).to_contain_text("Plan ready")
                        assert page.locator("#tool-stream .tool-card").count() > 0
                        assert page.locator("#gates-list li").count() > 0
                        assert page.locator("#gates-fold").evaluate("element => element.open")
                        activate("Mission")
                        activate("Omni media")
                        expect(page.locator("#hero-intent")).to_have_text("media")
                        expect(page.locator("#panel-response")).to_be_visible()
                        assert page.locator("#tool-stream .tool-card").count() > 0
                        expect(page.locator("#status-text")).to_contain_text("Plan ready")

                        result["layout"] = page.evaluate("""() => ({
                          pageWidth: document.documentElement.scrollWidth,
                          panelWidth: document.querySelector('#panel-response').clientWidth,
                          panelScrollWidth: document.querySelector('#panel-response').scrollWidth,
                          workspaceHeight: document.querySelector('.workspace').clientHeight,
                          dock: [...document.querySelectorAll('.dock button')].map(button => {
                            const r = button.getBoundingClientRect();
                            return { x: r.x, y: r.y, width: r.width, height: r.height };
                          }),
                          contexts: window.__deckProof.contexts.size,
                          frames: window.__deckProof.frames,
                          animation: getComputedStyle(document.querySelector('.brand-glyph')).animationName,
                          particles: document.querySelector('#hyperspace').dataset.particles,
                        })""")
                        layout = result["layout"]
                        assert layout["pageWidth"] <= width, layout
                        assert layout["panelScrollWidth"] <= layout["panelWidth"] + 1, layout
                        assert layout["workspaceHeight"] >= 120, layout
                        for rect in layout["dock"]:
                            assert 0 <= rect["x"] and rect["x"] + rect["width"] <= width + 1, rect
                            assert 0 <= rect["y"] and rect["y"] + rect["height"] <= height + 1, rect
                            if touch:
                                assert rect["width"] >= 44 and rect["height"] >= 44, rect
                        assert layout["contexts"] == (0 if graphics_unavailable else 1), layout
                        if reduced:
                            assert layout["frames"] == 0, layout
                            assert layout["animation"] == "none", layout
                        else:
                            assert layout["frames"] > 0, layout
                        if not graphics_unavailable:
                            assert layout["particles"] == ("1200" if width <= 900 else "4200"), layout
                        assert not errors, errors
                        page.screenshot(path=str(output / f"{name}.png"))
                        result["ok"] = True
                    except Exception as error:
                        result["error"] = str(error)
                        result["traceback"] = traceback.format_exc()
                        # Capture while the live page/context still exists.
                        try:
                            result["diagnostics"] = page.evaluate("""() => ({
                              status: document.querySelector('#status-text')?.textContent,
                              graphics: document.querySelector('#hyperspace')?.dataset.state,
                              panels: [...document.querySelectorAll('.panel')].map(panel => ({
                                id: panel.id, hidden: panel.hidden,
                                display: getComputedStyle(panel).display,
                                rect: panel.getBoundingClientRect().toJSON(),
                              })),
                            })""")
                            page.screenshot(path=str(output / f"{name}-failure.png"))
                            (output / f"{name}-failure.html").write_text(page.content(), encoding="utf-8")
                        except Exception as diagnostic_error:
                            result["diagnosticError"] = str(diagnostic_error)
                        raise
                    finally:
                        result["pageErrors"] = errors
                        context.close()
                        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                report["ok"] = True
            finally:
                browser.close()
    except Exception as error:
        report["error"] = str(error)
        report["traceback"] = traceback.format_exc()
        raise
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
