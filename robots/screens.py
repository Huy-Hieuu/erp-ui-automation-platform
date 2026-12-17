"""The selector layer: the ONLY module that knows how ERP screens are built.

Rules that keep robots alive when the ERP changes its markup:
- Find inputs by their visible label and buttons by their accessible role + name.
  Never by id (regenerated on every render) or by position.
- Read data tables by header text, not column index.
- When the ERP renames a label, this file is the single place to change.
"""

import re
from dataclasses import dataclass

from playwright.async_api import Locator, Page

# Visible labels, exactly as the ERP renders them.
LOGIN_USER = "User ID"
LOGIN_PASSWORD = "Password"
LOGIN_BUTTON = "Sign In"

SEARCH_REFERENCE = "External Reference"
SEARCH_BUTTON = "Search"
SEARCH_RESULTS = "Search Results"

COMPANY_NAME_EN = "Company Name (English)"
COMPANY_NAME_AR = "Company Name (Arabic)"
LEGAL_FORM = "Legal Form"
ACTIVITY_CODES = "Activity Codes"
SHARE_CAPITAL = "Share Capital"
EXTERNAL_REFERENCE = "External Reference"
REGISTRATION_NO = "Registration No."
STATUS = "Status"
REMARKS = "Remarks"
SAVE_BUTTON = "Save"

DETAILS_TABLE = "Registration Details"
SHAREHOLDERS_TABLE = "Shareholders"
SH_FULL_NAME = "Full Name"
SH_NATIONALITY = "Nationality"
SH_PASSPORT = "Passport No."
SH_DOB = "Date of Birth"
SH_SHARE = "Share (%)"
ADD_SHAREHOLDER_BUTTON = "Add"

NEW_STATUS = "New Status"
UPDATE_STATUS_BUTTON = "Update Status"

# What a screenshot must hide: every form control and every cell of a data table. Field labels,
# menus and page titles stay visible, so a masked frame still shows where the robot is.
PII_SELECTOR = "input:not([type=submit]):not([type=hidden]), textarea, select, table[aria-label] td"

# Error pages are recognised by their title, not their HTTP status (proxies rewrite those).
TRANSIENT_ERROR_TITLES = ("System Error", "Page Expired")

_REG_URL = re.compile(r"/registrations/(\d+)")


@dataclass(frozen=True)
class GridRow:
    cells: dict[str, str]
    link: str | None


def field(page: Page, label: str) -> Locator:
    return page.get_by_label(label, exact=True)


def button(page: Page, name: str) -> Locator:
    return page.get_by_role("button", name=name, exact=True)


async def fill(page: Page, label: str, value: str) -> None:
    target = field(page, label)
    if await target.evaluate("el => el.tagName") == "SELECT":
        await target.select_option(value)
    else:
        await target.fill(value)


async def is_login_page(page: Page) -> bool:
    return await field(page, LOGIN_PASSWORD).count() > 0


async def error_title(page: Page) -> str | None:
    title = await page.title()
    return next((t for t in TRANSIENT_ERROR_TITLES if title.startswith(t)), None)


async def error_message(page: Page) -> str:
    loc = page.locator(".error-message")
    return (await loc.inner_text()).strip() if await loc.count() else ""


async def validation_errors(page: Page) -> list[str]:
    alerts = page.get_by_role("alert")
    if not await alerts.count():
        return []
    items = await alerts.get_by_role("listitem").all_inner_texts()
    return [i.strip() for i in items] or [(await alerts.first.inner_text()).strip()]


async def read_detail(page: Page, table: str = DETAILS_TABLE) -> dict[str, str]:
    """Label -> displayed value for a two-column detail table."""
    rows = await page.get_by_role("table", name=table).evaluate(
        """t => [...t.rows].map(r => [r.querySelector('th')?.innerText.trim(), r.querySelector('td')?.innerText.trim()])"""
    )
    return {k: v or "" for k, v in rows if k}


async def read_grid(page: Page, table: str) -> list[GridRow]:
    """Rows of a data grid keyed by header text. Placeholder rows ('No records') are skipped."""
    headers, rows = await page.get_by_role("table", name=table).evaluate(
        """t => [
            [...t.tHead.rows[0].cells].map(c => c.innerText.trim()),
            [...t.tBodies[0].rows].filter(r => !r.querySelector('td.empty')).map(r => [
                [...r.cells].map(c => c.innerText.trim()),
                r.querySelector('a')?.getAttribute('href') ?? null,
            ]),
        ]"""
    )
    return [GridRow(dict(zip(headers, cells, strict=False)), link) for cells, link in rows]


def record_id_from_url(url: str) -> int | None:
    match = _REG_URL.search(url)
    return int(match.group(1)) if match else None
