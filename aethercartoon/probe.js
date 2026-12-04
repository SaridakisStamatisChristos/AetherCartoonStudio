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
    // C6: native camera fromTo clocks use immediateRender:false. A cold seek
    // from 0 to 0 does not initialize them. Match native frame-zero/rewind
    // semantics without dropping that frame or changing the production scene.
    if (cfg.framing && t === 0) tl.totalTime(0.000001, false);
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
  function svgBox(svg, rr, b) {
    var m = svg.getScreenCTM();
    if (!m) return null;
    var points = [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height], [b.x + b.width, b.y + b.height]];
    var xs = [], ys = [];
    points.forEach(function (p) { var q = new DOMPoint(p[0], p[1]).matrixTransform(m); xs.push(q.x); ys.push(q.y); });
    return [Math.min.apply(null, xs) - rr.left, Math.min.apply(null, ys) - rr.top,
      Math.max.apply(null, xs) - Math.min.apply(null, xs), Math.max.apply(null, ys) - Math.min.apply(null, ys)];
  }
  function mechanicalLimbs(svg, rr, p) {
    function region(x, y, w, h) { return svgBox(svg, rr, {x:x, y:y, width:w, height:h}); }
    function joint(j) {
      var xs = [j.root.x, j.joint.x, j.end.x], ys = [j.root.y, j.joint.y, j.end.y];
      return region(Math.min.apply(null, xs)-15, Math.min.apply(null, ys)-15,
        Math.max.apply(null, xs)-Math.min.apply(null, xs)+30, Math.max.apply(null, ys)-Math.min.apply(null, ys)+30);
    }
    var h = p.profile === 'service_automaton' ? [43,35] : [37,32];
    var out = { mechanicalArm: joint(p.arm),
      mechanicalFace: region(p.head.x-h[0]/2-4, p.head.y-h[1]/2-4, h[0]+8, h[1]+8),
      mechanicalEyes: region(p.head.x-9, p.head.y-6, 26, 13),
      mechanicalSmile: region(p.head.x-9, p.head.y, 18, 12),
      mechanicalCheek: region(p.head.x-14, p.head.y-9, 14, 14),
      mechanicalAntenna: region(p.head.x+2, p.head.y-43, 14, 35) };
    if (p.legs.length) { out.mechanicalLegL = joint(p.legs[0]); out.mechanicalLegR = joint(p.legs[1]); }
    else out.mechanicalWheels = region(p.x-45, 247, 90, 47);
    return out;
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
  function limbs(el, rr, foundry) {
    var o = {}, n = 0;
    for (var k in LIMBS) {
      var b = box(el[LIMBS[k]], rr);
      if (b && b[2] > 0 && b[3] > 0) { o[k] = b; n++; }
    }
    // C6: a visible Foundry animal tail is a thin moving appendage just like
    // A9's arm. Include its stroke/AA footprint; legacy pets keep their old basis.
    if (foundry && el.duoi && shown(el.duoi)) {
      var tail = el.duoi, tb = tail.getBBox(), stroke = +tail.getAttribute('stroke-width') || 0;
      if (stroke > 0 && (tb.width > 0 || tb.height > 0)) {
        var pad = stroke/2+1;
        var region = svgBox(tail, rr, {x:tb.x-pad,y:tb.y-pad,width:tb.width+2*pad,height:tb.height+2*pad});
        if (region) { o.petTail = region; n++; }
      }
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
  function mouthGeometry(rig, rr) {
    var el = rig.el.mieng, group = rig.el.momG;
    if (!el || !group || !el.getBBox || !group.getScreenCTM) return {};
    var b = el.getBBox(), m = group.getScreenCTM();
    var upper = rig.el.moiTren;
    var stroke = Math.max(+el.getAttribute('stroke-width') || 0, upper ? +upper.getAttribute('stroke-width') || 0 : 0);
    return m ? { mouth_local: [b.x,b.y,b.width,b.height], mouth_padding: stroke/2+1,
      mouth_matrix: [m.a,m.b,m.c,m.d,m.e-rr.left,m.f-rr.top] } : {};
  }
  function numericTree(value, prefix, out) {
    if (typeof value === 'number' && isFinite(value)) out[prefix] = +value.toFixed(5);
    else if (value && typeof value === 'object') Object.keys(value).forEach(function (k) {
      numericTree(value[k], prefix + '.' + k, out);
    });
    return out;
  }
  // C6 opt-in: native shotBox envelopes transformed at ALL FOUR corners. These
  // are instrumented intent bounds, not evidence that an encoded pixel is visible.
  function framingBounds(entry, rr) {
    var rig = entry.rig, regions = {};
    if (rig && rig.svg && typeof rig.shotBox === 'function') {
      ['face', 'body'].forEach(function (key) {
        try { regions[key] = svgBox(rig.svg, rr, rig.shotBox(key === 'body' ? 'full' : 'face')); }
        catch (e) { regions[key] = null; }
      });
      var boxes = [regions.body];
      ['batL', 'batR', 'chanL', 'chanR'].forEach(function (key) {
        if (rig.el && rig.el[key]) boxes.push(box(rig.el[key], rr));
      });
      boxes = boxes.filter(function (b) { return b && b[2] > 0 && b[3] > 0; });
      if (boxes.length) {
        var x = Math.min.apply(null, boxes.map(function (b) { return b[0]; }));
        var y = Math.min.apply(null, boxes.map(function (b) { return b[1]; }));
        regions.action = [x, y, Math.max.apply(null, boxes.map(function (b) { return b[0]+b[2]; }))-x,
          Math.max.apply(null, boxes.map(function (b) { return b[1]+b[3]; }))-y];
      }
    }
    return {host: hostName(entry.host), visible: shown(entry.host), regions: regions};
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
    if (cfg.framing) {
      out.flatCamera = window.__AETHER_FLAT_CAMERA || null;
      out.timelineDuration = tl.duration();
      out.nativeShots = tl.getChildren(true, false, true).filter(function (c) {
        return c.data && c.data.type === 'character-shot';
      }).map(function (c) {
        var start = c.startTime(), parent = c.parent, depth = 0;
        while (parent && parent !== tl && depth++ < 32) {
          start = parent.startTime() + start / (parent.timeScale() || 1);
          parent = parent.parent;
        }
        if (parent !== tl) throw new Error('native shot timeline ancestry is unavailable');
        return {start:start, duration:c.duration(), kind:c.data.kind, target:c.data.target,
          subjects:(c.data.subjects || []).map(function (rig) { return hostName(rig.host); })};
      });
    }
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
    var mechanical = world && world.actors ? Array.from(world.actors.entries()) : [];
    out.mechanicalRigs = mechanical.map(function (entry) {
      return { host: entry[0], rig: entry[1].actor.definition.id,
        definition: entry[1].actor.definition, selection: null };
    });
    out.foundryRigs = out.foundryRigs.concat(out.mechanicalRigs);
    out.world = world ? { selection: world.selection, definition: world.definition,
      mechanical: mechanical.map(function (entry) { return entry[1].track; }) } : null;
    var cap = document.getElementById('caption');
    out.samples = (cfg.times || []).map(function (t) {
      seek(root, tl, t);
      var rr = root.getBoundingClientRect();
      var chars = seqs.map(function (c) {
        var rig = c.data.rig;
        if (!rig || !rig.el) return { host: null };
        var host = rig.host || rig.svg;
        var foundry = out.foundryRigs.some(function (r) { return r.host === hostName(rig.host); });
        return Object.assign({ host: hostName(rig.host), kind: foundry ? 'foundry' : 'legacy', visible: host ? shown(host) : false,
                 // Hidden teeth/tongue retain old path data and inflate the group's bbox.
                 // Measure the actual mouth outline; keep the group's stable origin.
                 body: box(rig.svg || host, rr), face: box(rig.el.khuon, rr), mouth: box(foundry ? rig.el.mieng || rig.el.momG : rig.el.momG, rr), mouth_origin: origin(rig.el.momG, rr),
                 limbs: limbs(rig.el, rr, foundry),
                 mieng: +(+(rig.s && rig.s.mieng) || 0).toFixed(4), pose: cfg.pose ? pose(rig) : undefined }, foundry ? mouthGeometry(rig, rr) : {});
      });
      var machines = mechanical.map(function (entry) {
        var a = entry[1], p = a.actor.pose(), svg = a.actor.svg;
        var marker = svg.querySelector('[data-anchor="ground"]'), matrix = svg.getScreenCTM();
        var ground = marker && matrix ? new DOMPoint(+marker.getAttribute('cx'), +marker.getAttribute('cy')).matrixTransform(matrix) : null;
        var projected = world.project([a.spot.x, 0, a.spot.z]);
        chars.push({ host: entry[0], kind: 'mechanical', visible: shown(a.host), body: svgBox(svg, rr, svg.getBBox()),
          face: null, mouth: null, mieng: 0, limbs: mechanicalLimbs(svg, rr, p), pose: cfg.pose ? numericTree(p, 'mechanical', {}) : undefined });
        return { host: entry[0], pose: p, spot: { x: a.spot.x, z: a.spot.z },
          ground: ground ? [ground.x, ground.y] : null, projected: [projected.x, projected.y] };
      });
      var sample = { t: t, chars: chars, mechanical: machines,
               caption: cap ? { text: (cap.textContent || '').trim(), opacity: +getComputedStyle(cap).opacity, visible: shown(cap) } : null };
      if (cfg.framing) {
        var frameRigs = (window.__AETHER_FOUNDRY_RIGS || []).filter(function (e) {
          return e.host && e.host.isConnected;
        });
        seqs.forEach(function (seq) {
          var rig = seq.data.rig;
          if (rig && rig.host && rig.host.isConnected && !frameRigs.some(function (e) { return e.rig === rig; })) {
            frameRigs.push({host:rig.host, rig:rig});
          }
        });
        sample.framing = frameRigs.map(function (e) { return framingBounds(e, rr); });
        mechanical.forEach(function (entry) {
          var a = entry[1], b = svgBox(a.actor.svg, rr, a.actor.svg.getBBox());
          sample.framing.push({host: entry[0], visible: shown(a.host), regions: {body:b, action:b}});
        });
        if (sample.caption) sample.caption.box = box(cap, rr);
      }
      return sample;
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
