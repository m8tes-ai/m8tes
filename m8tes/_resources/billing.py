"""Billing resource — subscriptions, usage controls, and prepaid token balance.

Lets developers self-meter spend: read current usage (including accrued overage),
fetch the public plan catalog, buy or manage a subscription, and toggle usage
overage with a monthly cap. For prepaid-billed accounts, also read the prepaid
token balance and add credit via a Stripe Checkout top-up.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from .._http import seg
from .._types import (
    Balance,
    Invoice,
    Plan,
    Receipt,
    SubscriptionCheckout,
    SyncPage,
    Usage,
    UsageBreakdown,
    UsageTimeseries,
)
from ._utils import _build_params, _resolve_agent_id

if TYPE_CHECKING:
    from .._http import HTTPClient


class Billing:
    """client.billing — subscriptions, usage, plans, and spend controls."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def usage(self) -> Usage:
        """Get current billing usage, run counts, costs, and overage state."""
        resp = self._http.request("GET", "/usage/")
        return Usage.from_dict(resp.json())

    def usage_timeseries(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        user_id: str | None = None,
        teammate_id: int | None = None,
        agent_id: int | None = None,
        surface: str | None = None,
        settled_meter: str | None = None,
        group_by: str | None = None,
    ) -> UsageTimeseries:
        """Daily token + USD usage buckets, zero-filled over the window (UTC days).

        Defaults to the last 30 days ending today. Dates are ISO strings
        (`"2026-07-01"`). Pass `user_id` to scope to one end-user, `agent_id`
        to scope to one agent. With `group_by="model"`, each bucket carries
        per-model slices in `.models` (history predating model attribution folds
        into "unknown"). Cost mirrors `usage().cost_used` semantics, so the
        series always reconciles with period totals.

        Pass `surface="api"` for work started with an API key or for an end user, or
        `surface="platform"` for work started from a sign-in. This filters on the surface a
        run was CREATED on, not the meter it settled on. Pass
        `settled_meter="wallet"` for runs that actually hit the prepaid ledger
        (what the API billing page charts). Omit either for every value of that
        axis, which is the default and the historical behaviour.
        """
        params = _build_params(
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
            teammate_id=_resolve_agent_id(teammate_id, agent_id),
            surface=surface,
            settled_meter=settled_meter,
            group_by=group_by,
        )
        resp = self._http.request("GET", "/usage/timeseries", params=params)
        return UsageTimeseries.from_dict(resp.json())

    def usage_breakdown(
        self,
        *,
        group_by: str,
        start_date: str | None = None,
        end_date: str | None = None,
        user_id: str | None = None,
        group_id: int | None = None,
        limit: int | None = None,
        tokens_by: str | None = None,
    ) -> UsageBreakdown:
        """Which teammate or task uses your plan, and how many of its runs delivered.

        `group_by` is `"teammate"` or `"task"`. Defaults to the last 7 UTC days ending
        today; the window may be at most 93 days. Dates are ISO strings (`"2026-11-06"`).
        Each group in `.groups` carries `runs`, `delivered_runs` (runs that completed),
        `share_of_use` (a fraction, 0 to 1, of the window's plan use) and
        `median_run_tokens`. A run belongs to the days it was created in and counts once
        however many times it finished or was revived. No dollar figure is returned.

        `total_tokens` re-counts the conversation on every model request, so it measures
        load on the model plan, not work done: compare groups by `share_of_use`.
        `.totals` covers the whole window, whatever groups came back, and is what
        `share_of_use` is read against. Pass `group_id` (a teammate or task id, matching
        `group_by`) to read one group; pass `user_id` to scope to one end-user. Groups
        come largest use first, at most `limit` (default 50, maximum 200); `.has_more`
        says whether more matched.

        `tokens_by` is `"run"` (the default) or `"day"`. With `"day"` each token counts on
        the day it was processed, as `usage_timeseries()` counts it, so the groups add up
        to its `total_tokens`, and a teammate that only continued an older run still
        appears, with `runs` 0. Run counts and the median always describe the runs created
        in the window.
        """
        # Not _build_params: it drops limit=20, and this route's default limit is 50.
        params = {
            key: value
            for key, value in {
                "group_by": group_by,
                "start_date": start_date,
                "end_date": end_date,
                "user_id": user_id,
                "group_id": group_id,
                "limit": limit,
                "tokens_by": tokens_by,
            }.items()
            if value is not None
        }
        resp = self._http.request("GET", "/usage/breakdown", params=params)
        return UsageBreakdown.from_dict(resp.json())

    def receipts(self, *, limit: int = 20, starting_after: int | None = None) -> SyncPage[Receipt]:
        """Prepaid top-up payment history with Stripe-hosted receipt links, newest first.

        Each row is one paid top-up; `receipt_url` opens the Stripe receipt (may be
        None when the underlying session is no longer retrievable).
        """
        params = _build_params(limit=limit, starting_after=starting_after)
        resp = self._http.request("GET", "/billing/receipts", params=params)
        body = resp.json()

        def _fetch_next(**kw: object) -> SyncPage[Receipt]:
            return self.receipts(limit=limit, **kw)  # type: ignore[arg-type]

        return SyncPage(
            data=[Receipt.from_dict(d) for d in body["data"]],
            has_more=body["has_more"],
            next_starting_after=body.get("next_starting_after"),
            _fetch_next=_fetch_next,
        )

    def invoice(self, receipt_id: int) -> Invoice:
        """Stripe invoice links for one top-up whose `has_invoice` is True.

        `invoice_pdf_url` downloads the PDF. Links expire, so call this right before
        use. Raises `NotFoundError` for auto-reloads and top-ups that predate invoices.
        """
        resp = self._http.request("GET", f"/billing/receipts/{seg(receipt_id)}/invoice")
        return Invoice.from_dict(resp.json())

    def plans(self, *, include_free: bool = False) -> list[Plan]:
        """List purchasable plans; opt in to Hobby for a complete pricing surface."""
        resp = self._http.request(
            "GET",
            "/billing/plans",
            params=_build_params(include_free="true" if include_free else None),
        )
        return [Plan.from_dict(d) for d in resp.json()]

    def checkout(self, *, plan_id: str, billing_period: str = "monthly") -> SubscriptionCheckout:
        """Start an Individual or team subscription checkout.

        Active subscribers receive a generic customer-portal redirect with
        `destination="portal"` for payment/cancellation management when the requested
        tier and cadence are unchanged. Existing tier or cadence changes return
        ``destination="sales"`` with a contact URL because team subscriptions contain
        usage billing that Stripe's portal cannot update safely.
        """
        resp = self._http.request(
            "POST",
            "/billing/checkout",
            json={"plan_id": plan_id, "billing_period": billing_period},
        )
        return SubscriptionCheckout.from_dict(resp.json())

    def portal(self, *, flow: str | None = None) -> str:
        """Create a Stripe portal URL for payment and cancellation management.

        The legacy `flow="subscription_update"` value returns a sales-contact URL.
        """
        body = {"flow": flow} if flow is not None else {}
        resp = self._http.request("POST", "/billing/portal", json=body)
        return str(resp.json()["url"])

    def activate_free(self) -> Usage:
        """Activate Hobby with a connected model provider; idempotent if already active."""
        resp = self._http.request("POST", "/billing/activate-free")
        return Usage.from_dict(resp.json())

    def set_overage(
        self,
        *,
        enabled: bool,
        monthly_cap_cents: int,
        pay_from: Literal["invoice", "balance"] | None = None,
    ) -> Usage:
        """Opt in/out of usage overage and set the monthly spend cap (cents).

        Available only when the catalog plan has ``overage_available=True``. Individual and
        Teams need a default card on the subscription (402 ``NO_SAVED_PAYMENT_METHOD``
        otherwise). Hobby pays each extra run from the prepaid balance: agree to that with
        ``pay_from="balance"`` (402 ``TOKEN_BALANCE_DEPLETED`` without enough bought credit).
        Off by default. Once enabled, runs beyond your plan's included allotment
        bill at the per-run overage rate until the cap is hit. Returns the refreshed
        usage so you can confirm the new state in one call.
        """
        body: dict[str, object] = {"enabled": enabled, "monthly_cap_cents": monthly_cap_cents}
        if pay_from is not None:
            body["pay_from"] = pay_from
        resp = self._http.request("PATCH", "/billing/overage", json=body)
        return Usage.from_dict(resp.json())

    def balance(self) -> Balance:
        """Get your prepaid token balance + recent ledger (for prepaid-billed accounts).

        Balance is micro-USD; `balance_usd` is a rounded display string. Runs debit this
        balance at the per-token prices on the models list (`models.list()`). The account's
        top-up limits are `min_topup_cents`, `max_topup_cents` (depends on the plan) and
        `max_auto_reload_cents`.
        """
        resp = self._http.request("GET", "/billing/balance")
        return Balance.from_dict(resp.json())

    def topup(self, *, amount_cents: int) -> str:
        """Start a Stripe Checkout to add token credit. Returns a URL to send the buyer to;
        the balance is credited once payment completes ($10 min; the max depends on your
        plan, see `balance().max_topup_cents`; a new account can add up to $500 in 24 hours)."""
        resp = self._http.request("POST", "/billing/topup", json={"amount_cents": amount_cents})
        return str(resp.json()["checkout_url"])

    def set_auto_reload(
        self,
        *,
        enabled: bool,
        threshold_cents: int | None = None,
        amount_cents: int | None = None,
    ) -> Balance:
        """Enable/disable auto-reload: when the balance falls below `threshold_cents`,
        `amount_cents` is charged to your saved card off-session and credited.

        Enabling requires a funded prepaid wallet and a saved payment method.
        An account that has never added funds raises `PermissionDeniedError` with
        `.code == "NO_PREPAID_BALANCE"`. A funded wallet without a saved card
        raises `BillingError` with `.code == "NO_SAVED_PAYMENT_METHOD"`.
        Disabling needs only `enabled=False`.

        `amount_cents` runs from $10 to your plan's `max_auto_reload_cents` (at most
        $10,000) per charge. At most one reload fires per
        6-hour window and at most three per 24 hours, auto-reload turns itself off after
        two failed charges in a row, and Stripe emails a receipt for each charge. Returns
        the refreshed balance with the new settings.
        """
        body: dict = {"enabled": enabled}
        if threshold_cents is not None:
            body["threshold_cents"] = threshold_cents
        if amount_cents is not None:
            body["amount_cents"] = amount_cents
        resp = self._http.request("PATCH", "/billing/auto-reload", json=body)
        return Balance.from_dict(resp.json())

    def set_alert_threshold(self, *, low_balance_threshold_cents: int) -> Balance:
        """Set the balance at which the low-balance warning fires (cents; the critical tier is
        20% of it). Requires a funded prepaid wallet — otherwise raises
        `PermissionDeniedError` with `.code == "NO_PREPAID_BALANCE"`. Warnings are delivered
        by email AND as `balance.low`/`balance.critical`/`balance.depleted` webhook events.
        0 warns only on depletion. Returns the refreshed balance with the new thresholds.
        """
        resp = self._http.request(
            "PATCH",
            "/billing/alert-settings",
            json={"low_balance_threshold_cents": low_balance_threshold_cents},
        )
        return Balance.from_dict(resp.json())
