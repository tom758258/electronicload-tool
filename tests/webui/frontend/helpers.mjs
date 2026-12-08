import assert from "node:assert/strict";

// Deferred HTTP replies exercise the actual workbench handlers without a browser.
export class Element {
  constructor() {
    this.children = []; this.events = {}; this.dataset = {};
    this.value = ""; this.textContent = ""; this.disabled = false;
  }
  addEventListener(name, callback) { this.events[name] = callback; }
  setAttribute(name, value) { (this.attributes ??= {})[name] = value; }
  removeAttribute(name) { if (this.attributes) delete this.attributes[name]; }
  hasAttribute(name) { return Object.hasOwn(this.attributes ?? {}, name); }
  replaceChildren(...nodes) { this.children = nodes; }
  append(...nodes) { this.children.push(...nodes); }
  get firstChild() { return this.children[0]; }
  removeChild(node) { this.children.splice(this.children.indexOf(node), 1); }
}
export const limits = { request_bytes: 65536, history: 100, monitor_samples: 5000 };
export const listCapabilities = { min_steps: 2, max_steps: 84, min_slot: 1, max_slot: 7, infinite_repeat: 65536,
  software_sources: { live: ["BUS"], simulate: ["HOLD", "BUS"], "dry-run": ["MANUAL", "BUS", "HOLD", "TIMER", "EXTERNAL"] } };
export const transientCapabilities = { software_sources: { ...listCapabilities.software_sources, live: ["HOLD"] } };
export const capabilityFixture = id => id === "list-editor" ? listCapabilities : id === "transient-setup" ? transientCapabilities : {};
export const tick = () => new Promise(resolve => setImmediate(resolve));
export async function until(predicate) {
  for (let i = 0; i < 100; i++) {
    if (predicate()) return;
    await tick();
  }
  assert.fail("Expected workbench state was not reached");
}
