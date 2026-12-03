"""Change-own-password page (all roles; no current password required)."""

from __future__ import annotations

from dvra import http as htt
from dvra import view
from dvra.accounts import AccountRepository
from dvra.context import RequestCtx
from dvra.pages.common import html_page
from dvra.pages.login import require_login


def handle_change_password_get(ctx: RequestCtx) -> htt.Response:
    denied = require_login(ctx)
    if denied is not None:
        return denied
    return _render(ctx, error=None, success=False)


def handle_change_password_post(ctx: RequestCtx) -> htt.Response:
    denied = require_login(ctx)
    if denied is not None:
        return denied
    form = ctx["form"]
    password = str(form.get("new_password") or "")
    confirm = str(form.get("confirm_password") or "")
    if password.strip() == "":
        return _render(ctx, error="Enter a new password.", success=False, status=400)
    if password != confirm:
        return _render(ctx, error="The two passwords do not match.", success=False, status=400)
    AccountRepository(ctx["conn"]).update_password(int(ctx["session"]["user_id"]), password)
    return _render(ctx, error=None, success=True)


def _render(ctx: RequestCtx, *, error: str | None, success: bool, status: int = 200) -> htt.Response:
    inner = view.render(
        "change_password.html",
        base=htt.app_base(),
        error=error,
        success=success,
    )
    return html_page(inner, "Change password", ctx, status=status)