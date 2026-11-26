"""Community API: parsing (field names, nulls, new fields), HTTP client retries, WebSocket listener."""

import asyncio
import json
import random
from decimal import Decimal

import httpx
import pytest
import websockets

from app.integrations.tkgg.client import TkggBadResponse, TkggClient, TkggNotFound, TkggUnavailable
from app.integrations.tkgg.live import LiveListener
from app.integrations.tkgg.parse import IncompleteResponse, parse_daily, parse_overview, parse_recipes, parse_series
from tests.conftest import load_fixture

pytestmark = pytest.mark.no_db


# ---------------------------------------------------------------- parsing
def test_overview_uses_field_names_not_positions():
    ov = load_fixture("overview_us-2-113.json")
    original = parse_overview(ov)
    # Shuffle the field order (and every row accordingly): results must not change
    fields = ov["f"]
    perm = list(range(len(fields)))
    random.Random(7).shuffle(perm)
    shuffled = {**ov, "f": [fields[i] for i in perm], "items": [{**it, "o": [it["o"][i] for i in perm]} for it in ov["items"]]}
    again = parse_overview(shuffled)
    assert [i.stats for i in original.items] == [i.stats for i in again.items]


def test_overview_new_fields_go_to_extra_and_nulls_are_preserved():
    ov = load_fixture("overview_us-2-113.json")
    it = dict(ov["items"][0])
    it["o"] = [None] * len(ov["f"]) + ["future-value"]
    payload = {**ov, "f": ov["f"] + ["brandNewField"], "items": [it]}
    parsed = parse_overview(payload)
    row = parsed.items[0]
    assert row.extra == {"brandNewField": "future-value"}
    assert row.stats["ask"] is None and row.stats["vol24"] is None  # null stays unknown, never 0


def test_overview_commodity_flag_and_incomplete_rows():
    ov = load_fixture("overview_us-2-113.json")
    parsed = parse_overview({**ov, "items": ov["items"] + [{"name": "no id"}, {"id": 5}]})
    assert parsed.skipped == 2
    assert any(not i.is_commodity for i in parsed.items)  # nc items present in fixture
    assert parsed.t == ov["t"]


def test_overview_before_first_snapshot_and_missing_f():
    assert parse_overview({"house": {}, "t": None, "hours": 0, "f": [], "items": []}).t is None
    with pytest.raises(IncompleteResponse):
        parse_overview({"t": 1, "items": []})


def test_recipes_keep_enchants_and_fractional_yield():
    data = parse_recipes(load_fixture("recipes.json"))
    assert any(r.product_item_id is None for r in data.recipes)  # enchants not discarded
    assert any(r.yield_qty == Decimal("2.5") for r in data.recipes)
    sulfuric = next(r for r in data.recipes if r.name == "Sulfuric Acid")
    assert dict(sulfuric.reagents) == {249391: Decimal(2), 3371: Decimal(1)}
    assert data.vendor[3371] == 20


def test_recipes_bad_rows_are_skipped():
    raw = load_fixture("recipes.json")
    raw["recipes"] = raw["recipes"][:2] + [{"id": 1, "name": "x"}, {"id": None}]
    assert parse_recipes(raw).skipped == 2


def test_history_series_and_daily():
    h = load_fixture("history_2589.json")
    rows = parse_series(h["f"], h["series"])
    assert len(rows) == len(h["series"]["t"]) and set(h["f"]) <= set(rows[0])
    daily = parse_daily(h["daily"])
    assert daily and "close" in daily[0]


# ---------------------------------------------------------------- HTTP client
def _client(handler, retries=2):
    return TkggClient(base_url="https://t.local", transport=httpx.MockTransport(handler), max_retries=retries, backoff_base=0)


def test_retry_then_success():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503) if len(calls) < 2 else httpx.Response(200, json={"houses": [], "now": 1})

    assert _client(handler).markets()["now"] == 1
    assert len(calls) == 2


def test_404_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(404, json={"error": "Unknown market"})

    with pytest.raises(TkggNotFound, match="Unknown market"):
        _client(handler).market_overview("us-2-999")
    assert len(calls) == 1


def test_network_errors_exhaust_retries():
    def handler(req):
        raise httpx.ConnectError("boom", request=req)

    with pytest.raises(TkggUnavailable):
        _client(handler, retries=2).markets()


def test_invalid_payloads():
    with pytest.raises(TkggBadResponse):
        _client(lambda r: httpx.Response(200, content=b"<html>")).markets()
    with pytest.raises(TkggBadResponse):
        _client(lambda r: httpx.Response(200, json={"nope": 1})).markets()


def test_history_hours_are_clamped_and_versioned():
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json={"f": []})

    _client(handler).item_history("us-2-113", 2589, hours=5000, version=123)
    assert seen == {"hours": "720", "v": "123"}


# ---------------------------------------------------------------- WebSocket listener
async def _run_server(handler):
    server = await websockets.serve(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, f"ws://127.0.0.1:{port}"


async def test_live_receives_status_and_snapshot_and_answers_heartbeat():
    received, states, pings, subs = [], [], [], []

    async def handler(ws):
        await ws.send(json.dumps({"type": "status", "checking": [], "nextAt": 1, "at": 1}))
        async for msg in ws:
            if msg == "ping":
                pings.append(1)
                await ws.send("pong")
                await ws.send(json.dumps({"type": "snapshot", "key": "us-2-113", "t": 42}))
            else:
                subs.append(json.loads(msg))

    server, url = await _run_server(handler)

    async def on_msg(m):
        received.append(m)

    async def on_state(s, e):
        states.append(s)

    listener = LiveListener(url, on_msg, on_state, heartbeat_seconds=0.2, pong_timeout_seconds=0.5)
    await listener.subscribe("us-2-113")
    task = asyncio.create_task(listener.run())
    for _ in range(50):
        if any(m.get("type") == "snapshot" for m in received):
            break
        await asyncio.sleep(0.05)
    listener.stop()
    await asyncio.wait_for(task, 3)
    server.close()
    assert received[0]["type"] == "status"
    assert any(m == {"type": "snapshot", "key": "us-2-113", "t": 42} for m in received)
    assert subs and subs[0] == {"type": "sub", "key": "us-2-113"}
    assert pings and "connected" in states


async def test_live_reconnects_after_disconnect():
    connections = []

    async def handler(ws):
        connections.append(1)
        await ws.close()  # server drops the client immediately

    server, url = await _run_server(handler)

    async def noop(*a):
        return None

    listener = LiveListener(url, noop, noop, heartbeat_seconds=5, max_backoff=0.05)
    task = asyncio.create_task(listener.run())
    for _ in range(100):
        if len(connections) >= 3:
            break
        await asyncio.sleep(0.05)
    listener.stop()
    await asyncio.wait_for(task, 3)
    server.close()
    assert len(connections) >= 3 and listener.reconnects >= 2


async def test_live_missing_pong_forces_reconnect():
    connections = []

    async def handler(ws):
        connections.append(1)
        async for _ in ws:  # swallow pings, never answer
            pass

    server, url = await _run_server(handler)

    async def noop(*a):
        return None

    listener = LiveListener(url, noop, noop, heartbeat_seconds=0.1, pong_timeout_seconds=0.1, max_backoff=0.05)
    task = asyncio.create_task(listener.run())
    for _ in range(100):
        if len(connections) >= 2:
            break
        await asyncio.sleep(0.05)
    listener.stop()
    await asyncio.wait_for(task, 3)
    server.close()
    assert len(connections) >= 2
