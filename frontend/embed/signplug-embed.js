/*
 * Drop-in helper for the signing widget (widget.html). Plain JavaScript, no build step.
 *
 *   <div id="sign"></div>
 *   <script src="signplug-embed.js"></script>
 *   <script>
 *     const w = SignPlug.mount('#sign', { src: 'https://YOUR-HOST/widget.html', text: 'Good morning teacher' });
 *     w.on('done', () => console.log('finished'));
 *     w.sign('Where is the hospital?');
 *   </script>
 *
 * Options: src (required), text, input (false hides the text box), controls (false hides
 * the transport), speed (0.25, 0.5, 1, 1.5, 2), theme ('light'|'dark'), clear (true for a
 * transparent background), orbit (true lets the viewer drag the camera), height, title.
 */
(function (global) {
  'use strict';

  function mount(target, opts) {
    var host = typeof target === 'string' ? document.querySelector(target) : target;
    if (!host) throw new Error('SignPlug.mount: target not found');
    if (!opts || !opts.src) throw new Error('SignPlug.mount: options.src is required');

    var url = new URL(opts.src, location.href);
    if (opts.text) url.searchParams.set('text', opts.text);
    if (opts.input === false) url.searchParams.set('input', '0');
    if (opts.controls === false) url.searchParams.set('controls', '0');
    if (opts.speed) url.searchParams.set('speed', String(opts.speed));
    if (opts.theme) url.searchParams.set('theme', opts.theme);
    if (opts.clear) url.searchParams.set('bg', 'clear');
    if (opts.orbit) url.searchParams.set('orbit', '1');

    var frame = document.createElement('iframe');
    frame.src = url.toString();
    frame.title = opts.title || 'Indian Sign Language avatar';
    frame.loading = 'lazy';
    frame.style.cssText = 'width:100%;border:0;height:' + (opts.height || '460px');
    frame.allow = 'autoplay';
    host.appendChild(frame);

    var listeners = {};
    var ready = false;
    var pending = [];
    var origin = url.origin;

    function post(msg) {
      msg.source = 'signplug-host';
      if (!ready) { pending.push(msg); return; }
      frame.contentWindow.postMessage(msg, origin);
    }

    function onMessage(e) {
      if (e.source !== frame.contentWindow || e.origin !== origin) return;
      var d = e.data;
      if (!d || d.source !== 'signplug') return;
      if (d.type === 'ready') {
        ready = true;
        pending.splice(0).forEach(function (m) { frame.contentWindow.postMessage(m, origin); });
      }
      (listeners[d.type] || []).forEach(function (fn) { fn(d); });
    }
    window.addEventListener('message', onMessage);

    return {
      sign: function (text) { post({ type: 'sign', text: String(text) }); },
      play: function () { post({ type: 'play' }); },
      pause: function () { post({ type: 'pause' }); },
      replay: function () { post({ type: 'replay' }); },
      setSpeed: function (n) { post({ type: 'speed', speed: n }); },
      /** Events: ready, start, done, unsupported, error. */
      on: function (type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
      destroy: function () { window.removeEventListener('message', onMessage); frame.remove(); },
      frame: frame,
    };
  }

  global.SignPlug = { mount: mount };
})(window);
