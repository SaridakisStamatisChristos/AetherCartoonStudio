// AetherCartoonStudio A8 rig registry (NEW-A8-04). Injected into the DISPOSABLE probe copy right after the character
// runtime and before the composition's own script: records every character/pet the composition creates on an element
// of the page (host element id + rig id / species), so a cast member with no action steps (no timeline sequence) is
// still seen. The created objects are returned unchanged. If the runtime cannot be wrapped, the list stays empty and
// the verifier falls back to timeline sequences (the A4-A8 behaviour).
(function () {
  'use strict';
  var V = window.VGCharacter;
  window.__AETHER_RIGS = [];
  window.__AETHER_FOUNDRY_RIGS = [];
  // Observe the actual factory return, separately from its generated registry ID.
  // The factory global is assigned by the later local Foundry loader. Its API is
  // frozen, so wrap the global assignment and return every created object intact.
  var foundryAPI;
  Object.defineProperty(window, 'ACEB11Cast', {
    configurable: true,
    get: function () { return foundryAPI; },
    set: function (api) {
      var wrapped = Object.assign({}, api);
      wrapped.create = function (host, name) {
        var made = api.create.apply(api, arguments);
        window.__AETHER_FOUNDRY_RIGS.push({ host: host, rig: made.rig,
          definition: JSON.parse(JSON.stringify(made.definition)),
          selection: made.selection ? JSON.parse(JSON.stringify(made.selection)) : null });
        return made;
      };
      foundryAPI = Object.freeze(wrapped);
    }
  });
  var worldAPI;
  Object.defineProperty(window, 'ACEB117World', {
    configurable: true,
    get: function () { return worldAPI; },
    set: function (api) {
      var wrapped = Object.assign({}, api);
      wrapped.create = function () {
        var world = api.create.apply(api, arguments);
        window.__AETHER_WORLD = world;
        return world;
      };
      worldAPI = Object.freeze(wrapped);
    }
  });
  if (!V) return;
  [['createCharacter', 'id'], ['createPet', 'species']].forEach(function (pair) {
    var name = pair[0], key = pair[1], orig = V[name];
    if (typeof orig !== 'function') return;
    try {
      V[name] = function (host, opts) {
        var made = orig.apply(this, arguments);
        if (host) window.__AETHER_RIGS.push({ element: host, rig: (opts && opts[key]) || null });
        return made;
      };
    } catch (e) { /* frozen runtime: no registry */ }
  });
})();
