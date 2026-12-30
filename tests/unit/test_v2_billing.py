"""Tests for client.billing usage_timeseries + receipts, and Run.usage parsing."""

import pytest
import responses

from m8tes._http import HTTPClient
from m8tes._resources.billing import Billing
from m8tes._types import (
    Balance,
    Invoice,
    Receipt,
    Run,
    RunUsage,
    UsageBreakdown,
    UsageBreakdownGroup,
    UsageTimeseries,
)

BASE = "https://api.test/v2"

BUCKET = {
    "date": "2026-07-13",
    "input_tokens": 1000,
    "output_tokens": 200,
    "cache_read_tokens": 500,
    "cache_creation_tokens": 50,
    "total_tokens": 1750,
    "cost_usd": "0.42",
}
TOTALS = {k: v for k, v in BUCKET.items() if k != "date"}


@pytest.fixture
def billing():
    return Billing(HTTPClient(api_key="m8_test", base_url=BASE, timeout=5))


class TestSubscriptionBilling:
    @responses.activate
    def test_plans_include_typed_hobby_and_individual_plans(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/billing/plans",
            json=[
                {
                    "slug": "free",
                    "display_name": "Hobby",
                    "included_runs": 150,
                    "monthly_price_cents": 0,
                    "annual_price_cents": 0,
                    "inference_mode": "own_subscription",
                    "overage_available": False,
                    "overage_rate_cents": 1000,
                    "fair_use_cost_limit_cents": 0,
                },
                {
                    "slug": "individual",
                    "display_name": "Individual",
                    "included_runs": 1000,
                    "monthly_price_cents": 2000,
                    "annual_price_cents": 20000,
                    "inference_mode": "own_subscription",
                    "overage_available": False,
                    "overage_rate_cents": 1000,
                    "fair_use_cost_limit_cents": 0,
                    "max_concurrent_runs": 25,
                },
            ],
        )

        hobby, individual = billing.plans(include_free=True)
        assert hobby.slug == "free"
        assert hobby.display_name == "Hobby"
        assert hobby.included_runs == 150
        assert hobby.inference_mode == "own_subscription"
        assert individual.slug == "individual"
        assert individual.monthly_price_cents == 2000
        assert individual.overage_available is False
        assert individual.inference_mode == "own_subscription"
        assert individual.max_concurrent_runs == 25
        assert hobby.max_concurrent_runs == 0  # field absent → 0
        assert responses.calls[0].request.url.endswith("/billing/plans?include_free=true")

    @responses.activate
    def test_checkout_returns_typed_redirect(self, billing):
        responses.add(
            responses.POST,
            f"{BASE}/billing/checkout",
            json={"url": "https://checkout.stripe.test/sub", "destination": "checkout"},
        )

        session = billing.checkout(plan_id="individual", billing_period="annual")

        assert session.url == "https://checkout.stripe.test/sub"
        assert session.destination == "checkout"
        assert responses.calls[0].request.body == (
            b'{"plan_id": "individual", "billing_period": "annual"}'
        )

    @responses.activate
    def test_portal_returns_url(self, billing):
        responses.add(
            responses.POST,
            f"{BASE}/billing/portal",
            json={"url": "https://billing.stripe.test/portal"},
        )

        assert billing.portal(flow="subscription_update") == "https://billing.stripe.test/portal"
        assert responses.calls[0].request.body == b'{"flow": "subscription_update"}'

    @responses.activate
    def test_activate_free_returns_usage(self, billing):
        responses.add(
            responses.POST,
            f"{BASE}/billing/activate-free",
            json={
                "plan": "free",
                "runs_used": 0,
                "runs_limit": 150,
                "cost_used": "0",
                "cost_limit": "0",
                "period_end": "2026-09-18T00:00:00Z",
                "subscription_status": None,
                "subscription_billing_period": "annual",
                "plan_source": "app_store",
            },
        )

        usage = billing.activate_free()
        assert usage.plan == "free"
        assert usage.subscription_billing_period == "annual"
        assert usage.plan_source == "app_store"


