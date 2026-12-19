# LLM serving metrics

A streaming assistant can finish more replies per second while fewer people get an answer on time. This lab measures where each request spent its time, plots **throughput** against **goodput**, and groups missed deadlines by the first stage that ran late. It works offline with Python 3.10+.

## Run it

```sh
python -B -m unittest -v
python -B lab.py serve
```

Open [the lab](http://127.0.0.1:8919/). Move the load slider to **8 requests/s**. With limits of 300 ms to the first token and 500 ms to finish, 23 replies finish late. At **11 requests/s**, 97 already miss the first deadline. Try raising only the completion limit and see which misses remain. Select request B below the chart to see a slow stream that started on time.

The browser uses built-in examples. Use the CLI for custom traces. All output is JSON.

```sh
python -B lab.py example > example.json
python -B lab.py analyze --file example.json --first 300 --finish 500
python -B lab.py sweep --first 300 --finish 500
```

Use a UTF-8 file. Each entry in `requests` represents one attempt on a common clock in milliseconds from the start of the observation window. Include the entire request, even when it ends in failure. Include idle time in the window.

```json
{
  "window_ms": 2000,
  "requests": [{
    "id": "A", "input_tokens": 6, "ok": true,
    "sent_ms": 0, "queued_ms": 20, "start_ms": 100,
    "prefill_end_ms": 220, "tokens_ms": [250, 290, 370, 400], "end_ms": 400
  }]
}
```

Use a unique nonempty string ID and positive input length. Timestamps must be ordered and inside the window. A successful reply needs at least one token. A failed reply may have none but still needs stage timestamps. Omit records that lack instrumentation instead of guessing queue or prefill times from the client. Record one timestamp per token, repeating it for tokens received together. Those client gaps include transport buffering. Compare server timings to diagnose a decoder stall.

## Ten measurements

The first six examples use request A. The last four use the full four-request sample from `lab.py example`.

| Measurement | How to compute it | Example |
| --- | --- | --- |
| Queue time | Scheduled start minus queue arrival | 80 ms |
| Prefill time | End of prompt processing minus start | 120 ms |
| Time to first token (TTFT) | First arrival minus send time | 250 ms |
| Inter-token latency (ITL) | Each consecutive gap | 40, 80, 30 ms |
| Time per output token (TPOT) | Mean of those gaps, undefined for fewer than two tokens | 50 ms |
| End-to-end latency (E2EL) | Completion minus send time, including any trailing delay | 400 ms |
| P95 latency | Sort successful totals and take one-based rank ceil(0.95 × count) | 650 ms |
| Output token throughput | All observed tokens, including partial replies, divided by window seconds | 6 tokens/s |
| Request throughput | Successful replies divided by window seconds | 2 replies/s |
| Goodput | Successful replies meeting both limits divided by window seconds | 1.5 replies/s |

A 20-request test also checks the 19th value at 850 ms with a maximum of 1,400 ms. Compute percentiles on request totals. Adding stage percentiles mixes different requests. A failed request is always a failure. For successes, equality meets the deadline. A first-token miss takes priority over a late finish so counts never overlap.

## What the simulation models

The sweep repeats ten fixed input and output length pairs twelve times at each of 16 arrival rates. Four slots serve in arrival order. Transit costs 10 ms each way. Prefill takes 20 ms plus 2 ms per input token. Each output gap takes 29 ms plus 10 ms per other busy slot at admission. Rates include time to drain the queue. These are teaching assumptions. The curves do not predict GPU capacity.

### Optional comparison with a real server

For a separate benchmark, install [vLLM](https://github.com/vllm-project/vllm) in a supported environment and start a compatible local server. Set `MODEL` to the served tokenizer/model identifier. Run this Bash example against that server, keeping the workload seed and lengths fixed.

```bash
for rate in 4 8 12 16; do
  vllm bench serve --backend vllm --model "${MODEL:?Set MODEL}" \
    --base-url http://127.0.0.1:8000 --dataset-name random --seed 42 \
    --random-input-len 128 --random-output-len 32 --num-prompts 120 \
    --request-rate "$rate" --percentile-metrics ttft,e2el \
    --metric-percentiles 50,95,99 --goodput ttft:300 e2el:500
done
```

Compare the [benchmark metrics](https://docs.vllm.ai/en/stable/cli/bench/serve/) under the same limits. The aggregated benchmark output lacks the full per-token, cross-stage schema above. Keep that output separate from the trace input. Real prompts, scheduler settings and batching affect the result.

## Code map

| File | Responsibility |
| --- | --- |
| [metrics.py](metrics.py) | Validates the trace, measures each request, aggregates the cohort and simulates the load sweep. |
| [lab.py](lab.py) | Runs the CLI or serves the example, JSON results and three static assets over loopback. |
| [index.html](index.html) | Defines the chart, controls and request inspector. |
| [lab.js](lab.js) | Fetches fresh results, draws the two curves and renders the selected token timeline. |
| [lab.css](lab.css) | Lays out the controls, timelines and chart on small and large screens. |
| [test_metrics.py](test_metrics.py) | Checks timing arithmetic, invalid data, percentile ranks, partial failures and sweep behavior. |
| [test_lab.py](test_lab.py) | Exercises the actual CLI, example download, HTTP controls and error responses. |
| [requirements.txt](requirements.txt) | Records the standard-library runtime. |

```mermaid
flowchart LR
    A[JSON trace or example] --> B[Validate stages]
    C[Simulated load sweep] --> B
    B --> D[Token gaps and request times]
    D --> E[Percentiles and deadline counts]
    E --> F[CLI JSON]
    E --> G[Local HTTP API]
    G --> H[Curves and timelines]
    H -->|Change deadlines| G
```
