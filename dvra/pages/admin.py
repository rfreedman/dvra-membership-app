"""Admin reference data and account CRUD."""

from __future__ import annotations

import sqlite3

from dvra import http as htt
from dvra import membership_year as myear
from dvra import view
from dvra.accounts import AccountRepository
from dvra.app_settings import AppSettingsRepository
from dvra.auth import ROLE_ADMIN, ROLE_MANAGER, ROLE_READONLY, Role
from dvra.context import RequestCtx
from dvra.new_ham import NEW_HAM_TYPE_NAME
from dvra.pages.common import admin_redirect, html_page, ref_write_error
from dvra.pages.login import require_admin
from dvra.reference_data import ReferenceDataRepository

# Display label for the account kind, used in error messages.
ROLE_LABELS: dict[str, str] = {
    ROLE_ADMIN: "administrator",
    ROLE_MANAGER: "manager",
    ROLE_READONLY: "read-only user",
}


def handle_admin_get(ctx: RequestCtx) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    error = str(ctx["query"].get("error") or "").strip() or None
    ref = ReferenceDataRepository(ctx["conn"])
    accounts = AccountRepository(ctx["conn"])
    settings = AppSettingsRepository(ctx["conn"])
    current_year = settings.get_current_membership_year()
    new_member_extension_start = settings.get_new_member_extension_start()
    new_ham_extension_start = settings.get_new_ham_extension_start()
    license_classes = ref.list_license_classes()
    for lc in license_classes:
        lc["referenced"] = ref.license_class_is_referenced(lc["id"])
    membership_types = ref.list_membership_types()
    for mt in membership_types:
        mt["protected"] = (mt.get("name") or "") == NEW_HAM_TYPE_NAME
        mt["referenced"] = ref.membership_type_is_referenced(mt["id"])
    inner = view.render(
        "admin.html",
        base=htt.app_base(),
        error=error,
        current_membership_year=current_year,
        new_member_extension_start=new_member_extension_start,
        new_ham_extension_start=new_ham_extension_start,
        membership_year_options=myear.option_years_from_db(ctx["conn"], current_year),
        license_classes=license_classes,
        membership_types=membership_types,
        admin_users=accounts.list_by_role(ROLE_ADMIN),
        managers=accounts.list_by_role(ROLE_MANAGER),
        readonly_users=accounts.list_by_role(ROLE_READONLY),
    )
    return html_page(inner, "Admin", ctx, active_nav="admin")


def handle_admin_membership_year(ctx: RequestCtx) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    year = myear.parse_year_input(ctx["form"].get("membership_year"))
    if year is None:
        return admin_redirect("Invalid membership year.")
    AppSettingsRepository(ctx["conn"]).set_current_membership_year(year)
    return admin_redirect()


def handle_admin_join_extension(ctx: RequestCtx) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    settings = AppSettingsRepository(ctx["conn"])
    general = str(ctx["form"].get("new_member_extension_start") or "").strip()
    nh = str(ctx["form"].get("new_ham_extension_start") or "").strip()
    try:
        settings.set_new_member_extension_start(general)
        settings.set_new_ham_extension_start(nh)
    except ValueError as e:
        return admin_redirect(str(e))
    return admin_redirect()


