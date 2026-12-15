"use strict";

const contextGraph = (() => {
  const graph = document.getElementById("context-graph");
  const tip = graph.querySelector('[role="tooltip"]'), dot = graph.querySelector("circle");
  const path = (name, d) => graph.querySelector(`.${name}`).setAttribute("d", d);
  const time = new Intl.DateTimeFormat([], { month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit", second: "2-digit" });
  const percent = new Intl.NumberFormat([], { style: "percent", maximumFractionDigits: 1 });
  let samples = [], selected = 0;

  function read(index, visible = true) {
    selected = index;
    const s = samples[index];
    const stamp = time.format(s.at * 1000);
    const used = `${s.estimated ? "≈" : ""}${s.tokens.toLocaleString()} / ${s.window.toLocaleString()} tokens`;
    const label = `${used} · ${percent.format(s.tokens / s.window)}`;
    graph.setAttribute("aria-valuenow", index);
    graph.setAttribute("aria-valuetext", `${stamp} · ${label}`);
    tip.querySelector("time").textContent = stamp;
    tip.querySelector("b").textContent = label;
    tip.querySelector(".compacted").hidden = !s.compacted_from;
    tip.hidden = !visible;
    path("cursor", visible ? `M${s.x} 3V29` : "");
    dot.setAttribute("cx", s.x);
    dot.setAttribute("cy", s.y);
  }

  function draw() {
    graph.hidden = !samples.length;
    if (graph.hidden) return;
    const start = samples[0].at, span = samples.at(-1).at - start;
    let line = "", marks = "";
    for (const s of samples) {
      s.x = span ? 3 + 144 * (s.at - start) / span : 147;
      s.y = 29 - 26 * Math.min(1, s.tokens / s.window);
      line += line ? `H${s.x}V${s.y}` : `M3 ${s.y}H${s.x}`;
      if (s.compacted_from) marks += `M${s.x} 2V30`;
    }
    path("usage", line);
    path("area", `${line}V29H3Z`);
    path("compactions", marks);
    graph.setAttribute("aria-valuemax", samples.length - 1);
    read(tip.hidden ? samples.length - 1 : selected, !tip.hidden);
  }

  graph.onpointermove = (event) => {
    const rect = graph.getBoundingClientRect();
    const x = 150 * (event.clientX - rect.left) / rect.width;
    let i = samples.length - 1;
    while (i > 0 && samples[i].x > x + 1) i--;
    if (tip.hidden || selected !== i) read(i);
  };
  graph.onfocus = () => read(selected);
  graph.onpointerleave = graph.onblur = () => { if (samples.length) read(samples.length - 1, false); };
  graph.onkeydown = (event) => {
    const last = samples.length - 1;
    if (event.key === "Escape") return graph.blur();
    const next = { ArrowLeft: selected - 1, ArrowRight: selected + 1, Home: 0, End: last }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    read(Math.max(0, Math.min(last, next)));
  };
  return {
    reset(history, windowSize) {
      tip.hidden = true;
      samples = history.map(s => ({ ...s, window: s.window || windowSize })).filter(s => s.window > 0);
      draw();
    },
    add(sample) {
      if (!(sample.window > 0)) return;
      samples.push({ ...sample });
      draw();
    },
  };
})();
