"use strict";

const contextGraph = (() => {
  const graph = document.getElementById("context-graph");
  const tip = graph.querySelector('[role="tooltip"]');
  const capacity = 450;
  const path = (name, d) => graph.querySelector(`.${name}`).setAttribute("d", d);
  const time = new Intl.DateTimeFormat([], { month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit", second: "2-digit" });
  const percent = new Intl.NumberFormat([], { style: "percent", maximumFractionDigits: 1 });
  const samples = [];
  let first = 0, selected = 0;

  function append(sample, fallback) {
    const size = sample.window || fallback;
    if (!(size > 0)) return;
    const last = samples.at(-1);
    if (!sample.compacted_from && last?.tokens === sample.tokens && last.window === size) return;
    samples.push({ ...sample, window: size, number: (last?.number || 0) + 1 });
    if (samples.length > capacity) samples.shift();
    return true;
  }

  function read(index, visible = true) {
    selected = index;
    const s = samples[index];
    const stamp = time.format(s.at * 1000);
    const used = `${s.estimated ? "≈" : ""}${s.tokens.toLocaleString()} / ${s.window.toLocaleString()} tokens`;
    const label = `${used} · ${percent.format(s.tokens / s.window)}`;
    graph.setAttribute("aria-valuenow", s.number);
    graph.setAttribute("aria-valuetext", `#${s.number} · ${stamp} · ${label}`);
    tip.querySelector(".request").textContent = `#${s.number}`;
    tip.querySelector("time").textContent = stamp;
    tip.querySelector("b").textContent = label;
    tip.querySelector(".compacted").hidden = !s.compacted_from;
    tip.hidden = !visible;
    path("cursor", visible ? `M${s.x} 3V29` : "");
    path("point", `M${s.x} ${s.y}h0`);
  }

  function draw() {
    graph.hidden = !samples.length;
    if (graph.hidden) return;
    graph.style.width = `${samples.length}px`;
    const width = graph.clientWidth;
    if (!width) return;
    first = samples.length - width;
    let line = "", marks = "";
    for (let i = first; i < samples.length; i++) {
      const s = samples[i];
      s.x = i - first + 0.5;
      s.y = 29 - 26 * Math.min(1, s.tokens / s.window);
      line += line ? `V${s.y}h1` : `M0 ${s.y}h1`;
      if (s.compacted_from) marks += `M${s.x} 2V30`;
    }
    path("guides", `M0 3H${width}M0 29H${width}`);
    path("usage", line);
    path("area", `${line}V29H0Z`);
    path("compactions", marks);
    graph.setAttribute("aria-valuemin", samples[first].number);
    graph.setAttribute("aria-valuemax", samples.at(-1).number);
    read(tip.hidden ? samples.length - 1 : Math.max(first, selected), !tip.hidden);
  }

  new ResizeObserver(draw).observe(graph);
  graph.onpointermove = (event) => {
    const i = first + Math.floor(event.clientX - graph.getBoundingClientRect().left);
    if (i < first || i >= samples.length) return;
    if (tip.hidden || selected !== i) read(i);
  };
  graph.onfocus = () => read(selected);
  graph.onpointerleave = graph.onblur = () => { if (samples.length) read(samples.length - 1, false); };
  graph.onkeydown = (event) => {
    const last = samples.length - 1;
    if (event.key === "Escape") return graph.blur();
    const next = { ArrowLeft: selected - 1, ArrowRight: selected + 1, Home: first, End: last }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    read(Math.max(first, Math.min(last, next)));
  };
  return {
    reset(history, windowSize) {
      tip.hidden = true;
      samples.length = 0;
      for (const s of history) append(s, windowSize);
      draw();
    },
    add(sample) {
      const count = samples.length;
      if (!append(sample)) return;
      if (!tip.hidden) {
        if (document.activeElement === graph) selected -= Number(count === capacity);
        else selected += samples.length - count;
      }
      draw();
    },
  };
})();
