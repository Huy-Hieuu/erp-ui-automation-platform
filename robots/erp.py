"""ERP client: navigation, login, form submission and outcome classification on top of a Page.

Every public method either succeeds or raises one of `robots.errors`, so flows never have to
inspect pages themselves.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from core.logging import redact_text
from robots import screens
from robots.errors import ErpBusy, ErpTimeout, ErpValidationError, LoginFailed, SessionExpired

log = logging.getLogger("robots.erp")


@dataclass(frozen=True)
class ErpRecord:
    erp_id: int
    fields: dict[str, str]
    shareholders: list[dict[str, str]]

    @property
    def erp_number(self) -> str:
        return self.fields[screens.REGISTRATION_NO]


@dataclass(frozen=True)
class SearchMatch:
    erp_id: int
    erp_number: str


class ErpClient:
    def __init__(
        self, page: Page, base_url: str, username: str, password: str, timeout_ms: int
    ) -> None:
        self.page = page
        self.base_url = base_url
        self._username = username
        self._password = password
        self.timeout_ms = timeout_ms
        self.relogins = 0

    # ---- session ----------------------------------------------------------------------------

    async def login(self) -> None:
        page = self.page
        if not await screens.is_login_page(page):
            await self._goto("/login")
        await screens.fill(page, screens.LOGIN_USER, self._username)
        await screens.fill(page, screens.LOGIN_PASSWORD, self._password)
        await self._click_and_wait(screens.LOGIN_BUTTON)
        if await screens.is_login_page(page):
            raise LoginFailed("ERP rejected the robot credentials")

    async def open(self, path: str) -> None:
        """Navigate, transparently re-logging in once if the session has expired."""
        await self._goto(path)
        if await screens.is_login_page(self.page):
            self.relogins += 1
            log.info("session expired, signing in again", extra={"path": path})
            await self.login()
            if await screens.is_login_page(self.page) or not self.page.url.split("?")[0].endswith(
                path.split("?")[0]
            ):
                await self._goto(path)
        await self._raise_for_error_page()

    async def _goto(self, path: str) -> None:
        try:
            await self.page.goto(
                self.base_url + path, wait_until="domcontentloaded", timeout=self.timeout_ms
            )
        except PlaywrightTimeout as exc:
            raise ErpTimeout(f"timeout opening {path}") from exc

    async def _click_and_wait(self, button: str) -> None:
        try:
            async with self.page.expect_navigation(
                wait_until="domcontentloaded", timeout=self.timeout_ms
            ):
                await screens.button(self.page, button).click(timeout=self.timeout_ms)
        except PlaywrightTimeout as exc:
            raise ErpTimeout(f"no response after '{button}'") from exc

    async def _raise_for_error_page(self) -> None:
        if title := await screens.error_title(self.page):
            raise ErpBusy(f"{title}: {await screens.error_message(self.page)}")

    async def submit(self, path: str, values: Mapping[str, str], button: str) -> None:
        """Open a form, fill it by label, press the button, and classify what came back.

        Raises ErpTimeout / SessionExpired when the outcome is unknown (the write may or may not
        have happened), ErpBusy when nothing was written, ErpValidationError when the data was
        rejected.
        """
        await self.open(path)
        for label, value in values.items():
            await screens.fill(self.page, label, value)
        await self._click_and_wait(button)
        if await screens.is_login_page(self.page):
            raise SessionExpired(f"session lost while submitting {path}")
        await self._raise_for_error_page()
        if errors := await screens.validation_errors(self.page):
            raise ErpValidationError(errors)

    # ---- screens ------------------------------------------------------------------------------

    async def find_by_reference(self, reference: str) -> list[SearchMatch]:
        await self.open("/registrations")
        await screens.fill(self.page, screens.SEARCH_REFERENCE, reference)
        await self._click_and_wait(screens.SEARCH_BUTTON)
        if await screens.is_login_page(self.page):
            raise SessionExpired("session lost while searching")
        await self._raise_for_error_page()
        matches = []
        for row in await screens.read_grid(self.page, screens.SEARCH_RESULTS):
            if row.cells.get("External Ref.") == reference and row.link:
                erp_id = screens.record_id_from_url(row.link)
                if erp_id is not None:
                    matches.append(SearchMatch(erp_id, row.cells["Registration No."]))
        return matches

    async def create_registration(self, values: Mapping[str, str]) -> int:
        await self.submit("/registrations/new", values, screens.SAVE_BUTTON)
        erp_id = screens.record_id_from_url(self.page.url)
        if erp_id is None:
            raise ErpBusy(f"unexpected page after save: {self.page.url}")
        return erp_id

    async def update_registration(self, erp_id: int, values: Mapping[str, str]) -> None:
        await self.submit(f"/registrations/{erp_id}/edit", values, screens.SAVE_BUTTON)

    async def add_shareholder(self, erp_id: int, values: Mapping[str, str]) -> None:
        await self.submit(
            f"/registrations/{erp_id}/shareholders/new", values, screens.ADD_SHAREHOLDER_BUTTON
        )

    async def set_status(self, erp_id: int, status: str, remarks: str) -> None:
        await self.submit(
            f"/registrations/{erp_id}/status",
            {screens.NEW_STATUS: status, screens.REMARKS: remarks},
            screens.UPDATE_STATUS_BUTTON,
        )

    async def read_registration(self, erp_id: int) -> ErpRecord:
        await self.open(f"/registrations/{erp_id}")
        fields = await screens.read_detail(self.page)
        shareholders = [
            row.cells for row in await screens.read_grid(self.page, screens.SHAREHOLDERS_TABLE)
        ]
        return ErpRecord(erp_id, fields, shareholders)

    def _pii_mask(self) -> Locator:
        return self.page.locator(screens.PII_SELECTOR)

    async def screenshot(self, path: str) -> None:
        """Full-page screenshot with every data-bearing element masked (no PII leaves the browser)."""
        try:
            await self.page.screenshot(
                path=path,
                full_page=True,
                mask=[self._pii_mask()],
                mask_color="#334155",
                timeout=5000,
            )
        except PlaywrightError as exc:
            log.warning("screenshot failed: %s", type(exc).__name__)

    async def frame(self) -> bytes | None:
        """Viewport JPEG for the live operations view, masked like failure screenshots."""
        try:
            return await self.page.screenshot(
                type="jpeg",
                quality=72,
                mask=[self._pii_mask()],
                mask_color="#a9b8cc",
                timeout=3000,
            )
        except PlaywrightError as exc:
            log.debug("frame capture failed: %s", type(exc).__name__)
            return None

    @staticmethod
    def describe(exc: BaseException) -> str:
        """One-line, PII-free description of an error for logs and job records."""
        if isinstance(exc, ErpValidationError):
            return "ERP validation: " + "; ".join(exc.messages)
        first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
        return redact_text(f"{type(exc).__name__}: {first_line}")[:500]