class TestUsageTimeseries:
    @responses.activate
    def test_parses_buckets_and_totals(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/usage/timeseries",
            json={
                "start_date": "2026-06-14",
                "end_date": "2026-07-13",
                "buckets": [BUCKET],
                "totals": TOTALS,
            },
        )
        series = billing.usage_timeseries()
        assert isinstance(series, UsageTimeseries)
        assert series.start_date == "2026-06-14"
        assert series.buckets[0].date == "2026-07-13"
        assert series.buckets[0].total_tokens == 1750
        assert series.buckets[0].cost_usd == "0.42"
        assert series.totals.input_tokens == 1000
        assert series.totals.cost_usd == "0.42"

    @responses.activate
    def test_sends_filters_as_params(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/usage/timeseries",
            json={
                "start_date": "2026-07-01",
                "end_date": "2026-07-02",
                "buckets": [],
                "totals": TOTALS,
            },
        )
        billing.usage_timeseries(
            start_date="2026-07-01",
            end_date="2026-07-02",
            user_id="alice",
            teammate_id=7,
            surface="api",
            settled_meter="wallet",
        )
        params = responses.calls[0].request.params
        assert params["start_date"] == "2026-07-01"
        assert params["end_date"] == "2026-07-02"
        assert params["user_id"] == "alice"
        assert params["teammate_id"] == "7"
        assert params["surface"] == "api"
        assert params["settled_meter"] == "wallet"

    @responses.activate
    def test_group_by_model_parses_slices(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/usage/timeseries",
            json={
                "start_date": "2026-07-13",
                "end_date": "2026-07-13",
                "buckets": [
                    {
                        **BUCKET,
                        "models": [
                            {**TOTALS, "model": "claude-opus-4-8"},
                            {**TOTALS, "model": "unknown"},
                        ],
                    }
                ],
                "totals": TOTALS,
            },
        )
        series = billing.usage_timeseries(group_by="model")
        assert responses.calls[0].request.params["group_by"] == "model"
        slices = series.buckets[0].models
        assert slices is not None and len(slices) == 2
        assert slices[0].model == "claude-opus-4-8"
        assert slices[0].cost_usd == "0.42"

    @responses.activate
    def test_models_none_without_group_by(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/usage/timeseries",
            json={
                "start_date": "2026-07-13",
                "end_date": "2026-07-13",
                "buckets": [{**BUCKET, "models": None}],
                "totals": TOTALS,
            },
        )
        series = billing.usage_timeseries()
        assert series.buckets[0].models is None

    @responses.activate
    def test_omits_unset_params(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/usage/timeseries",
            json={
                "start_date": "2026-06-14",
                "end_date": "2026-07-13",
                "buckets": [],
                "totals": TOTALS,
            },
        )
        billing.usage_timeseries()
        assert responses.calls[0].request.params == {}


GROUP = {
    "id": 3453,
    "runs": 148,
    "delivered_runs": 129,
    "metered_runs": 140,
    "total_tokens": 7_900_000_000,
    "share_of_use": 0.205,
    "median_run_tokens": 31_000_000,
}
BREAKDOWN = {
    "group_by": "teammate",
    "start_date": "2026-11-06",
    "end_date": "2026-11-12",
    "groups": [GROUP],
    "has_more": False,
    "totals": {
        "runs": 771,
        "delivered_runs": 593,
        "metered_runs": 640,
        "total_tokens": 22_900_000_000,
    },
}


