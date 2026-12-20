# CS2.AI private beta: release checks

The goal is match prep. An IGL should be able to find a recurring opening,
see the utility that matters at that position, and verify it without leaving
the Workbench. A successful parser call is not the same as a successful scout.

## First use and return visit

- On a clean supported Windows x64 machine, extract the complete archive.
  Confirm that launch explains any first-run downloads and opens the local
  Workbench without needing an existing Python installation.
- With no library remembered, choose a folder. Reopen the app: the folder and
  recording list should return with no demo parsing. Select recordings and
  explicitly press Scout. Cancel or refresh the picker without opening demos.
- Confirm that missing folders or moved recordings produce a useful error
  rather than silently replacing the saved selection. Forgetting a folder
  does not delete recordings.

## Scouting and proof

- Select recordings from one team and map. Keep exact duplicates out of the
  denominator and do not assume different recordings are different matches.
- Check both halves of a known replay. Knife and warm-up must not be counted.
  The team’s side is determined from the round. View gun and eco rounds through
  the regulation browser, with the actual equipment category rather than
  an inferred buy decision.
- From the dominant opening, verify a supporting example and any genuinely
  different example in the same viewer. Comparison counts must include
  unclassified rounds, report ties plainly, and not call one round a tendency.
- A useful timed check: identify the most common CT opening, find one
  recorded utility detail, and reach its replay tick in 30 seconds once the
  report has loaded. Record what made the task hard before adding more cards.
- A ten-second snapshot, if present, is a different observation from the
  five-second ranking. A utility release is not proof of detonation or
  effect, and an enemy kill is not proof of who spotted whom first. For flash impacts,
  check the recorded detonation separately from the release, and keep opponents,
  teammates, and self separate. Unavailable effect evidence is not a missed flash.
- Overtime must stay labeled separately; an observed overtime boundary is
  not proof that all overtime rounds were verified.

## Do not infer commercial readiness

A private preview can pass the above locally and still be unready to sell.
Test on clean Windows independently of cloud/browser QA, document the
verified map and recording formats, and verify redistribution rights for
any third-party asset before including it. No billing, public release,
telemetry upload, or automatic sharing is part of this preview.