def handle_license_create(ctx: RequestCtx) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    name = str(ctx["form"].get("name") or "").strip()
    if name == "":
        return admin_redirect("Name is required.")
    try:
        ReferenceDataRepository(ctx["conn"]).create_license_class(name)
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def handle_license_update(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    name = str(ctx["form"].get("name") or "").strip()
    if id_ <= 0 or name == "":
        return admin_redirect("Invalid license class.")
    try:
        ReferenceDataRepository(ctx["conn"]).update_license_class(id_, name)
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def handle_license_delete(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    if id_ <= 0:
        return admin_redirect("Invalid license class.")
    try:
        ReferenceDataRepository(ctx["conn"]).delete_license_class_or_fail(id_)
    except RuntimeError as e:
        return admin_redirect(str(e))
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def handle_license_hide(ctx: RequestCtx, id_: int) -> htt.Response:
    return _set_license_hidden(ctx, id_, True)


def handle_license_unhide(ctx: RequestCtx, id_: int) -> htt.Response:
    return _set_license_hidden(ctx, id_, False)


def _set_license_hidden(ctx: RequestCtx, id_: int, hidden: bool) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    if id_ <= 0:
        return admin_redirect("Invalid license class.")
    ReferenceDataRepository(ctx["conn"]).set_license_class_hidden(id_, hidden)
    return admin_redirect()


def handle_mt_create(ctx: RequestCtx) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    name = str(ctx["form"].get("name") or "").strip()
    if name == "":
        return admin_redirect("Name is required.")
    try:
        ReferenceDataRepository(ctx["conn"]).create_membership_type(name)
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def handle_mt_update(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    name = str(ctx["form"].get("name") or "").strip()
    if id_ <= 0 or name == "":
        return admin_redirect("Invalid membership type.")
    try:
        ReferenceDataRepository(ctx["conn"]).update_membership_type(id_, name)
    except RuntimeError as e:
        return admin_redirect(str(e))
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def handle_mt_delete(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    if id_ <= 0:
        return admin_redirect("Invalid membership type.")
    try:
        ReferenceDataRepository(ctx["conn"]).delete_membership_type_or_fail(id_)
    except RuntimeError as e:
        return admin_redirect(str(e))
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def handle_mt_hide(ctx: RequestCtx, id_: int) -> htt.Response:
    return _set_mt_hidden(ctx, id_, True)


def handle_mt_unhide(ctx: RequestCtx, id_: int) -> htt.Response:
    return _set_mt_hidden(ctx, id_, False)


def _set_mt_hidden(ctx: RequestCtx, id_: int, hidden: bool) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    if id_ <= 0:
        return admin_redirect("Invalid membership type.")
    ReferenceDataRepository(ctx["conn"]).set_membership_type_hidden(id_, hidden)
    return admin_redirect()


def handle_user_create(ctx: RequestCtx, role: Role) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    label = ROLE_LABELS[role]
    username = str(ctx["form"].get("username") or "").strip()
    password = str(ctx["form"].get("password") or "")
    display_raw = str(ctx["form"].get("display_name") or "").strip()
    display_name = display_raw or None
    if username == "" or password.strip() == "":
        return admin_redirect("Username and password are required.")
    try:
        AccountRepository(ctx["conn"]).create(username, password, display_name, role)
    except sqlite3.IntegrityError:
        return admin_redirect("That username is already in use.")
    except ValueError:
        return admin_redirect(f"Invalid {label} role.")
    return admin_redirect()


def handle_user_password(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    label = _account_label(ctx, id_)
    password = str(ctx["form"].get("password") or "")
    if id_ <= 0 or password.strip() == "" or label is None:
        return admin_redirect("Invalid account or password.")
    AccountRepository(ctx["conn"]).update_password(id_, password)
    return admin_redirect()


def handle_user_profile(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    display_raw = str(ctx["form"].get("display_name") or "").strip()
    if id_ <= 0 or _account_label(ctx, id_) is None:
        return admin_redirect("Invalid account.")
    AccountRepository(ctx["conn"]).update_display_name(id_, display_raw or None)
    return admin_redirect()


def handle_user_delete(ctx: RequestCtx, id_: int) -> htt.Response:
    denied = require_admin(ctx)
    if denied is not None:
        return denied
    if id_ <= 0 or _account_label(ctx, id_) is None:
        return admin_redirect("Invalid account.")
    try:
        AccountRepository(ctx["conn"]).delete_or_fail(id_)
    except RuntimeError as e:
        return admin_redirect(str(e))
    except sqlite3.IntegrityError as e:
        return admin_redirect(ref_write_error(e) or str(e))
    return admin_redirect()


def _account_label(ctx: RequestCtx, id_: int) -> str | None:
    role = AccountRepository(ctx["conn"]).get_role(id_)
    if role is None:
        return None
    return ROLE_LABELS.get(role)