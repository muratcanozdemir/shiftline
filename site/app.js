/* The console. Transitions are decided in machine.js. */
"use strict";
(function () {
  const data = window.SHIFTLINE;
  const $ = (id) => document.getElementById(id);
  $("loading").hidden = true;
  if (!data || !data.events.length) {
    $("error").hidden = false;
    return;
  }
  $("desk").hidden = false;

  const events = data.events;
  const OPEN = ["placed", "accepted", "picked_up", "refund_pending"];
  const WHO = { user: "Customer", restaurant: "Restaurant", courier: "Courier" };
  const DID = {
    place: "placed the order", accept: "accepted", deny: "denied the order", cancel: "cancelled",
    send_back: "sent the food back", refund: "refunded", refuse_refund: "refused the refund",
    take_order: "took the order", arrive_restaurant: "arrived at the restaurant",
    pick_up: "picked up the food", arrive_door: "arrived at the door", deliver: "delivered",
  };
  const CAN = {
    accept: "accept it", deny: "deny it", cancel: "cancel it", send_back: "send it back",
    refund: "refund it", refuse_refund: "refuse the refund", take_order: "take it",
    pick_up: "pick up the food", deliver: "deliver it",
    arrive_restaurant: "arrive at the restaurant", arrive_door: "arrive at the door",
  };
  const PROBLEM = {
    illegal_transition: "not allowed at that point",
    wrong_actor: "came from someone who is not on this order",
    duplicate: "repeat of an earlier event",
    late: "arrived too late to count",
  };
  const words = (s) => s.replaceAll("_", " ");
  const clockTime = (iso) => iso.slice(11, 19);

  const PAGE = 25;
  const PLAY_STEP = 10;

  const params = new URLSearchParams(location.search);
  const view = {
    position: Math.min(events.length, Math.max(1, Number(params.get("at")) || Math.round(events.length * 0.55))),
    order: params.get("order"),
    show: ["attention", "open", "all"].includes(params.get("show")) ? params.get("show") : "open",
    search: "",
    operator: Object.hasOwn(data.operators, params.get("as")) ? params.get("as") : Object.keys(data.operators)[0],
    tab: ["summary", "progress", "history"].includes(params.get("tab")) ? params.get("tab") : "summary",
    onlyMine: params.get("mine") !== "no",
    pending: null,
    shown: PAGE,
    timer: null,
  };

  /* Entries point at event numbers, so they are kept per data set. */
  const STORE = `shiftline-operator-${events.length}`;
  let actions = [];
  try {
    actions = JSON.parse(sessionStorage.getItem(STORE)) || [];
  } catch {
    actions = [];
  }
  function save() {
    try {
      sessionStorage.setItem(STORE, JSON.stringify(actions));
    } catch {
      /* Storage is blocked: entries last until the page is closed. */
    }
  }

  const RECORD = {
    cancel: "Cancel the order", send_back: "Send the food back", accept: "Accept the order",
    deny: "Deny the order", refund: "Refund", refuse_refund: "Refuse the refund",
  };

  const minutes = (from, to) => Math.floor((Date.parse(to) - Date.parse(from)) / 60000);
  const needsAttention = (o) => o.state === "refund_pending" || o.history.some((e) => e.problem && e.problem !== "duplicate");

  function element(tag, text, attributes) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    for (const [name, value] of Object.entries(attributes || {})) node.setAttribute(name, value);
    return node;
  }

  const LABEL = { attention: "Needs attention", open: "Open", all: "All" };

  function drawQueue(world) {
    const needle = view.search.trim().toLowerCase();
    const own = [...world.orders.values()].filter((o) => !view.onlyMine || mayAct(o));
    const matches = {
      attention: needsAttention,
      open: (o) => OPEN.includes(o.state),
      all: () => true,
    };
    const list = needle
      ? [...world.orders.values()].filter((o) => [o.id, o.user, o.restaurant].some((v) => v.toLowerCase().includes(needle)))
      : own.filter(matches[view.show]);
    /* Longest waiting first, except in All, where the newest changes are the interesting ones. */
    list.sort((a, b) => (view.show === "all" ? -1 : 1) * a.since.localeCompare(b.since));
    for (const button of document.querySelectorAll("[data-show]")) {
      button.textContent = `${LABEL[button.dataset.show]} (${own.filter(matches[button.dataset.show]).length})`;
    }
    $("more").hidden = list.length <= view.shown;
    $("more").textContent = `Show more (${list.length - view.shown} left)`;
    $("rows").replaceChildren(...list.slice(0, view.shown).map((order) => {
      const row = element("tr", undefined, order.id === view.order ? { "aria-current": "true" } : {});
      const pick = element("button", order.id, { type: "button", "data-order": order.id });
      const id = element("td");
      id.append(pick);
      const state = element("td", words(order.state));
      if (!mayAct(order)) state.append(element("span", "view only", { class: "flag" }));
      row.append(id, state, element("td", `${minutes(order.since, world.now)} min`, { class: "num" }));
      return row;
    }));
    $("empty").hidden = list.length > 0;
    $("empty").textContent = needle
      ? "No order matches that search at this point in the replay."
      : "Nothing here right now. Try All, or include other restaurants.";
    for (const button of document.querySelectorAll("[data-show]")) {
      button.setAttribute("aria-pressed", String(button.dataset.show === view.show));
    }
  }

  const PLACES = {
    placed: [80, 40], accepted: [240, 40], picked_up: [400, 40], delivered: [560, 40],
    denied: [80, 130], cancelled: [80, 210], refund_pending: [400, 130],
    refunded: [320, 210], not_refunded: [480, 210],
  };
  const SVG = "http://www.w3.org/2000/svg";
  function shape(tag, attributes, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function path(from, to) {
    const [x1, y1] = PLACES[from];
    const [x2, y2] = PLACES[to];
    if (y1 === y2) return `M${x1 + 62},${y1} L${x2 - 62},${y2}`;
    if (from === "placed" && to === "cancelled") return `M${x1 - 62},${y1} C0,${y1} 0,${y2} ${x2 - 62},${y2}`;
    const start = y2 > y1 ? y1 + 18 : y1 - 18;
    return `M${x1},${start} L${x2},${y2 > y1 ? y2 - 18 : y2 + 18}`;
  }

  function drawMachine(order) {
    const moved = order.history.filter((e) => !e.problem && e.before !== e.after);
    const visited = new Set(["placed", ...moved.map((e) => e.after)]);
    const taken = new Set(moved.map((e) => `${e.before}>${e.after}`));
    const svg = $("diagram");
    svg.setAttribute("viewBox", "0 0 640 240");
    svg.setAttribute("aria-label", `Order state machine. Now ${words(order.state)}.`);
    const edges = data.moves.map((move) =>
      shape("path", { d: path(move.from, move.to), class: taken.has(`${move.from}>${move.to}`) ? "edge taken" : "edge" }));
    const nodes = data.states.map((state) => {
      const [x, y] = PLACES[state];
      const kind = state === order.state ? "node current" : visited.has(state) ? "node visited" : "node";
      const group = shape("g", { class: kind });
      group.append(shape("rect", { x: x - 62, y: y - 18, width: 124, height: 36, rx: 10 }),
        shape("text", { x, y }, words(state)));
      return group;
    });
    svg.replaceChildren(...edges, ...nodes);
  }

  /* One sentence the operator can read to the caller. */
  function answer(order) {
    const courier = order.courier ? {
      to_pickup: "The courier is on the way to the restaurant.",
      at_restaurant: "The courier is at the restaurant.",
    }[order.leg] : "No courier has taken it yet.";
    return {
      placed: "We are waiting for the restaurant to accept or deny the order.",
      accepted: `The restaurant accepted. ${courier || ""}`,
      picked_up: order.leg === "at_door" ? "The courier is at the door." : "The food is on its way. It can no longer be cancelled.",
      delivered: "The order was delivered. The customer can still send it back.",
      denied: "The restaurant denied the order.",
      cancelled: "The customer cancelled before the restaurant accepted.",
      refund_pending: "We are waiting for the restaurant to decide on a refund.",
      refunded: "The restaurant refunded the order.",
      not_refunded: "The restaurant refused the refund.",
    }[order.state];
  }

  /* What the order is waiting for that this operator cannot record. */
  function waiting(order) {
    const list = mayAct(order)
      ? []
      : offered(order).map((m) => `${WHO[m.by].toLowerCase()} to ${CAN[m.kind]}`);
    if (order.state === "accepted" && !order.courier) list.push("a courier to take it");
    if (order.courier && order.leg) {
      for (const step of data.courierSteps) {
        if (step.from === order.leg) list.push(`the courier to ${CAN[step.kind]}`);
      }
    }
    return list.length ? `Possible next: ${list.join(", or ")}.` : "";
  }

  const offered = (order) => data.moves.filter((m) => m.from === order.state && m.by !== "courier");

  const mayAct = (order) => data.operators[view.operator].includes(order.restaurant);
  const mine = (action) => action.operator === view.operator;

  function drawActions(order) {
    /* Rebuilt only when the choices change, so that a button does not vanish under a click. */
    const key = `${view.operator} ${order.id} ${order.state}`;
    if ($("actions").dataset.key === key) return;
    $("actions").dataset.key = key;
    choose(null);
    const allowed = mayAct(order);
    const moves = allowed ? offered(order) : [];
    $("scope").textContent = !allowed
      ? `View only. ${view.operator} is not authorized for ${order.restaurant}.`
      : moves.length ? "Record for the caller:" : "There is nothing to record for a caller now.";
    $("actions").replaceChildren(...moves.map((move) =>
      element("button", `${RECORD[move.kind]} (${WHO[move.by].toLowerCase()})`, { type: "button", "data-kind": move.kind })));
  }

  /* The reason field appears only once a move has been picked. */
  function choose(kind) {
    view.pending = kind;
    $("confirm").hidden = !kind;
    $("actions").hidden = Boolean(kind);
    $("reason").value = "";
    if (kind) $("record").textContent = `Confirm: ${RECORD[kind].toLowerCase()}`;
  }

  function drawTabs() {
    for (const tab of document.querySelectorAll('[role="tab"]')) {
      const selected = tab.id === `tab-${view.tab}`;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      $(tab.getAttribute("aria-controls")).hidden = !selected;
    }
  }

  function drawOrder(world) {
    const order = world.orders.get(view.order);
    $("order").hidden = !order;
    $("none").hidden = Boolean(order);
    $("desk").classList.toggle("reading", Boolean(order));
    if (!order) return;
    $("order-title").textContent = `${order.id}, ${words(order.state)}`;
    $("answer").textContent = answer(order);
    const facts = [
      ["Customer", order.user],
      ["Restaurant", order.restaurant],
      ["Courier", order.courier ? [order.courier, order.leg && words(order.leg)].filter(Boolean).join(", ") : "none yet"],
      ["In this state", `${minutes(order.since, world.now)} min`],
    ];
    $("facts").replaceChildren(...facts.map(([name, value]) => {
      const group = element("div");
      group.append(element("dt", name), element("dd", value));
      return group;
    }));
    drawMachine(order);
    drawActions(order);
    $("waiting").textContent = waiting(order);
    const refused = order.history.filter((e) => e.problem && e.problem !== "duplicate").length;
    $("tab-history").textContent = refused ? `History (${refused} rejected)` : "History";
    $("history").replaceChildren(...[...order.history].reverse().map((event) => {
      const row = element("tr", undefined, event.problem ? { class: "refused" } : {});
      const by = event.operator ? `${event.operator} for ${event.actor}` : event.actor;
      const reason = event.reason ? ` (${event.reason})` : "";
      const what = event.problem
        ? `Rejected request to ${CAN[event.kind] || words(event.kind)}: ${PROBLEM[event.problem]}, while ${words(event.before || "not placed")}${reason}`
        : `${DID[event.kind][0].toUpperCase()}${DID[event.kind].slice(1)}${reason}`;
      row.append(element("td", clockTime(event.at), { class: "time" }), element("td", by), element("td", what));
      return row;
    }));
  }

  function draw() {
    const world = replayShiftline(data, actions, view.position);
    $("undo").hidden = !actions.some(mine);
    $("mine").checked = view.onlyMine;
    $("operator").value = view.operator;
    $("clock").value = view.position;
    $("time").textContent = clockTime(world.now);
    $("clock").setAttribute("aria-valuetext", clockTime(world.now));
    $("step").disabled = view.position >= events.length;
    $("play").textContent = view.timer ? "Pause" : "Play";
    drawQueue(world);
    drawOrder(world);
    drawTabs();
    const query = new URLSearchParams({ at: view.position, show: view.show, as: view.operator, tab: view.tab, mine: view.onlyMine ? "yes" : "no" });
    if (view.order) query.set("order", view.order);
    if (!view.timer) history.replaceState(null, "", `?${query}`);
  }

  function stop() {
    clearInterval(view.timer);
    view.timer = null;
  }

  $("clock").min = 1;
  $("clock").max = events.length;
  $("clock").addEventListener("input", (e) => { stop(); view.position = Number(e.target.value); draw(); });
  $("step").addEventListener("click", () => { stop(); view.position += 1; draw(); });
  $("play").addEventListener("click", () => {
    if (view.timer) {
      stop();
    } else {
      if (view.position >= events.length) view.position = 1;
      view.timer = setInterval(() => {
        view.position = Math.min(events.length, view.position + PLAY_STEP);
        if (view.position >= events.length) stop();
        draw();
      }, 900);
    }
    draw();
  });
  $("operator").replaceChildren(...Object.entries(data.operators).map(([id, restaurants]) =>
    element("option", `${id} (${restaurants.length} restaurants)`, { value: id })));
  $("operator").addEventListener("change", (e) => {
    view.operator = e.target.value;
    $("result").textContent = "";
    draw();
  });
  $("actions").addEventListener("click", (e) => {
    if (!e.target.dataset.kind) return;
    stop();
    choose(e.target.dataset.kind);
    draw();
    $("reason").focus();
  });
  $("dismiss").addEventListener("click", () => {
    choose(null);
    $("actions").querySelector("button")?.focus();
  });
  $("confirm").addEventListener("submit", (e) => {
    e.preventDefault();
    const kind = view.pending;
    actions.push({ operator: view.operator, after: view.position, order: view.order, kind, reason: $("reason").value.trim() });
    save();
    choose(null);
    draw();
    $("result").textContent = `Recorded: ${RECORD[kind].toLowerCase()} for ${view.order}.`;
    $("undo").focus();
  });
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  for (const [index, tab] of tabs.entries()) {
    const open = () => { view.tab = tab.id.slice(4); draw(); };
    tab.addEventListener("click", open);
    tab.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!step) return;
      const next = tabs[(index + step + tabs.length) % tabs.length];
      next.click();
      next.focus();
    });
  }
  $("mine").addEventListener("change", (e) => { view.onlyMine = e.target.checked; draw(); });
  $("back").addEventListener("click", () => {
    view.order = null;
    $("result").textContent = "";
    draw();
  });
  $("undo").addEventListener("click", () => {
    const [last] = actions.splice(actions.findLastIndex(mine), 1);
    save();
    draw();
    $("result").textContent = `Removed your entry on ${last.order}.`;
  });
  $("search").addEventListener("input", (e) => { view.search = e.target.value; view.shown = PAGE; draw(); });
  $("more").addEventListener("click", () => { view.shown += PAGE; draw(); });
  document.querySelector(".queue .filters").addEventListener("click", (e) => {
    if (!e.target.dataset.show) return;
    view.show = e.target.dataset.show;
    view.shown = PAGE;
    draw();
  });
  $("rows").addEventListener("click", (e) => {
    const id = e.target.dataset.order;
    if (!id) return;
    view.order = id;
    $("result").textContent = "";
    draw();
    document.querySelector(`[data-order="${id}"]`)?.focus();
  });
  draw();
})();
