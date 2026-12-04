// Studio data-only ingress. Actual directing/framing remains the pinned ACE SDK.
(function () {
  'use strict';
  window.AetherFlatCamera = Object.freeze({conversation: function (runtime, config, entries, options) {
    if (config.schema_version !== 1 || config.turns.length !== entries.length ||
        typeof runtime.conversation !== 'function') throw Error('FLAT_BRIDGE_TURN_MAPPING_CHANGED');
    var rigs = new Map();
    entries.forEach(function (entry, i) {
      entry = Array.isArray(entry) ? entry : entry.turn;
      if (!Array.isArray(entry) || !entry[0] || !entry[0].host ||
          (config.turns[i].narrator ? entry[0].host.isConnected : entry[0].host.id !== config.turns[i].who))
        throw Error('FLAT_BRIDGE_ACTOR_MAPPING_CHANGED');
      rigs.set(config.turns[i].who, entry[0]);
    });
    (window.__AETHER_FOUNDRY_RIGS || []).forEach(function (row) { rigs.set(row.host.id, row.rig); });
    var restored = entries.map(function (entry, i) {
      var row = config.turns[i];
      if (!Object.prototype.hasOwnProperty.call(row, 'shot')) return entry;
      entry = Array.isArray(entry) ? entry : entry.turn;
      var hint = row.shot;
      if (Array.isArray(hint)) hint = hint.map(function (name) {
        var rig = rigs.get(name);
        if (!rig || !rig.host.isConnected || typeof rig.shotBox !== 'function') throw Error('FLAT_BRIDGE_TARGET_UNAVAILABLE');
        return rig;
      });
      else if (hint !== false && !['face', 'chest', 'full', 'wide'].includes(hint)) throw Error('FLAT_BRIDGE_UNSAFE_HINT');
      return {turn: entry, shot: hint};
    });
    if (config.camera) {
      if (!options.camera || Array.isArray(options.camera)) throw Error('FLAT_BRIDGE_CAMERA_OPTIONS_UNAVAILABLE');
      options = Object.assign({}, options, {camera:Object.assign({},options.camera,config.camera)});
    }
    var result = runtime.conversation(restored, options);
    if (result.turns.length !== config.turns.length) throw Error('FLAT_BRIDGE_MEASURED_TURN_MAPPING_CHANGED');
    window.__AETHER_FLAT_CAMERA = {schema_version: 1, turns: result.turns.map(function (turn, i) {
      return {who:config.turns[i].who, start:turn.start, end:turn.end};
    })};
    return result;
  }});
})();