class TestUsageBreakdown:
    @responses.activate
    def test_parses_groups_and_the_window_totals(self, billing):
        responses.add(responses.GET, f"{BASE}/usage/breakdown", json=BREAKDOWN)

        week = billing.usage_breakdown(group_by="teammate")

        assert isinstance(week, UsageBreakdown)
        assert (week.group_by, week.start_date, week.end_date) == (
            "teammate",
            "2026-11-06",
            "2026-11-12",
        )
        assert week.has_more is False
        assert week.totals.runs == 771
        assert week.totals.delivered_runs == 593
        assert week.totals.metered_runs == 640
        assert week.totals.total_tokens == 22_900_000_000
        group = week.groups[0]
        assert isinstance(group, UsageBreakdownGroup)
        assert (group.id, group.runs, group.delivered_runs, group.metered_runs) == (
            3453,
            148,
            129,
            140,
        )
        assert group.total_tokens == 7_900_000_000
        assert group.share_of_use == 0.205
        assert group.median_run_tokens == 31_000_000

    @responses.activate
    def test_a_taskless_group_and_a_group_with_no_median_parse_as_none(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/usage/breakdown",
            json={
                **BREAKDOWN,
                "group_by": "task",
                "groups": [{**GROUP, "id": None, "median_run_tokens": None}],
            },
        )

        group = billing.usage_breakdown(group_by="task").groups[0]

        assert group.id is None
        assert group.median_run_tokens is None

    @responses.activate
    def test_sends_every_filter_as_a_param(self, billing):
        responses.add(responses.GET, f"{BASE}/usage/breakdown", json=BREAKDOWN)

        billing.usage_breakdown(
            group_by="task",
            start_date="2026-11-01",
            end_date="2026-11-07",
            user_id="alice",
            group_id=5787,
            limit=20,
            tokens_by="day",
        )

        params = responses.calls[0].request.params
        assert params["group_by"] == "task"
        assert params["start_date"] == "2026-11-01"
        assert params["end_date"] == "2026-11-07"
        assert params["user_id"] == "alice"
        assert params["group_id"] == "5787"
        # The route's default is 50, so an explicit 20 must reach it (the shared param
        # builder drops limit=20 because most list routes default to it).
        assert params["limit"] == "20"
        assert params["tokens_by"] == "day"

    @responses.activate
    def test_omits_unset_params(self, billing):
        responses.add(responses.GET, f"{BASE}/usage/breakdown", json=BREAKDOWN)

        billing.usage_breakdown(group_by="teammate")

        assert responses.calls[0].request.params == {"group_by": "teammate"}


class TestInvoices:
    @responses.activate
    def test_fetches_fresh_invoice_links(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/billing/receipts/7/invoice",
            json={
                "receipt_id": 7,
                "number": "M8-0007",
                "invoice_pdf_url": "https://pay.stripe.test/invoice/pdf",
                "hosted_invoice_url": "https://invoice.stripe.test/i/7",
            },
        )
        invoice = billing.invoice(7)
        assert isinstance(invoice, Invoice)
        assert invoice.receipt_id == 7
        assert invoice.number == "M8-0007"
        assert invoice.invoice_pdf_url == "https://pay.stripe.test/invoice/pdf"
        assert invoice.hosted_invoice_url == "https://invoice.stripe.test/i/7"

    def test_balance_transactions_carry_has_invoice(self):
        row = {
            "type": "topup",
            "amount_micros": 1,
            "balance_after_micros": 1,
            "created_at": "2026-07-01T12:00:00Z",
        }
        balance = Balance.from_dict(
            {
                "balance_micros": 1,
                "balance_usd": "0.0000",
                "currency": "usd",
                "transactions": [{**row, "has_invoice": True}, row],
            }
        )
        assert [t.has_invoice for t in balance.transactions] == [True, False]

    def test_balance_carries_the_accounts_own_topup_limits(self):
        """The maximum depends on the plan; the SDK must surface it, not assume $1,000."""
        balance = Balance.from_dict(
            {
                "balance_micros": 1,
                "balance_usd": "0.0000",
                "currency": "usd",
                "transactions": [],
                "min_topup_cents": 1_000,
                "max_topup_cents": 2_500_000,
                "max_auto_reload_cents": 1_000_000,
            }
        )
        assert balance.min_topup_cents == 1_000
        assert balance.max_topup_cents == 2_500_000
        assert balance.max_auto_reload_cents == 1_000_000
        old_server = Balance.from_dict(
            {"balance_micros": 1, "balance_usd": "0", "currency": "usd", "transactions": []}
        )
        assert old_server.max_topup_cents is None


