/* PRIVATE prototype workbench integration; one positive local replay example. */
(function(root, make) {
  if (typeof module === "object" && module.exports) module.exports = make();
  else root.BobbyPrivateTradeStory = make();
})(globalThis, function() {
  "use strict";
  const renders = new WeakMap();

  function captureFor(report, round) {
    if (report?.real !== true || report.mode !== "regulation" || !round?.nativeRoundId ||
        !round.tradeEvidence || !Array.isArray(report.batch?.captures)) return null;
    const candidates = report.batch.captures.filter(capture => {
      const native = capture.report;
      return native?.mode === "regulation" && native.recording && capture.mapKey === round.mapKey &&
        Array.isArray(native.rounds) && native.rounds.filter(source => source.id === round.id &&
          source.nativeRoundId === round.nativeRoundId && source.source === round.source &&
          source.moments === round.moments && source.tradeEvidence === round.tradeEvidence).length === 1;
    });
    return candidates.length === 1 ? candidates[0] : null;
  }

  function reset(details, content) {
    renders.delete(details);
    details.open = false;
    details.hidden = true;
    content.replaceChildren();
  }

  function readScope(active) {
    const live = active();
    if (!live || !Number.isSafeInteger(live.generation) || (live.side !== "CT" && live.side !== "T")) return null;
    const capture = captureFor(live.report, live.round);
    return capture ? {...live, capture, recording: capture.report.recording} : null;
  }

  function sameScope(first, next) {
    return !!next && first.report === next.report && first.round === next.round &&
      first.side === next.side && first.generation === next.generation && first.capture === next.capture &&
      first.recording === next.recording;
  }

  function render({details, content, active, create, api, jump}) {
    reset(details, content);
    if (typeof api?.collect !== "function" || typeof api?.resolve !== "function") return;
    const scope = readScope(active);
    if (!scope) return;
    const version = {};
    renders.set(details, version);
    const recording = scope.recording;
    const [pair] = api.collect(scope.round, recording, scope.side);
    if (!pair) return;  // No trade status can be inferred from an absent link.

    const seconds = (pair.elapsedTicks / pair.tickRate).toFixed(2).replace(/0+$/,"").replace(/\.$/,"");
    content.append(create("p", "story-proof", scope.side + " teammate responded in " + seconds + " s."));
    const buttons = create("div", "trade-story-actions");
    for (const [which, label, exact] of [
      ["initial", "Initial death", pair.initialPin],
      ["response", "Response", pair.responsePin],
    ]) {
      const button = create("button", "event-link story-action", label + " · tick " + exact.tick);
      button.type = "button";
      button.dataset.tradeEndpoint = which;
      button.dataset.momentId = exact.id;
      button.addEventListener("click", event => {
        const origin = event.currentTarget;
        if (renders.get(details) !== version || !details.open || details.hidden || !origin?.isConnected ||
            !content.contains(origin)) return;
        if (!sameScope(scope, readScope(active))) return;
        // Recheck both moments. Do not jump using an identical tick from a
        // different active capture, nor a replacement object with that tick.
        const latest = api.resolve(scope.round, recording, scope.side, pair.id, which);
        if (latest !== exact) return;
        jump(scope.round, latest, origin);
      });
      buttons.append(button);
    }
    content.append(buttons);
    details.hidden = false;
  }

  return Object.freeze({render, reset});
});
