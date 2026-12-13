/*
 * dc-lite.js: a tiny renderer for the static UI prototype.
 *
 * Each screen keeps its markup in <template id="dc-tpl"> and its logic in
 * <script type="text/x-dc" id="dc-logic"> (a `class Component extends DCLogic`).
 * Supported: {{path}} holes in text and attributes, <template data-for list as>,
 * <template data-if value>, on* event bindings, setState and componentDidMount.
 * This is prototype code only. It is not part of the application.
 */
(function () {
  'use strict';

  var WHOLE = /^\s*\{\{\s*([^}]+?)\s*\}\}\s*$/;
  var HOLE = /\{\{\s*([^}]+?)\s*\}\}/g;

  var queued = false;
  var inst = null;

  function DCLogic(props) {
    this.props = props || {};
    this.state = {};
  }
  DCLogic.prototype.setState = function (patch) {
    var next = typeof patch === 'function' ? patch(this.state, this.props) : patch;
    this.state = Object.assign({}, this.state, next);
    schedule();
  };
  DCLogic.prototype.forceUpdate = function () { schedule(); };

  function literal(path) {
    if (path === 'true') return { v: true };
    if (path === 'false') return { v: false };
    if (path === 'null') return { v: null };
    if (/^-?\d+(\.\d+)?$/.test(path)) return { v: Number(path) };
    var q = path.match(/^(['"])(.*)\1$/);
    if (q) return { v: q[2] };
    return null;
  }

  function resolve(path, scope) {
    path = path.trim();
    var lit = literal(path);
    if (lit) return lit.v;
    var parts = path.split('.');
    var val = scope[parts[0]];
    for (var i = 1; i < parts.length && val != null; i++) val = val[parts[i]];
    return val;
  }

  function interpolate(str, scope) {
    return str.replace(HOLE, function (_, p) {
      var v = resolve(p, scope);
      return v == null || v === false ? '' : String(v);
    });
  }

  function build(src, scope, out) {
    if (src.nodeType === 3) {
      out.appendChild(document.createTextNode(interpolate(src.nodeValue, scope)));
      return;
    }
    if (src.nodeType !== 1) return;

    if (src.localName === 'template' && src.hasAttribute('data-for')) {
      var list = resolve((src.getAttribute('list') || '').replace(/[{}]/g, ''), scope) || [];
      var as = src.getAttribute('as') || 'item';
      list.forEach(function (item, i) {
        var s = Object.create(scope);
        s[as] = item;
        s.$index = i;
        src.content.childNodes.forEach(function (c) { build(c, s, out); });
      });
      return;
    }
    if (src.localName === 'template' && src.hasAttribute('data-if')) {
      var cond = resolve((src.getAttribute('value') || '').replace(/[{}]/g, ''), scope);
      if (cond) src.content.childNodes.forEach(function (c) { build(c, scope, out); });
      return;
    }

    var el = document.createElementNS(src.namespaceURI, src.localName);
    Array.prototype.forEach.call(src.attributes, function (a) {
      var name = a.name;
      if (name.indexOf('hint-') === 0) return;
      var whole = a.value.match(WHOLE);
      if (whole && name.indexOf('on') === 0) {
        var fn = resolve(whole[1], scope);
        if (typeof fn === 'function') el.addEventListener(name.slice(2), fn);
        return;
      }
      if (whole) {
        var v = resolve(whole[1], scope);
        if (name === 'checked') { el.checked = !!v; if (v) el.setAttribute('checked', ''); return; }
        if (v === false || v == null) return;
        el.setAttribute(name, v === true ? '' : String(v));
        return;
      }
      el.setAttribute(name, interpolate(a.value, scope));
    });
    src.childNodes.forEach(function (c) { build(c, scope, el); });
    out.appendChild(el);
  }

  function render() {
    var root = document.getElementById('dc-root');
    var tpl = document.getElementById('dc-tpl');
    var frag = document.createDocumentFragment();
    var scope = inst.renderVals();
    tpl.content.childNodes.forEach(function (c) { build(c, scope, frag); });
    root.replaceChildren(frag);
  }

  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () { queued = false; render(); });
  }

  document.addEventListener('DOMContentLoaded', function () {
    var code = document.getElementById('dc-logic').textContent;
    var Component = new Function('DCLogic', code + '\n;return Component;')(DCLogic);
    inst = new Component({});
    render();
    if (typeof inst.componentDidMount === 'function') inst.componentDidMount();
  });
})();