class TestReceipts:
    @responses.activate
    def test_lists_receipts(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/billing/receipts",
            json={
                "data": [
                    {
                        "id": 7,
                        "amount_cents": 5000,
                        "currency": "usd",
                        "description": "API token top-up",
                        "receipt_url": "https://pay.stripe.test/r/1",
                        "has_invoice": True,
                        "created_at": "2026-07-01T12:00:00Z",
                    },
                    {
                        "id": 6,
                        "amount_cents": 1000,
                        "currency": "usd",
                        "description": None,
                        "receipt_url": None,
                        "created_at": "2026-06-01T12:00:00Z",
                    },
                ],
                "has_more": False,
            },
        )
        page = billing.receipts()
        assert isinstance(page.data[0], Receipt)
        assert page.data[0].amount_cents == 5000
        assert page.data[0].receipt_url == "https://pay.stripe.test/r/1"
        assert page.data[1].receipt_url is None
        assert page.data[0].has_invoice is True
        assert page.data[1].has_invoice is False  # older API responses omit the field
        assert page.has_more is False

    @responses.activate
    def test_pagination_params(self, billing):
        responses.add(
            responses.GET,
            f"{BASE}/billing/receipts",
            json={"data": [], "has_more": False},
        )
        billing.receipts(limit=50, starting_after=6)
        params = responses.calls[0].request.params
        assert params["limit"] == "50"
        assert params["starting_after"] == "6"


class TestRunUsage:
    def test_run_parses_usage(self):
        run = Run.from_dict(
            {
                "id": 1,
                "status": "completed",
                "created_at": "2026-07-13T00:00:00Z",
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "cache_read_tokens": 5,
                    "cache_creation_tokens": 1,
                    "total_tokens": 126,
                    "cost_usd": "1.25",
                },
            }
        )
        assert isinstance(run.usage, RunUsage)
        assert run.usage.total_tokens == 126
        assert run.usage.cost_usd == "1.25"

    def test_run_usage_defaults_none(self):
        run = Run.from_dict({"id": 1, "status": "completed", "created_at": ""})
        assert run.usage is None


class TestAutoReload:
    @responses.activate
    def test_enable_sends_settings_and_parses_balance(self, billing):
        responses.add(
            responses.PATCH,
            f"{BASE}/billing/auto-reload",
            json={
                "balance_micros": 1_000_000,
                "balance_usd": "1.0000",
                "currency": "usd",
                "transactions": [],
                "auto_reload_enabled": True,
                "auto_reload_threshold_cents": 500,
                "auto_reload_amount_cents": 2000,
            },
        )
        bal = billing.set_auto_reload(enabled=True, threshold_cents=500, amount_cents=2000)
        import json

        sent = json.loads(responses.calls[0].request.body)
        assert sent == {"enabled": True, "threshold_cents": 500, "amount_cents": 2000}
        assert bal.auto_reload_enabled is True
        assert bal.auto_reload_amount_cents == 2000

    @responses.activate
    def test_disable_omits_amounts(self, billing):
        responses.add(
            responses.PATCH,
            f"{BASE}/billing/auto-reload",
            json={
                "balance_micros": 0,
                "balance_usd": "0.0000",
                "currency": "usd",
                "transactions": [],
                "auto_reload_enabled": False,
            },
        )
        bal = billing.set_auto_reload(enabled=False)
        import json

        assert json.loads(responses.calls[0].request.body) == {"enabled": False}
        assert bal.auto_reload_enabled is False
        assert bal.auto_reload_threshold_cents is None
