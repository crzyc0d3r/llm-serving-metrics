"use strict";

const byId = id => document.getElementById(id);
const first = byId("first"), finish = byId("finish"), rate = byId("rate");
const svg = byId("chart");
let data, selected = 0, version = 0;
const blue = "#2453c4", sea = "#007865";
const statusText = {passed:"On time", late_start:"Late start", late_finish:"Late finish"};

function draw() {
  if (!data) return;
  const w = svg.clientWidth, h = svg.clientHeight;
  const x = n => 25 + (w - 38) * (n - 1) / 15;
  const y = n => h - 27 - n * (h - 41) / 12;
  const path = key => data.sweep.map(d => x(d.offered_rate) + "," + y(d[key])).join(" ");
  const item = data.sweep[Number(rate.value) - 1];
  const mx = x(item.offered_rate);
  const marks = [];
  for (let tick = 0; tick <= 12; tick += 3) {
    marks.push(`<text x="17" y="${y(tick) + 4}" text-anchor="end">${tick}</text>
      <path d="M25 ${y(tick)}H${w-13}" stroke="#d8e2eb"/>`);
  }
  for (let tick = 1; tick <= 16; tick++) {
    if (w < 550 && (tick - 1) % 3) continue;
    marks.push(`<text x="${x(tick)}" y="${h-6}" text-anchor="middle">${tick}</text>`);
  }
  // The blue wedge shows completed replies per second that miss a deadline.
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.innerHTML = `
    <polygon fill="#dce7ff" points="25,${y(0)} ${path("request_rate")} ${x(16)},${y(0)}"/>
    <polygon fill="#c8f0e3" points="25,${y(0)} ${path("goodput")} ${x(16)},${y(0)}"/>
    ${marks.join("")}
    <polyline fill="none" stroke="${blue}" stroke-width="3" points="${path("request_rate")}"/>
    <polyline fill="none" stroke="${sea}" stroke-width="3" stroke-dasharray="7 4" points="${path("goodput")}"/>
    <path stroke="#56657d" stroke-dasharray="3 3" d="M${mx} 6V${y(0)}"/>
    <circle cx="${mx}" cy="${y(item.request_rate)}" r="6" fill="${blue}" stroke="white" stroke-width="2"/>
    <circle cx="${mx}" cy="${y(item.goodput)}" r="5" fill="${sea}" stroke="white" stroke-width="2"/>`;
  byId("loadValue").textContent = item.offered_rate + " req/s";
  byId("readout").innerHTML = `<span>Throughput <b>${item.request_rate.toFixed(2)}</b> /s</span>
    <span>Goodput <b>${item.goodput.toFixed(2)}</b> /s</span>`;
  byId("split").innerHTML = `<strong>${item.passed} of ${item.total} on time</strong>
    ${item.late_start} late starts · ${item.late_finish} late finishes`;
}

function renderSample() {
  const s = data.summary;
  byId("figures").innerHTML = [
    ["Output tokens / s",s.token_rate], ["Throughput / s",s.request_rate],
    ["Goodput / s",s.goodput], ["P95 latency",s.p95_ms + " ms"]
  ].map(([key,value]) => `<span>${key}<b>${value}</b></span>`).join("");
  const maxTime = Math.max(...data.rows.map(r => r.e2el_ms));
  byId("rows").innerHTML = data.rows.map((r, index) => {
    const pos = ms => 1 + 98 * ms / maxTime + "%";
    return `<button data-index="${index}" aria-pressed="${index === selected}">
      Request ${r.id}
      <svg aria-hidden="true">
        <line x1="1%" x2="99%" y1="10" y2="10" stroke="#e8edf2" stroke-width="9"/>
        <line x1="1%" x2="${pos(r.ttft_ms)}" y1="10" y2="10" stroke="#a6bef6" stroke-width="9"/>
        <line x1="${pos(r.ttft_ms)}" x2="${pos(r.e2el_ms)}" y1="10" y2="10" stroke="${sea}" stroke-width="9"/>
        ${r.tokens_ms.map(t => `<line x1="${pos(t-r.sent_ms)}" x2="${pos(t-r.sent_ms)}" y1="1" y2="19" stroke="#152947" stroke-width="3"/>`).join("")}
      </svg>
      <span>${r.e2el_ms} ms</span>
      <span class="${r.status === "passed" ? "passed" : "late"}">${statusText[r.status]}</span>
    </button>`;
  }).join("");
  inspect();
}

function inspect() {
  const r = data.rows[selected];
  document.querySelectorAll("#rows button").forEach((el, i) =>
    el.setAttribute("aria-pressed", i === selected));
  const network = r.ttft_ms - r.queue_ms - r.prefill_ms;
  byId("detail").innerHTML = `
    <p><b>Request ${r.id}</b> · ${r.input_tokens} input tokens · ${r.output_tokens} output tokens</p>
    <p>The first token took <b>${r.ttft_ms} ms</b> (blue). That includes ${r.queue_ms} ms in the queue,
    ${r.prefill_ms} ms for prefill and ${network} ms in transit.</p>
    <p>Each tick marks a token. The gaps were <b>${r.itl_ms.join(", ")} ms</b>,
    averaging ${r.tpot_ms} ms per token after the first. Streaming took
    ${r.e2el_ms-r.ttft_ms} ms (green), for a total of ${r.e2el_ms} ms.</p>`;
}

async function refresh() {
  const id = ++version;
  byId("firstValue").textContent = first.value + " ms";
  byId("finishValue").textContent = finish.value + " ms";
  try {
    const result = await fetch(`/api?first=${first.value}&finish=${finish.value}`);
    if (!result.ok) throw Error();
    const next = await result.json();
    if (id !== version) return;
    data = next;
    draw();
    renderSample();
    byId("error").textContent = "";
  } catch {
    if (id === version) byId("error").textContent =
      "Results could not refresh. Check the local server and reload before using these values.";
  }
}

byId("rows").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  selected = Number(button.dataset.index);
  inspect();
});
svg.addEventListener("click", event => {
  const dx = event.clientX - svg.getBoundingClientRect().left - 25;
  rate.value = Math.round(1 + dx * 15 / (svg.clientWidth - 38));
  draw();
});
byId("reset").addEventListener("click", () => {
  for (const input of [first,finish,rate]) input.value = input.defaultValue;
  selected = 0;
  refresh();
});
for (const input of [first,finish]) input.addEventListener("input", refresh);
rate.addEventListener("input", draw);
new ResizeObserver(draw).observe(svg);
refresh();
