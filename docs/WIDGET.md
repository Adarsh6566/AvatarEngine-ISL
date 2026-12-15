# Embeddable signing widget

`frontend/widget.html` is a small signing player meant to be placed in another page inside an `<iframe>`.
It is a separate page: `learn.html` is unchanged in behaviour. The widget plays the same SMPL-X bakes and uses the
same translator (`translateToSigns`, with the exact matcher as the fallback) as the student app.

## Use

Plain iframe:

```html
<iframe src="https://YOUR-HOST/widget.html?text=Good%20morning%20teacher"
        style="width:100%;height:460px;border:0" title="Indian Sign Language avatar"></iframe>
```

With the helper `frontend/embed/signplug-embed.js` (copy it to your site; it is not part of the Vite build):

```html
<div id="sign"></div>
<script src="signplug-embed.js"></script>
<script>
  const w = SignPlug.mount('#sign', { src: 'https://YOUR-HOST/widget.html', text: 'Hello' });
  w.on('done', () => console.log('finished'));
  w.sign('Where is the hospital?');
</script>
```

## Query options (all optional)

`text` phrase on load, `input=0` hide the text box, `controls=0` hide transport, `speed` (0.25, 0.5, 1, 1.5, 2),
`theme=light|dark`, `bg=clear` transparent background, `orbit=1` allow dragging the camera (off by default so the
frame does not capture scrolling on the host page).

## Messages

From the widget (`source: 'signplug'`): `ready {signs}`, `start {glosses}`, `done {glosses}`, `unsupported {text}`,
`error {message}`. To the widget (must come from the parent window, `source: 'signplug-host'`):
`sign {text}`, `play`, `pause`, `replay`, `speed {speed}`.

## Limits (state these if the widget is shown to others)

- Phrases over 500 characters are cut. Words with no sign are not shown; the widget reports `unsupported` only when
  nothing at all can be signed.
- The Sign Training Studio's own signs are not loaded into the widget.
- Every sign is unverified by an ISL expert, as everywhere else in the project.
- The host page must be able to reach the widget's origin; the gloss service is used if it answers `/health`,
  otherwise the exact matcher.

## Comparison with SignPlug (ICVGIP 2026 project page)

| SignPlug feature | Here |
|---|---|
| Sentence to ISL gloss with an LLM | Yes, with a rules-first semantic check (more cautious than theirs) |
| Gloss pose dictionary from monocular dictionary video | Yes (canonical signs from clips; 61 signs) |
| CPU-only SMPL-X avatar in the browser | Yes (baked GLB, standard skinning) |
| Embeddable widget for web pages | **Added** (this file) |
| Playback and scrubbing controls | Speed and replay existed; scrubbing and frame-stepping **added** |
| SLERP transitions between glosses | Prototyped (M2 series), flag OFF: the candidates failed their guards |
| Sparse manual keypose correction tool (Gizmo) | **Not built**; the Studio averages takes instead of hand-correcting poses |
| Study with Deaf signers; retrieval-based evaluation | **Not done**; needs people and a video-embedding model |
| Non-manual markers, context-dependent signs | Not built (also future work there) |
| Real-time latency table | Not measured for this app |
