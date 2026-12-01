// AetherCartoonStudio A8 rig registry (NEW-A8-04). Injected into the DISPOSABLE probe copy right after the character
// runtime and before the composition's own script: records every character/pet the composition creates on an element
// of the page (host element id + rig id / species), so a cast member with no action steps (no timeline sequence) is
// still seen. The created objects are returned unchanged. If the runtime cannot be wrapped, the list stays empty and
// the verifier falls back to timeline sequences (the A4-A8 behaviour).
(function () {
  'use strict';
  var V = window.VGCharacter;
  window.__AETHER_RIGS = [];
  if (!V) return;
  [['createCharacter', 'id'], ['createPet', 'species']].forEach(function (pair) {
    var name = pair[0], key = pair[1], orig = V[name];
    if (typeof orig !== 'function') return;
    try {
      V[name] = function (host, opts) {
        var made = orig.apply(this, arguments);
        if (host && host.id && host.isConnected) window.__AETHER_RIGS.push({ host: host.id, rig: (opts && opts[key]) || null });
        return made;
      };
    } catch (e) { /* frozen runtime: no registry */ }
  });
})();
