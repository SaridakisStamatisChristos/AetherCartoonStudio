// AetherCartoonStudio A4 DOM probe. Injected into a DISPOSABLE copy of a compiled composition (never the
// evidence itself). It seeks the composition's own GSAP timeline to the requested times, exactly as a frame
// renderer does (timeline.totalTime + clip visibility from data-start/data-duration), and reports, per character
// rig: host element id, rig id, visibility, boxes (composition pixels) of the drawing, face and mouth, the
// mouth-open channel and the numeric pose channels. Results replace the page body as <pre id="aether-probe">.
(function () {
  'use strict';
  function run() {
  var cfg = window.__AETHER_PROBE || { times: [] };
  function hostName(host) {
    return host ? host.id || (host.dataset && host.dataset.name) || null : null;
  }
  function seek(root, tl, t) {
    tl.pause();
    tl.totalTime(t, false);
    var clips = root.querySelectorAll('.clip[data-start]');
    for (var i = 0; i < clips.length; i++) {
      var c = clips[i], s = +c.dataset.start, d = +c.dataset.duration;
      c.style.visibility = t >= s && (!isFinite(d) || t < s + d) ? '' : 'hidden';
    }
  }
  function box(el, rr) {
    if (!el || !el.getBoundingClientRect) return null;
    var r = el.getBoundingClientRect();
    return [+(r.left - rr.left).toFixed(2), +(r.top - rr.top).toFixed(2), +r.width.toFixed(2), +r.height.toFixed(2)];
  }
  // Screen position (composition pixels) of an element's local origin: for the mouth group this follows the head and
  // the camera but not the drawn mouth shape (the rig redraws paths inside it), unlike its bounding box.
  function origin(el, rr) {
    if (!el || !el.getScreenCTM) return null;
    var m = el.getScreenCTM();
    if (!m) return null;
    return [+(m.e - rr.left).toFixed(2), +(m.f - rr.top).toFixed(2)];
  }
  // A9 / NEW-A8-05: boxes of the rig's limb groups (the arm group holds the forearm and hand; the leg group the shin
  // and foot), so the verifier can measure rendered change where a thin limb moves, not diluted over the whole body.
  var LIMBS = { armL: 'batL', armR: 'batR', legL: 'chanL', legR: 'chanR' };
  function limbs(el, rr) {
    var o = {}, n = 0;
    for (var k in LIMBS) {
      var b = box(el[LIMBS[k]], rr);
      if (b && b[2] > 0 && b[3] > 0) { o[k] = b; n++; }
    }
    return n ? o : null;
  }
  function shown(el) {
    for (var e = el; e && e.nodeType === 1; e = e.parentElement) {
      var cs = getComputedStyle(e);
      if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) return false;
    }
    return true;
  }
  function pose(rig) {
    var out = {}, keys = Object.keys(rig.s || {}).sort();
    for (var i = 0; i < keys.length; i++) { var v = rig.s[keys[i]]; if (typeof v === 'number' && isFinite(v)) out[keys[i]] = +v.toFixed(4); }
    return out;
  }
  var out = { ok: true, probe: 1 };
  try {
    var root = document.querySelector('[data-composition-id]');
    if (!root) throw new Error('no element with data-composition-id');
    var id = root.dataset.compositionId, tl = (window.__timelines || {})[id];
    if (!tl) throw new Error('window.__timelines["' + id + '"] is missing');
    out.composition = id;
    out.width = +root.dataset.width || 1920;
    out.height = +root.dataset.height || 1080;
    out.duration = +root.dataset.duration || 0;
    var seqs = tl.getChildren(true, false, true).filter(function (c) { return c.data && c.data.type === 'character-sequence'; });
    out.sequences = seqs.map(function (c) {
      var rig = c.data.rig || {}, base = c.startTime();
      return {
        rig: c.data.character || null,
        host: hostName(rig.host),
        start: +base.toFixed(4),
        steps: (c.data.steps || []).map(function (s) {
          return { name: s.name, start: +(base + s.start).toFixed(4), duration: +(+s.duration || 0).toFixed(4), off: !!s.off,
                   speech: s.speech == null ? null : +(+s.speech).toFixed(4), sound: s.sound || null,
                   cues: s.cues && s.cues.mouthCues ? s.cues.mouthCues.length : (Array.isArray(s.cues) ? s.cues.length : null) };
        })
      };
    });
    // A8 / NEW-A8-04: every rig the composition created on the page (probe_registry.js), with or without steps.
    out.rigs = Array.isArray(window.__AETHER_RIGS) ? window.__AETHER_RIGS.filter(function (r) {
      return r.element && r.element.isConnected && hostName(r.element);
    }).map(function (r) { return { host: hostName(r.element), rig: r.rig }; }) : null;
    out.foundryRigs = (window.__AETHER_FOUNDRY_RIGS || []).filter(function (r) {
      return r.host && hostName(r.host) && r.host.isConnected;
    }).map(function (r) {
      return { host: hostName(r.host), rig: r.rig.publicId || null,
        definition: r.definition, selection: r.selection };
    });
    var world = window.__AETHER_WORLD;
    out.world = world ? { selection: world.selection, definition: world.definition } : null;
    var cap = document.getElementById('caption');
    out.samples = (cfg.times || []).map(function (t) {
      seek(root, tl, t);
      var rr = root.getBoundingClientRect();
      var chars = seqs.map(function (c) {
        var rig = c.data.rig;
        if (!rig || !rig.el) return { host: null };
        var host = rig.host || rig.svg;
        return { host: hostName(rig.host), visible: host ? shown(host) : false,
                 body: box(rig.svg || host, rr), face: box(rig.el.khuon, rr), mouth: box(rig.el.momG, rr), mouth_origin: origin(rig.el.momG, rr),
                 limbs: limbs(rig.el, rr),
                 mieng: +(+(rig.s && rig.s.mieng) || 0).toFixed(4), pose: cfg.pose ? pose(rig) : undefined };
      });
      return { t: t, chars: chars,
               caption: cap ? { text: (cap.textContent || '').trim(), opacity: +getComputedStyle(cap).opacity, visible: shown(cap) } : null };
    });
  } catch (e) {
    out.ok = false;
    out.error = String(e && e.stack || e).slice(0, 2000);
  }
  var pre = document.createElement('pre');
  pre.id = 'aether-probe';
  pre.textContent = JSON.stringify(out);
  document.body.innerHTML = '';
  document.body.appendChild(pre);
  document.title = out.ok ? 'AETHER-PROBE-DONE' : 'AETHER-PROBE-ERROR';
  }
  if (document.readyState === 'complete') run(); else window.addEventListener('load', run);
})();
