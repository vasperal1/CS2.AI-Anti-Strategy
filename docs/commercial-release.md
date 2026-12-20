# CS2.AI: what has to be true before charging $10/month

**Decision: free, invite-only local preview first. Do not take payments yet.**
Sell CS2.AI's scouting workflow, not access to someone else's demo library or
assets. The proposed first paid tier is **$10/month for the team library,
verified CT pistol setup and utility, and replay evidence**. This is a product
hypothesis, not a live offer, pricing decision, or legal sign-off.

## What can go into a private beta now

- Share the original software, original schematic, and visibly synthetic sample
  with a small group Jack invites. No account, card, cloud upload, scraping,
  remote telemetry, or claim that the sample represents a real team.
- Let testers process demos and exports they are authorized to use, **on their
  own machine**. Keep the operator's data local, separate by library, and
  under their control. Request consent before receiving a real demo, database,
  screenshot, player identifier, or crash log. Don't copy team voice/chat.
- Distribute a versioned source/static preview archive first. Use user-installed
  Python and make optional parser installs explicit rather than bundling native
  wheels, a Python runtime, or proprietary game art. Advertise only the
  supported input-to-result paths that pass release testing.
- Ask participants whether they can check a finding in replay faster than
  their normal workflow. Compare both time and corrections; don't treat interest
  in a mockup as willingness to pay.

## Paid launch gates

| Gate | Required evidence before opening checkout |
| --- | --- |
| **Rights and branding** | Jack has authority to distribute CS2.AI's own code, copy, schematic, and fixtures; settle product name/domain, unaffiliated branding and distribution terms. Have counsel review the exact paid local-file workflow for Valve and any league/platform sources. If a plan relies on a protected asset, demo/archive rights, commercial API, or license exception, obtain explicit applicable permission or remove that dependency. Keep a source/rights register. |
| **Repeatable match workflow** | On a clean target Windows PC, at least five authorized Dust II maps across two teams/sources go through import → team and duplicate review → CT pistol count → click-to-replay. Cover T-first and CT-first halves, duplicate recordings of the same played map, one missing opening and one callout ambiguity. No duplicate vote, no false negative on missing coverage, correct ticks/clock, distinct bought/carried/thrown evidence. Manually review the pilot's findings with players/coaches before calling the workflow reliable. |
| **Packaging / software licenses** | Approve the exact archive and record hashes, versions, resolved dependencies and license/notice files per platform. Do not freeze wheels/Python/browser runtimes until their bundled code and native dependencies are inventoried. Keep sample play data and imported files outside the release archive. Inspect the built artifact, not just the tree. See [Third-party notices](../THIRD_PARTY_NOTICES.md). |
| **Data protection / support** | Document where local files, exports, and backups live; prove predictable import limits, clear failure, export and delete/reset. Make retention explicit. Keep IDs and replay metadata off support logs by default; obtain approval before receiving diagnostics. Provide a support contact, contact response expectations, update path, and a recovery route. If hosting is proposed later, prove cross-team isolation, authorization and deletion before accepting uploads. |
| **Recurring billing** | Choose legal seller, sales territories, tax/refund policy and who handles support. Show price, cadence, renewal, cancellation and any access-end policy before collecting billing information. Obtain affirmative consent, provide receipts and a simple way to stop renewal. Prefer provider-hosted checkout and self-service cancel over handling card data. In provider test mode, verify success, failed payment, duplicate/reordered events, cancellation, resubscription and refunds before enabling live billing; do not revoke or delete local data on billing failure. |
| **Business test** | Suggested pilot decision: three players/coaches from at least two teams use it on their own eligible matches, can independently check evidence, and report time saved; ask about willingness to pay after the trial. Log support time and operating costs before assuming a $10 subscription is sustainable. |

## Verified boundaries vs. unresolved questions

- **Valve game assets:** the [Steam Subscriber Agreement, §2](https://store.steampowered.com/subscriber_agreement/#2)
  generally grants personal, non-commercial use except where applicable terms
  permit otherwise. The [cs2-toolkit assets notice](https://github.com/Starfie1d1272/cs2-toolkit/blob/main/ASSETS-NOTICE.md)
  and [Awpy-data's license section](https://github.com/pnxenopoulos/awpy-data#license)
  explicitly separate permissive software licensing from Valve-extracted
  assets. No permission was verified for CS2.AI to bundle or host official
  radar art, icons, hulls, nav meshes or map archives. A local user-supplied asset
  path is a product option to review, not proof of commercial permission.
- **Match sources:** [FACEIT service terms, §§34.2 and 36.1](https://www.faceit.com/en/terms)
  default to personal/non-commercial use; the [FACEIT Downloads API guide](https://docs.faceit.com/getting-started/Guides/download-api/)
  describes signed URLs and an access application. Do not scrape, build a shared
  demo catalogue, or assume paid use of a user-provided FACEIT export is cleared.
  Repositories and public download links do not by themselves settle Valve,
  league, tournament organizer, player, or broadcaster rights. The public replays
  used for research are not release fixtures.
- **Recurring payment:** [15 U.S.C. §8403 (ROSCA)](https://www.govinfo.gov/link/uscode/15/8403)
  sets a U.S. baseline for online negative-option transactions: disclose material
  terms before taking billing information, get informed consent, and offer a
  straightforward way to stop charges. [Stripe's configuration guide](https://docs.stripe.com/customer-management/configure-portal)
  is one example of a provider-hosted cancellation path, not a provider choice.
  Applicable state, international, tax, privacy and age terms still need review.
- **Not done here:** no billing/provider account, transaction, publishing,
  permissions request, customer testing, or legal clearance. Technical tests
  don't decide data rights. This is a release checklist, not legal advice.
