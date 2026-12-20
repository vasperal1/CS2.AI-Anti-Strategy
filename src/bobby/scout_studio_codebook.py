"""Canonical human labeling rubric for CS2.AI Tactical Studio and Training Packs."""

_GROUPS = (
    ("t", (
        ("default","Default","Spread players to gather information, hold important lanes, and preserve options before choosing a site."),
        ("a_rush","A Rush","Move quickly as a group to overwhelm A before the defenders can set up or rotate."),
        ("b_rush","B Rush","Move quickly as a group to overwhelm B before the defenders can set up or rotate."),
        ("a_split","A Split","Enter A from two or more distinct approaches as part of the same coordinated site hit."),
        ("b_split","B Split","Enter B from two or more distinct approaches as part of the same coordinated site hit."),
        ("five_up_mid","5 Up Mid","Send all five Ts through Mid together to take that space or continue to a site."),
        ("heavy_mid","Heavy Mid","Send a majority of the T team to take or pressure Mid without committing all five."),
        ("lurk","Lurker","A player deliberately stays away from the main group to catch rotations, hold a flank, or time a separate attack."),
        ("fake","Fake","Show convincing pressure at one site to draw defenders away from the actual hit at another site."),
        ("contact","Contact","Advance quietly before committing together on first contact instead of announcing the hit with early utility."),
        ("execute","Execute","Coordinated utility (smokes, flashes, mollies) paired with a timed group entry onto a bombsite."),
        ("support_util","Support Util","Player dedicated to throwing smokes, flashes, or mollies from behind the pack to set up teammates."),
        ("map_control","Map Control","Committing 2–4 players and utility to claim a key area (Mid, Ramp, Banana) before deciding the final site."),
        ("extremity_hold","Extremity Hold","Passive early positioning on map edges to catch and punish CT info pushes before grouping up."),
        ("re_hit","Re-hit","Showing pressure or fighting at one site, pulling back, and hitting that same site again after CTs over-rotate."),
        ("upgrade_hero_buy","Upgrade / Hero Buy","Pistol or force-round setup built around 1–2 upgraded weapons supported by armor/utility teammates."),
    )),
    ("ct", (
        ("standard","Standard","Start with balanced coverage of both bombsites and the main approach lanes rather than concentrating defenders on one site."),
        ("anchor","Anchor","Solo CT defender holding a bombsite who does not rotate immediately off early contact."),
        ("stack_a","Stack A","Assign an unusually large share of defenders to A while retaining some coverage elsewhere."),
        ("stack_b","Stack B","Assign an unusually large share of defenders to B while retaining some coverage elsewhere."),
        ("mid_aggression","Mid Aggression","Take forward fights or push into Mid rather than holding Mid from a conventional defensive position."),
        ("info_push","Info Push","Advance from a defensive position to confirm enemy presence or absence and help teammates make a rotation decision."),
        ("retake","Retake","Regroup after losing a bombsite and attack it together to clear the Ts and recover the bomb."),
        ("gamble_stack","Gamble Stack","Leaving one bombsite completely empty (0 defenders) to place 4–5 CTs on the other site."),
        ("contest_mid","Contest Mid","Committing 2–3 CTs with counter-utility to actively fight for Mid control early."),
        ("counter_util_delay","Counter-Util / Delay","Defensive smokes, mollies, or HEs thrown specifically to stall a T hit or deny map control."),
        ("play_retake","Play Retake","Intentionally conceding site control to keep numbers alive for a coordinated retake."),
        ("fast_rotate","Fast Rotate","Rotating defenders early off first contact or utility before the bomb is spotted."),
        ("flank_late_push","Flank / Late Push","CT pushing through a quiet lane mid-round to clear behind the T pack or gather back-line info."),
    )),
    ("post_plant", (
        ("on_site_hold","On-Site Hold","Majority of living Ts defending directly inside the bombsite."),
        ("off_site_crossfire","Off-Site / Crossfire","Ts playing outside site angles or crossfires to trade off bomb tap/defuse."),
        ("aggressive_post_plant","Aggressive Post-Plant","Ts pushing forward for space or kills instead of playing time."),
    )),
    ("exclusion", (
        ("not_lurk","Not a Lurk","The isolated player selected on this beat was not holding a deliberate lurk role; this exclusion does not apply to the whole execute pack."),
        ("not_rush","Not a Rush","The attack built up or waited rather than making a fast group commitment to a site."),
        ("not_fake","Not a Fake","The apparent decoy pressure was not an intentional attempt to pull defenders off the actual target."),
        ("not_default","Not a Default","The opening was already a committed or coordinated play rather than a spread information setup."),
        ("not_split","Not a Split","The players from separate lanes did not actually converge as part of one coordinated site hit."),
        ("staging_for_split","Staging for Split","Temporarily isolated player is holding/staging to join a split execute, not lurking."),
        ("dry_no_util","Dry / No Util","Play executed without supporting smokes, flashes, or mollies."),
        ("not_gamble","Not a Gamble","Normal reaction rotate based on info, not a pre-round gamble stack."),
        ("mop_up_no_setup","Mop-Up / No Setup","Skip a structured post-plant label when one side has at most one survivor against four or more opponents at the plant."),
    )),
)

STUDIO_CODEBOOK = {key:{"label":label,"category":category,"definition":definition}
                   for category,entries in _GROUPS for key,label,definition in entries}
STUDIO_CODEBOOK["anchor"]["kind"] = "role"


def tags_for(category):
    return frozenset(key for key,entry in STUDIO_CODEBOOK.items() if entry["category"]==category)


def new_codebook():
    return {key:dict(entry) for key,entry in STUDIO_CODEBOOK.items()}



def canonical_tag(tag):
    return "anchor" if isinstance(tag, str) and tag.strip().casefold() == "anchor" else tag


def canonical_annotation_tags(labels, custom_tags):
    labels = [canonical_tag(tag) for tag in labels]
    custom = []
    for tag in custom_tags:
        if canonical_tag(tag) == "anchor":
            labels.append("anchor")
        else:
            custom.append(tag)
    return list(dict.fromkeys(labels)), custom


def add_exported_custom_tags(codebook, tags):
    for tag in tags:
        if not isinstance(tag,str) or not tag or canonical_tag(tag)=="anchor":
            continue
        key=tag
        while key in codebook and codebook[key]["category"]!="custom":
            key="custom:"+key
        codebook[key]={"label":tag,"category":"custom",
                       "definition":"A user-defined Tactical Studio tag without a built-in definition."}
