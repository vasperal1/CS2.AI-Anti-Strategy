# Training Pack v2 agent contract, explicit revision 1

This is a candidate-label contract, not a request for the agent to author telemetry or approval. Export evidence and the referenced canonical file separately; only use an approved extension for custom tags. The canonical rubric is `rubrics/training_pack_v2_codebook.json`. `provenance.rubric_sha256` identifies the exact UTF-8 artifact bytes, including its final LF; do not regenerate the content from the submitted labels. Inline legacy codebooks remain input-only. The packaged runtime copy is checked byte for byte against the root canonical file.

Minimal envelope and example request body (the digest value below is only a placeholder):

```json
{
  "format": "cs2ai-studio-training-v2",
  "schema_revision": 1,
  "evidence_version": 2,
  "provenance": {
    "rubric": "rubrics/training_pack_v2_codebook.json",
    "rubric_sha256": "<canonical file SHA-256>"
  },
  "rounds": [
    {
      "demo": "Demo-1",
      "map_name": "de_mirage",
      "round_number": 13,
      "replay_mode": "pistols",
      "verdict_status": "inferred",
      "confidence": 0.82,
      "evidence_ticks": [96843, 97297],
      "round_verdict": {
        "T": {
          "primary_tactic": "a_split",
          "summary_note": "Two Ramp and three Palace converge at A."
        }
      },
      "annotations": [
        {
          "tick": 97297,
          "side": "T",
          "beat": "commit_execute",
          "labels": ["a_split"],
          "players": ["Player-6", "Player-7"]
        }
      ]
    }
  ]
}
```

Use the exact replay mode, recording identity, alias roster and integer demo ticks supplied with that input. Carry over the supplied verified recording ID or authorized local identity reference when one is available, not a guessed identity. An anonymized alias alone remains unlinked. Round 13 sides come from that round, never Round 1. Label only facts you can back with evidence; omit an unsubstantiated side call and use `unverified` when abstaining. Never write `review_status`, replace `evidence`, or claim `verified` as an agent. The server stores review separately and an authorized human uses Studio to attest the exact submitted round membership; a confidence score at or above 0.85 is not verification.

`first_damage` is the first enemy HP loss (including a one-HP smoke impact); it is not the tactical start time. `first_gun_contact` is first opposition ballistic impact or a utility-caused enemy kill. It is classified as `ballistic` or `lethal_utility`. All qualifying events at the first tick remain grouped and individually attributed; if both kinds occur at that exact tick the summary kind is deterministically ballistic. Missing authoritative streams do not license copying legacy `first_contact`; use unknown. Never infer a specific ignition from throw/detonation noise: `inferno_startburn` is the sole fire evidence; zero only confirms absence with a complete `none_observed` listener. In partial and unavailable streams it is only a captured count.

Don't send empty stroke arrays or unsupported tags. Omit raw prose and handles from legacy machine output, and convert route data only when it maps deterministically. Format UTF-8, two-space indentation, LF. For explicitly dead players only, the state projection retains player, side, false liveness and available last place/balance; it lists absent fields at the applicable snapshot header and does not label disconnects dead. Studio's live replay UI and saved drawings are not rewritten.

Candidate dry runs are not production runs. Dust 2 and Mirage v1 native callout tables support disposable checks only; Anubis and Cache are unmapped and Inferno/Nuke are unattested. A pinned reviewed polygon revision plus separate human review is required for production. Keep R1/R13 from a recording together for train/eval and never promote candidates from a test database.

