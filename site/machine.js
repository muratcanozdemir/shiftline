/* Applies the exported tables to recorded events plus what the operator entered.
   It mirrors Engine._try; tests/test_console_rules.py holds the two together. */
"use strict";
(function (root) {
  const SHIFT_KINDS = ["go_online", "go_offline", "take_break", "end_break"];

  function replay(data, actions, count) {
    const orders = new Map();
    const couriers = new Map();
    const courier = (id) => {
      if (!couriers.has(id)) couriers.set(id, { shift: "offline", legs: new Map() });
      return couriers.get(id);
    };

    /* Changes nothing and returns the problem, or applies the event and returns null. */
    function attempt(event) {
      if (SHIFT_KINDS.includes(event.kind)) {
        const who = courier(event.actor);
        const move = data.shift.find((m) => m.from === who.shift && m.kind === event.kind);
        if (!move || who.legs.size) return "illegal_transition";
        who.shift = move.to;
        return null;
      }
      let order = orders.get(event.order);
      if (event.kind === "place") {
        if (order) return "illegal_transition";
        orders.set(event.order, {
          id: event.order, state: "placed", since: event.at, history: [],
          user: event.actor, restaurant: event.restaurant, courier: null, leg: null,
        });
        return null;
      }
      if (!order) return "illegal_transition";
      const move = data.moves.find((m) => m.from === order.state && m.kind === event.kind);
      const enter = (state) => {
        order.state = state;
        order.since = event.at;
      };

      if (event.by !== "courier") {
        if (event.actor !== (event.by === "user" ? order.user : order.restaurant)) return "wrong_actor";
        if (!move) return "illegal_transition";
        enter(move.to);
        if (event.kind === "cancel" && order.courier) {
          courier(order.courier).legs.delete(order.id);
          order.leg = null;
        }
        return null;
      }

      if (event.kind === "take_order") {
        if (order.state !== "accepted" || order.courier) return "illegal_transition";
      } else if (!order.courier) {
        return "illegal_transition";
      } else if (order.courier !== event.actor) {
        return "wrong_actor";
      }
      const who = courier(event.actor);
      const step = data.courierSteps.find((s) => s.from === order.leg && s.kind === event.kind);
      if (who.shift !== "waiting" || !step) return "illegal_transition";
      if (event.kind === "pick_up" || event.kind === "deliver") {
        if (!move) return "illegal_transition";
        enter(move.to);
      }
      order.courier = event.actor;
      order.leg = step.to;
      if (step.to) who.legs.set(order.id, step.to);
      else who.legs.delete(order.id);
      return null;
    }

    function record(event) {
      const before = orders.get(event.order)?.state ?? null;
      /* A repeat is turned away before the tables are consulted, whatever the state. */
      const problem = event.problem === "duplicate" ? "duplicate" : attempt(event);
      orders.get(event.order)?.history.push({ ...event, before, problem });
    }

    function operator(action) {
      const order = orders.get(action.order);
      const move = data.moves.find((m) => m.kind === action.kind && m.by !== "courier");
      if (!order || !move) return;
      /* An operator acts only for orders of the restaurants assigned to them. */
      if (!data.operators[action.operator]?.includes(order.restaurant)) return;
      record({
        at: data.events[action.after - 1].at, kind: action.kind, by: move.by,
        actor: move.by === "user" ? order.user : order.restaurant,
        order: order.id, reason: action.reason || null, operator: action.operator,
      });
    }

    data.events.slice(0, count).forEach((event, index) => {
      record({ ...event, problem: event.problem === "duplicate" ? "duplicate" : null });
      actions.filter((a) => a.after === index + 1).forEach(operator);
    });

    const statuses = {};
    for (const [id, who] of couriers) {
      statuses[id] = [...who.legs.values()].reduce(
        (a, b) => (data.statuses.indexOf(b) > data.statuses.indexOf(a) ? b : a), who.shift);
    }
    return { orders, couriers: statuses, now: data.events[count - 1].at };
  }

  root.replayShiftline = replay;
  if (typeof module !== "undefined") module.exports = replay;
})(globalThis);
