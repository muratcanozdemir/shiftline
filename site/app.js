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

  const params = new URLSearchParams(location.search);
  const view = {
    position: Math.min(events.length, Math.max(1, Number(params.get("at")) || Math.round(events.length * 0.55))),
    order: params.get("order"),
    show: ["attention", "open", "all"].includes(params.get("show")) ? params.get("show") : "open",
    search: "",
    operator: Object.hasOwn(data.operators, params.get("as")) ? params.get("as") : Object.keys(data.operators)[0],
    timer: null,
  };

  const STORE = "shiftline-operator";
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

  function drawQueue(world) {
    const needle = view.search.trim().toLowerCase();
    const list = [...world.orders.values()]
      .filter((o) => needle
        ? [o.id, o.user, o.restaurant].some((v) => v.toLowerCase().includes(needle))
        : view.show === "all" || (view.show === "open" ? OPEN.includes(o.state) : needsAttention(o)))
      .sort((a, b) => a.since.localeCompare(b.since));
    $("rows").replaceChildren(...list.map((order) => {
      const row = element("tr", undefined, order.id === view.order ? { "aria-current": "true" } : {});
      const pick = element("button", order.id, { type: "button", "data-order": order.id });
      const id = element("td");
      id.append(pick);
      const state = element("td", words(order.state));
      if (order.history.some((e) => e.problem && e.problem !== "duplicate")) {
        state.append(element("span", "has a rejected request", { class: "flag" }));
      }
      if (!mayAct(order)) state.append(element("span", "view only", { class: "flag" }));
      row.append(id, state, element("td", `${minutes(order.since, world.now)} min`, { class: "num" }));
      return row;
    }));
    $("empty").hidden = list.length > 0;
    $("empty").textContent = needle
      ? "No order matches that search at this point in the replay."
      : "Nothing here right now. Move the replay forward or show all orders.";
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

  function nextMoves(order) {
    const list = data.moves
      .filter((m) => m.from === order.state && m.by !== "courier")
      .map((m) => `${WHO[m.by]} can ${CAN[m.kind]}`);
    if (order.state === "accepted" && !order.courier) list.push("A courier on shift can take it");
    if (order.courier && order.leg) {
      for (const step of data.courierSteps) {
        if (step.from === order.leg) list.push(`Courier can ${CAN[step.kind]}`);
      }
    }
    return list.length ? list : ["Nothing. This order is closed."];
  }

  const offered = (order) => data.moves.filter((m) => m.from === order.state && m.by !== "courier");

  const mayAct = (order) => data.operators[view.operator].includes(order.restaurant);
  const mine = (action) => action.operator === view.operator;

  function drawActions(order) {
    /* Rebuilt only when the choices change, so that a button does not vanish under a click. */
    const key = `${view.operator} ${order.id} ${order.state}`;
    if ($("actions").dataset.key === key) return;
    $("actions").dataset.key = key;
    $("reason").value = "";
    const allowed = mayAct(order);
    $("scope").textContent = allowed
      ? `You can act on orders from ${order.restaurant}.`
      : `View only. ${view.operator} is not authorized for ${order.restaurant}.`;
    $("reason-field").hidden = !allowed;
    $("actions").hidden = !allowed;
    const buttons = offered(order).map((move) =>
      element("button", `${RECORD[move.kind]} (${WHO[move.by].toLowerCase()})`, { type: "button", "data-kind": move.kind }));
    $("actions").replaceChildren(...(buttons.length ? buttons : [element("p", "No move is open to a caller now.")]));
  }

  function drawOrder(world) {
    const order = world.orders.get(view.order);
    $("order").hidden = !order;
    $("none").hidden = Boolean(order);
    if (!order) return;
    $("order-title").textContent = `${order.id}, ${words(order.state)}`;
    $("answer").textContent = answer(order);
    const facts = [
      ["Customer", order.user],
      ["Restaurant", order.restaurant],
      ["Courier", order.courier ? `${order.courier}, now ${words(world.couriers[order.courier] || "offline")}` : "none"],
      ["In this state", `${minutes(order.since, world.now)} min`],
    ];
    $("facts").replaceChildren(...facts.map(([name, value]) => {
      const group = element("div");
      group.append(element("dt", name), element("dd", value));
      return group;
    }));
    drawMachine(order);
    drawActions(order);
    $("next").replaceChildren(...nextMoves(order).map((text) => element("li", text)));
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
    $("undo").disabled = !actions.some(mine);
    $("operator").value = view.operator;
    $("clock").value = view.position;
    $("time").textContent = clockTime(world.now);
    $("clock").setAttribute("aria-valuetext", clockTime(world.now));
    $("step").disabled = view.position >= events.length;
    $("play").textContent = view.timer ? "Pause" : "Play";
    drawQueue(world);
    drawOrder(world);
    const query = new URLSearchParams({ at: view.position, show: view.show, as: view.operator });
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
        view.position += 1;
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
    const kind = e.target.dataset.kind;
    if (!kind) return;
    stop();
    actions.push({ operator: view.operator, after: view.position, order: view.order, kind, reason: $("reason").value.trim() });
    save();
    draw();
    $("result").textContent = `Recorded: ${RECORD[kind].toLowerCase()} for ${view.order}.`;
    $("actions").querySelector("button")?.focus();
  });
  $("undo").addEventListener("click", () => {
    const [last] = actions.splice(actions.findLastIndex(mine), 1);
    save();
    draw();
    $("result").textContent = `Removed your entry on ${last.order}.`;
  });
  $("search").addEventListener("input", (e) => { view.search = e.target.value; draw(); });
  document.querySelector(".filters").addEventListener("click", (e) => {
    if (!e.target.dataset.show) return;
    view.show = e.target.dataset.show;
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
