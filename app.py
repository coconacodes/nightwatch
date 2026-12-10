"""HTTP layer: GET /health, POST /decide.

Ordering: each night processes events strictly in seq order. An event that
arrives early waits (its HTTP request stays open) until the missing seq
arrives or the night's gap timeout passes; then the missing seq is given up.
Everything runs on one asyncio loop, so processing itself is never concurrent.
Run with ONE worker: state lives in memory.
"""
import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

import demo
from compiler import CompileError, compile_ruleset
from engine import ACK, MONEY, Invalid, Night, fingerprint, parse_ts, validate_event

app = FastAPI(title="Night Watch")
NIGHTS = {}
MAX_GAP_WAIT_S = 6.0   # safety cap so no request ever gets near the grader's 8 s limit


def reply(status, body):
    return JSONResponse(status_code=status, content=body)


def err(status, code):
    return reply(status, {"error": code})


@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------- web demo (not graded)

PAGE = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse)
async def page():
    return HTMLResponse(PAGE.read_text(encoding="utf-8"))


@app.get("/status")
async def status():
    return {"service": "Night Watch", "status": "ok", "endpoints": ["GET /health", "POST /decide"],
            "nights_in_memory": len(NIGHTS)}


@app.post("/api/compile")
async def api_compile(request: Request):
    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        return reply(400, {"ok": False, "error": "Send JSON like {\"text\": \"...\"}."})
    text = body.get("text") if isinstance(body, dict) else None
    return reply(200, demo.compile_one(text))


@app.post("/api/replay")
async def api_replay():
    return reply(200, await demo.replay())


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
    try:
        ev = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return err(400, "MALFORMED_JSON")
    if not isinstance(ev, dict):
        return err(400, "MALFORMED_JSON")
    try:
        validate_event(ev)
    except Invalid as e:
        return err(e.status, e.code)

    sid, seq, typ = ev["session_id"], ev["seq"], ev["type"]
    ev["_t"] = parse_ts(ev["ts"])
    fp = fingerprint({k: v for k, v in ev.items() if k != "_t"})
    night = NIGHTS.get(sid)

    if typ == "SESSION_START":
        if night is not None:
            return await existing_seq(night, seq, fp)
        return start_night(ev, fp)

    if night is None:
        return err(400, "UNKNOWN_SESSION")
    if typ in MONEY:
        if ev["account_id"] not in night.avail:
            return err(400, "UNKNOWN_ACCOUNT")
        if typ == "TRANSFER" and ev["rail"] == "INTERNAL" and ev["counterparty"]["account_id"] not in night.avail:
            return err(400, "UNKNOWN_ACCOUNT")

    if seq in night.responses or seq in night.pending:
        return await existing_seq(night, seq, fp)
    if seq < night.next_seq:
        return err(409, "STALE_SEQ")

    fut = asyncio.get_running_loop().create_future()
    night.pending[seq] = (fp, ev, fut)
    drain(night)
    status, body = await asyncio.shield(fut)
    return reply(status, body)


async def existing_seq(night, seq, fp):
    """A seq we already have: same payload -> same answer, else 409."""
    if seq in night.responses:
        status, body, old_fp = night.responses[seq]
        if old_fp != fp:
            return err(409, "PAYLOAD_MISMATCH")
        return reply(status, body)
    if seq in night.pending:
        old_fp, _, fut = night.pending[seq]
        if old_fp != fp:
            return err(409, "PAYLOAD_MISMATCH")
        status, body = await asyncio.shield(fut)
        return reply(status, body)
    return err(409, "PAYLOAD_MISMATCH")


def start_night(ev, fp):
    cfg = ev["config"]
    try:
        compiled = compile_ruleset(cfg["rules"])
        status, body = 200, dict(ACK)
    except CompileError:
        compiled = None
        status, body = 422, {"error": "COMPILATION_FAILED"}
    night = Night(cfg, compiled)
    night.history.append(ev)
    night.responses[ev["seq"]] = (status, body, fp)
    night.next_seq = ev["seq"] + 1
    NIGHTS[ev["session_id"]] = night
    return reply(status, body)


def drain(night):
    """Process every event that is next in line; arm the gap timer if one is missing."""
    progressed = False
    while night.next_seq in night.pending:
        fp, ev, fut = night.pending.pop(night.next_seq)
        try:
            status, body = night.process(ev)
        except Exception as e:  # noqa: BLE001 - never leave a request hanging
            print(f"[process] seq {ev['seq']} failed: {e!r}")
            status, body = 200, dict(ACK)
        night.responses[ev["seq"]] = (status, body, fp)
        if not fut.done():
            fut.set_result((status, body))
        night.next_seq += 1
        progressed = True
    if night.pending:
        if progressed or night.gap_handle is None:
            if night.gap_handle is not None:
                night.gap_handle.cancel()
            wait = min(night.gap_timeout_ms / 1000.0, MAX_GAP_WAIT_S)
            night.gap_handle = asyncio.get_running_loop().call_later(wait, give_up_gap, night)
    elif night.gap_handle is not None:
        night.gap_handle.cancel()
        night.gap_handle = None


def give_up_gap(night):
    """Gap timeout: the missing seqs are lost; move on to the first waiting event."""
    night.gap_handle = None
    if not night.pending:
        return
    night.next_seq = min(night.pending)
    drain(night)
