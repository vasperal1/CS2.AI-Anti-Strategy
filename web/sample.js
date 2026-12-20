/* Fictional, manually authored Bobby viewer fixture. No demo was parsed.
 * Coordinates are normalized on a schematic (not CS2 world units).
 * Every round is Team A's historical CT pistol, including second halves.
 */
(() => {
    const names = {rook: "Rook", nova: "Nova", sage: "Sage", mink: "Mink", ash: "Ash", kite: "Kite"};
    const p = (id, x, y) => ({id, label: names[id], side: "CT", x, y});
    const m = (id, label, time, tick, players) => ({id, label, time, tick, players});
    const u = (item, player, position, bought, carried, thrown, moment) =>
        ({item, player, position, bought, carried, thrown, moment});

    window.BOBBY_SAMPLE = {
        team: "Team A",
        map: "Dust II",
        rounds: [
            {
                id: "match-1-r1", match: "Match 1", round: 1,
                setup: "2 A / 1 Mid / 2 B", known: true,
                summary: "Rook and Nova settled at B; Sage held Mid. Mink and Ash settled on A. The earlier Mid crossing is not an extra Mid hold.",
                utility: [
                    u("Smoke", "Rook", "B anchor", true, true, true, "m1-utility"),
                    u("Flashbang", "Mink", "A Long", true, true, false, "m1-settled"),
                    u("HE grenade", "Sage", "Mid support", false, true, true, "m1-mid-utility"),
                ],
                moments: [
                    m("m1-freeze", "Freeze time ends", "0:00", 110872,
                        [p("rook", 54, 67), p("nova", 52, 71), p("sage", 56, 73), p("mink", 60, 66), p("ash", 62, 71)]),
                    m("m1-cross", "Crossing Mid, not holding", "0:04", 111128,
                        [p("rook", 47, 48), p("nova", 42, 46), p("sage", 52, 49), p("mink", 77, 49), p("ash", 68, 47)]),
                    m("m1-settled", "Reviewed settled setup", "0:10", 111512,
                        [p("rook", 24, 24), p("nova", 30, 29), p("sage", 52, 43), p("mink", 84, 40), p("ash", 72, 24)]),
                    m("m1-utility", "Rook's B smoke release", "0:11", 111576,
                        [p("rook", 25, 24), p("nova", 30, 30), p("sage", 52, 44), p("mink", 84, 41), p("ash", 73, 24)]),
                    m("m1-mid-utility", "Sage's Mid HE release", "0:12", 111640,
                        [p("rook", 25, 25), p("nova", 31, 30), p("sage", 51, 44), p("mink", 83, 41), p("ash", 74, 24)]),
                ],
            },
            {
                id: "match-2-r13", match: "Match 2", round: 13,
                setup: "2 A / 1 Mid / 2 B", known: true,
                summary: "Team A is CT after the side swap. The settled split matches Match 1. Unlike Match 1, Rook carried a B smoke but did not throw it in the reviewed opening.",
                utility: [
                    u("Smoke", "Rook", "B anchor", true, true, false, "m2-settled"),
                    u("Flashbang", "Ash", "A site", true, true, true, "m2-utility"),
                ],
                moments: [
                    m("m2-freeze", "Second-half freeze ends", "0:00", 231872,
                        [p("rook", 53, 68), p("nova", 55, 71), p("sage", 57, 72), p("mink", 62, 66), p("ash", 64, 70)]),
                    m("m2-cross", "B pair moving through Mid", "0:04", 232128,
                        [p("rook", 44, 46), p("nova", 40, 45), p("sage", 51, 45), p("mink", 77, 47), p("ash", 70, 42)]),
                    m("m2-settled", "Reviewed settled setup", "0:10", 232512,
                        [p("rook", 25, 25), p("nova", 30, 25), p("sage", 49, 43), p("mink", 84, 42), p("ash", 73, 25)]),
                    m("m2-utility", "A-site flash release", "0:12", 232640,
                        [p("rook", 26, 25), p("nova", 31, 25), p("sage", 49, 42), p("mink", 83, 42), p("ash", 74, 26)]),
                ],
            },
            {
                id: "match-3-r1", match: "Match 3", round: 1,
                setup: "3 A / 1 Mid / 1 B", known: true,
                summary: "Exception: Rook held B alone. Kite crossed Mid early but settled on A with Mink and Ash. Sage was the only settled Mid player.",
                utility: [
                    u("Flashbang", "Kite", "A support", true, true, true, "m3-utility"),
                    u("Smoke", "Rook", "B anchor", true, true, false, "m3-settled"),
                ],
                moments: [
                    m("m3-freeze", "Freeze time ends", "0:00", 112872,
                        [p("rook", 53, 65), p("kite", 55, 72), p("sage", 57, 70), p("mink", 63, 66), p("ash", 63, 72)]),
                    m("m3-cross", "Kite crosses Mid toward A", "0:04", 113128,
                        [p("rook", 40, 44), p("kite", 51, 48), p("sage", 48, 47), p("mink", 76, 46), p("ash", 71, 47)]),
                    m("m3-settled", "Exception: one settled B player", "0:10", 113512,
                        [p("rook", 26, 25), p("kite", 68, 33), p("sage", 50, 42), p("mink", 84, 42), p("ash", 73, 24)]),
                    m("m3-utility", "Kite's A-support flash release", "0:12", 113640,
                        [p("rook", 25, 25), p("kite", 69, 32), p("sage", 50, 43), p("mink", 85, 42), p("ash", 73, 25)]),
                ],
            },
            {
                id: "match-4-r13", match: "Match 4", round: 13,
                setup: "Unknown", known: false,
                summary: "Only two CT tracks survive in the opening. One verified smoke carry is visible, but there is no complete setup or throw record.",
                utility: [
                    u("Smoke", "Rook", "B side, role unverified", null, true, null, "m4-partial"),
                ],
                moments: [
                    m("m4-freeze", "Freeze ends; capture is partial", "0:00", 233872,
                        [p("rook", 52, 68), p("ash", 63, 70)]),
                    m("m4-partial", "Partial traces; setup unknown", "0:10", 234512,
                        [p("rook", 26, 25), p("ash", 74, 25)]),
                ],
            },
        ],
    };
})();
