"""Measure streaming replies on a shared clock, with all times in milliseconds."""

import math
import sys


def demo():
    """Four concurrent requests observed during a two-second window."""
    return {
        "window_ms": 2000,
        "requests": [
            dict(id="A", sent_ms=0, queued_ms=20, start_ms=100,
                 prefill_end_ms=220, tokens_ms=[250, 290, 370, 400],
                 end_ms=400, input_tokens=6, ok=True),
            dict(id="B", sent_ms=100, queued_ms=120, start_ms=170,
                 prefill_end_ms=350, tokens_ms=[380, 560, 750],
                 end_ms=750, input_tokens=9, ok=True),
            dict(id="C", sent_ms=200, queued_ms=220, start_ms=270,
                 prefill_end_ms=390, tokens_ms=[420, 490, 550],
                 end_ms=550, input_tokens=6, ok=True),
            dict(id="D", sent_ms=300, queued_ms=320, start_ms=370,
                 prefill_end_ms=550, tokens_ms=[580, 780],
                 end_ms=780, input_tokens=9, ok=True),
        ],
    }


def _time(value, label):
    # JSON booleans are int subclasses in Python. Never count them as times.
    if type(value) in (int, float) and 0 <= value <= sys.float_info.max:
        return value
    raise ValueError(f"{label} must be a finite nonnegative number")


def _measure(request, index, window, ttft_limit, end_limit):
    label = f"requests[{index}]"
    if not isinstance(request, dict):
        raise ValueError(f"{label} must be an object")
    name = request.get("id")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{label}.id must be a nonempty string")
    size = request.get("input_tokens")
    if type(size) is not int or size < 1:
        raise ValueError(f"{label}.input_tokens must be a positive integer")
    ok = request.get("ok")
    if type(ok) is not bool:
        raise ValueError(f"{label}.ok must be a boolean")
    tokens = request.get("tokens_ms")
    if not isinstance(tokens, list) or (ok and not tokens):
        raise ValueError(f"{label}.tokens_ms must be a list with at least one token on success")

    keys = ("sent_ms", "queued_ms", "start_ms", "prefill_end_ms", "end_ms")
    times = {key: _time(request.get(key), f"{label}.{key}") for key in keys}
    sent, queued, start, prefill_end, end = times.values()
    previous = prefill_end
    if not sent <= queued <= start <= prefill_end <= end <= window:
        raise ValueError(f"{label} stages must be in order and within window_ms")
    for i, token in enumerate(tokens):
        _time(token, f"{label}.tokens_ms[{i}]")
        if not previous <= token <= end:
            raise ValueError(f"{label}.tokens_ms[{i}] is out of order or outside the reply")
        previous = token

    first = tokens[0] - sent if tokens else None
    elapsed = end - sent
    gaps = [b - a for a, b in zip(tokens, tokens[1:])]
    if not ok:
        status = "failed"
    elif first > ttft_limit:
        status = "late_start"
    elif elapsed > end_limit:
        status = "late_finish"
    else:
        status = "passed"
    return {
        **times, "id": name, "ok": ok, "input_tokens": size,
        "tokens_ms": tokens.copy(), "output_tokens": len(tokens),
        "queue_ms": start - queued, "prefill_ms": prefill_end - start,
        "ttft_ms": first, "itl_ms": gaps,
        "tpot_ms": (tokens[-1] - tokens[0]) / len(gaps) if gaps else None,
        "e2el_ms": elapsed, "status": status,
    }


def _percentiles(values, suffix):
    """Nearest rank is ceil(p * N / 100), indexed from one."""
    ordered = sorted(values)
    return {
        f"p{p}{suffix}": ordered[(p * len(ordered) - 1) // 100] if ordered else None
        for p in (50, 95, 99)
    }


def analyze(data, ttft_ms=300, e2el_ms=500):
    """Compute per-request timing, success percentiles and rates over the full window."""
    _time(ttft_ms, "ttft_ms")
    _time(e2el_ms, "e2el_ms")
    if not isinstance(data, dict) or not isinstance(data.get("requests"), list):
        raise ValueError("Expected an object with a requests array")
    window = _time(data.get("window_ms"), "window_ms")
    if window == 0:
        raise ValueError("window_ms must be positive")
    rows = []
    seen = set()
    counts = dict(passed=0, late_start=0, late_finish=0, failed=0)
    for i, request in enumerate(data["requests"]):
        row = _measure(request, i, window, ttft_ms, e2el_ms)
        if row["id"] in seen:
            raise ValueError(f"requests[{i}].id must be unique")
        seen.add(row["id"])
        rows.append(row)
        counts[row["status"]] += 1

    successes = [row for row in rows if row["ok"]]
    # A failed stream can still have emitted tokens before the failure.
    tokens = sum(row["output_tokens"] for row in rows)
    token_rate = 1000 * tokens / window
    if not math.isfinite(token_rate):
        raise ValueError("window_ms is too small to represent the token rate")
    summary = {
        **counts, "window_ms": window, "total": len(rows),
        "successful": len(successes), "output_tokens": tokens,
        "token_rate": token_rate, "request_rate": 1000 * len(successes) / window,
        "goodput": 1000 * counts["passed"] / window,
        **_percentiles((r["e2el_ms"] for r in successes), "_ms"),
        **_percentiles((r["ttft_ms"] for r in successes), "_ttft_ms"),
    }
    return {"rows": rows, "summary": summary}


_LENGTHS = (
    (30, 4), (62, 5), (84, 7), (44, 4), (37, 6),
    (88, 6), (96, 4), (68, 7), (42, 4), (56, 5),
) * 12


def _simulate(rate):
    """Replay fixed lengths on four first-come, first-served slots."""
    available = [0] * 4
    requests = []
    for i, (size, count) in enumerate(_LENGTHS):
        sent = round(1000 * i / rate)
        queued = sent + 10
        slot = available.index(min(available))
        start = max(queued, available[slot])
        prefill_end = start + 20 + 2 * size
        # Approximate contention by sampling other busy slots at admission.
        gap = 29 + 10 * sum(free > start for free in available)
        tokens = [prefill_end + 10 + j * gap for j in range(count)]
        available[slot] = tokens[-1]
        requests.append(dict(
            id=str(i + 1), sent_ms=sent, queued_ms=queued, start_ms=start,
            prefill_end_ms=prefill_end, tokens_ms=tokens, end_ms=tokens[-1],
            input_tokens=size, ok=True,
        ))
    # Include time spent draining the queue after the arrival window.
    window = max(1000 * len(requests) / rate, max(available))
    return {"window_ms": window, "requests": requests}


def sweep(ttft_ms=300, e2el_ms=500):
    """Compare the same simulated workload at 1 to 16 arrivals per second."""
    return [
        {"offered_rate": rate, **analyze(_simulate(rate), ttft_ms, e2el_ms)["summary"]}
        for rate in range(1, 17)
    ]
