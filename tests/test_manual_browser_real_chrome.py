"""Real-Chrome manual capture must record in Chrome's own first tab.

Closing that tab and opening a new one fails on Windows: closing a window's last
tab shuts the window, and Chrome then refuses Target.createTarget ("Failed to
open a new tab"). If real Chrome cannot start at all, capture falls back to
Playwright's Chromium instead of ending the run.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("playwright")  # ships in the [manual] extra only

from reverse_api.browser import ManualBrowser  # noqa: E402


def _browser(tmp_path):
    browser = ManualBrowser(run_id="testrun", prompt="grab jobs", output_dir=str(tmp_path))
    browser._playwright = MagicMock()
    return browser


class TestOpenRealChromePage:
    def test_reuses_first_tab_and_never_opens_a_new_one(self, tmp_path):
        browser = _browser(tmp_path)
        first, extra = MagicMock(name="first"), MagicMock(name="extra")
        context = browser._playwright.chromium.launch_persistent_context.return_value
        context.pages = [first, extra]

        page = browser._open_real_chrome_page(tmp_path)

        assert page is first
        first.close.assert_not_called()
        extra.close.assert_called_once()
        context.new_page.assert_not_called()
        assert browser._using_persistent is True

    def test_opens_a_tab_when_chrome_starts_without_one(self, tmp_path):
        browser = _browser(tmp_path)
        context = browser._playwright.chromium.launch_persistent_context.return_value
        context.pages = []

        page = browser._open_real_chrome_page(tmp_path)

        assert page is context.new_page.return_value


class TestRealChromeFallback:
    def test_falls_back_to_stealth_chromium_when_chrome_fails(self, tmp_path):
        browser = _browser(tmp_path)
        context = browser._playwright.chromium.launch_persistent_context.return_value
        context.pages = []
        context.new_page.side_effect = RuntimeError("BrowserContext.new_page: Protocol error (Target.createTarget): Failed to open a new tab")

        with (
            patch("reverse_api.browser.get_chrome_profile_dir", return_value=tmp_path),
            patch.object(browser, "_start_with_stealth_chromium", return_value=Path("fallback.har")) as stealth,
        ):
            result = browser._start_with_real_chrome("https://example.com")

        assert result == Path("fallback.har")
        stealth.assert_called_once_with("https://example.com")
        context.close.assert_called_once()
        assert browser._context is None
        assert browser._using_persistent is False

    def test_navigation_errors_are_not_swallowed_by_the_fallback(self, tmp_path):
        browser = _browser(tmp_path)
        context = browser._playwright.chromium.launch_persistent_context.return_value
        page = MagicMock()
        context.pages = [page]
        page.goto.side_effect = RuntimeError("bad URL")

        with (
            patch("reverse_api.browser.get_chrome_profile_dir", return_value=tmp_path),
            patch.object(browser, "_start_with_stealth_chromium") as stealth,
        ):
            with pytest.raises(RuntimeError, match="bad URL"):
                browser._start_with_real_chrome("https://example.com")

        stealth.assert_not_called()
