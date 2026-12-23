"""Shared Playwright helpers for OpenEMR's nested iframe and native dialog lifecycle."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator

from playwright.sync_api import Frame, Page


class BasePage:
    """Thin base class providing iframe navigation waits and safe dialog handling."""

    def __init__(self, page: Page):
        self.page = page

    def wait_for_frame_navigation(
        self, url_substring: str, trigger: Callable[[], None]
    ) -> Frame:
        """Execute trigger and wait for a frame to navigate to a URL containing url_substring."""
        with self.page.expect_event(
            "framenavigated", predicate=lambda frame: url_substring in frame.url
        ) as nav:
            trigger()
        frame = nav.value
        frame.wait_for_load_state("load")
        return frame

    @contextmanager
    def accept_dialogs(self) -> Iterator[None]:
        """Auto-accept native browser dialogs within the block and always detach the listener."""

        def _accept(dialog) -> None:
            dialog.accept()

        self.page.on("dialog", _accept)
        try:
            yield
        finally:
            self.page.remove_listener("dialog", _accept)
