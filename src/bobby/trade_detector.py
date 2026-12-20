"""PRIVATE QA: deterministic CS2 replay trade evidence, not KAST or intent."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from bobby.scout_contacts import _stable_rows
from bobby.scout_extract import SUPPORTED_MAPS


RULE = 'bobby.trade.same_round.strictly_later.5s.v1'
_SOURCE = 'player_death'
_TICK_LIMIT = 2**53 - 1
_SHA = re.compile(r'[a-f0-9]{64}\Z')
_ID = re.compile(r'[A-Za-z0-9_-]{1,96}\Z')
_SIDES = {2:'T',3:'CT','T':'T','CT':'CT'}
_MAX_SOURCE_ROWS = 10000
_MAX_ROUND_ROWS = 128


def _int(value, minimum=0, maximum=_TICK_LIMIT):
    return type(value) is int and minimum <= value <= maximum


def _actor(value):
    if type(value) is int and value > 0:
        value = str(value)
    return value if type(value) is str and value not in ('0','None') and _ID.fullmatch(value) else None


def _side(value):
    return _SIDES.get(value) if type(value) in (str, int, float) else None


@dataclass(frozen=True, slots=True)
class DeathCoverage:
    """Optional trusted producer attestation, never inferred from table presence.

    The producer must establish a continuous interval of native `player_death`
    coverage (including score tick if requested). If that capability is absent,
    omit this argument; genuine pairs still work but negatives remain unknown.
    """
    round_id: str
    from_tick: int
    through_tick: int


@dataclass(frozen=True, slots=True)
class _Death:
    tick: int
    ordinal: int
    source_key: str | None
    attacker: str | None
    attacker_side: str | None
    victim: str
    victim_side: str
    attacker_alive: bool | None

    @property
    def opposing(self):
        return self.attacker_side is not None and self.attacker != self.victim and self.attacker_side != self.victim_side

    def evidence(self):
        return {'id': f'{_SOURCE}:{self.ordinal}', 'source': _SOURCE,
                'sourceOrdinal': self.ordinal, 'sourceEventKey': self.source_key,
                'tick': self.tick, 'tickClock': 'demo', 'attackerId': self.attacker,
                'attackerSide': self.attacker_side, 'victimId': self.victim,
                'victimSide': self.victim_side, 'attackerAliveAtEvent': self.attacker_alive}


def _round(round_report):
    if type(round_report) is not dict or type(round_report.get('source')) is not dict:
        raise ValueError('A verified Scout regulation round is required.')
    source = round_report['source']
    digest, key, number = source.get('demoSha256'), source.get('mapName'), round_report.get('round')
    freeze, end, rate = (source.get(field) for field in ('freezeEndTick', 'roundEndTick', 'tickRate'))
    if (type(digest) is not str or not _SHA.fullmatch(digest) or type(key) is not str or key not in SUPPORTED_MAPS
            or not _int(number,1,24) or round_report.get('id') != f'{digest}:r{number}'
            or round_report.get('map') != SUPPORTED_MAPS[key] or source.get('tickClock') != 'demo'
            or not _int(source.get('roundNumber'),number,number)
            or not _int(freeze) or not _int(end,freeze+1) or not _int(rate,1,256)
            or not _int(source.get('scoreEndTick', end),end,end)
            or not _int(source.get('regulationHalf'), 1 if number<=12 else 2, 1 if number<=12 else 2)):
        raise ValueError('Round identity, map, or native clock is not verified.')
    expected = 'regulation_pistol' if number in (1,13) else 'regulation_buy'
    if source.get('roundPhase',expected) != expected:
        raise ValueError('This trade rule is limited to verified regulation rounds.')
    roster = round_report.get('roster')
    if type(roster) is not list or len(roster) > 10:
        raise ValueError('Historical roster is unavailable.')
    sides = {}
    for row in roster:
        actor = _actor(row.get('id')) if type(row) is dict else None
        native = row.get('side') if type(row) is dict else None
        if not actor or native not in ('T','CT') or actor in sides:
            raise ValueError('Historical roster identity or side is ambiguous.')
        sides[actor] = native
    return digest, key, number, freeze, end, rate, sides


def _death(row, ordinal, key, tick, sides):
    attacker, victim = _actor(row.get('attacker_steamid')), _actor(row.get('user_steamid'))
    a_side, v_side = _side(row.get('attacker_team_num')), _side(row.get('user_team_num'))
    if victim not in sides or sides[victim] != v_side:
        return None
    if attacker == victim:
        # Explicit self-death can be a lifecycle marker, never an enemy frag.
        if a_side is not None and a_side != v_side:
            return None
        a_side = v_side
    elif attacker is None and row.get('weapon') in ('world','worldspawn'):
        # Known world death, no player credited. Keep the victim's lifecycle.
        a_side = None
    elif attacker not in sides or sides[attacker] != a_side:
        return None
    alive = row.get('attacker_is_alive')
    return _Death(tick, ordinal, _actor(key), attacker, a_side, victim, v_side,
                  alive if type(alive) is bool else None)


def _bounded_rows(native_rows, *, number, freeze, end, sides):
    good, ambiguous = [], []
    if type(native_rows) not in (list,tuple) or len(native_rows) > _MAX_SOURCE_ROWS:
        return None, ()
    for ordinal, key, row, conflict in _stable_rows(native_rows):
        if type(row) is dict and row.get('is_warmup_period') is True:
            continue
        tick = row.get('tick') if type(row) is dict else None
        if not _int(tick):
            ambiguous.append(None)
            continue
        if not freeze <= tick <= end:
            continue
        # Tick alone cannot assign a contested round-transition event. At
        # score tick retain an event only if the native pre-score counter still
        # points to this round; another counter is evidence ambiguity.
        if (conflict or row.get('is_warmup_period') is not False
                or not _int(row.get('total_rounds_played'), number-1, number-1)):
            ambiguous.append(tick)
            continue
        event = _death(row,ordinal,key,tick,sides)
        if event is None:
            ambiguous.append(tick)
            continue
        good.append(event)
    if len(good)+len(ambiguous) > _MAX_ROUND_ROWS:
        return None, ()
    # Identical explicit IDs were deduplicated upstream. Native tables often
    # have no stable event ID. Multiple rows for one victim at one tick must
    # not turn into multiple votes (even if their source ordinals differ).
    victims = Counter((event.victim,event.tick) for event in good)
    duplicate_keys = {key for key,count in victims.items() if count>1}
    ambiguous.extend(tick for victim,tick in duplicate_keys)
    good = [event for event in good if (event.victim,event.tick) not in duplicate_keys]
    return sorted(good,key=lambda d:(d.tick,d.ordinal)), tuple(ambiguous)


def analyze_round_trades(round_report, native_deaths, *, death_coverage=None):
    """Return per-opposing-death rulings, separate unique response-frag count.

    `native_deaths` is the full native `player_death` table; never pass Scout's
    selected opening/final contacts or positions. This input is trusted native
    extractor data, not JSON supplied directly by the browser. Renderer may
    create exact replay pins at `requiredReplayTicks`; a pin is not a claim
    about player vision, timing intent, or the feasibility of returning fire.
    """
    digest,key,number,freeze,score,rate,sides = _round(round_report)
    round_id = round_report['id']
    output = {'rule':RULE,'roundId':round_id,'roundNumber':number,'mapKey':key,
              'demoSha256':digest,'tickClock':'demo','tickRate':rate,'maxElapsedSeconds':5,
              'results':[],'requiredReplayTicks':[],'verifiedInitialDeaths':0,'tradedInitialDeaths':0,
              'noTradeObservedInitialDeaths':0,'unknownInitialDeaths':0,'uniqueResponseFrags':0,
              'ambiguousDeathRowsOrGroups':0,'streamState':'unavailable'}
    rows,hazards = _bounded_rows(native_deaths, number=number,freeze=freeze,end=score,sides=sides)
    if rows is None:
        return output
    output['ambiguousDeathRowsOrGroups'] = len(hazards)
    covered = (type(death_coverage) is DeathCoverage and death_coverage.round_id == round_id
               and _int(death_coverage.from_tick,freeze,score)
               and _int(death_coverage.through_tick,death_coverage.from_tick,score))
    output['streamState'] = ('attested_interval' if covered else
                             'observed_unattested' if rows or hazards else 'empty_unattested')
    if covered:
        output['deathEventCoverage'] = {'source':_SOURCE,'fromTick':death_coverage.from_tick,
                                       'throughTick':death_coverage.through_tick,'tickClock':'demo'}
    by_victim = defaultdict(list)
    for d in rows:
        by_victim[d.victim].append(d)
    responses = set()
    required = set()
    for initial in rows:
        if not initial.opposing:
            continue
        deadline = min(score, initial.tick+5*rate)
        coverage_ok = covered and death_coverage.from_tick <= initial.tick and death_coverage.through_tick >= deadline
        # A generic unlocatable native row could affect any event window.
        any_bad = any(t is None or initial.tick <= t <= deadline for t in hazards)
        status, reason, response = 'unknown','death_window_not_attested',None
        candidates = by_victim.get(initial.attacker,())
        if len(by_victim[initial.victim]) != 1 or len(candidates)>1:
            reason = 'ambiguous_player_death_lifecycle'
        else:
            worth_checking = [d for d in candidates if initial.tick <= d.tick <= deadline
                              and d.opposing and d.attacker_side == initial.victim_side
                              and d.attacker != initial.victim and d.attacker_alive is not False]
            if any(d.tick == initial.tick for d in worth_checking):
                reason = 'same_tick_order_unverified'
            elif worth_checking:
                possible = worth_checking[0]
                if possible.attacker_alive is not True:
                    reason = 'response_actor_survival_unverified'
                elif any(d.tick <= possible.tick for d in by_victim[possible.attacker]):
                    reason = 'response_actor_death_precedes_or_ties_response'
                elif any(t is None or initial.tick <= t <= possible.tick for t in hazards):
                    reason = 'ambiguous_death_event_could_change_pair'
                else:
                    status, reason, response = 'trade_observed','timely_same_round_teammate_kill',possible
            elif any_bad:
                reason = 'ambiguous_death_event_in_window'
            elif coverage_ok:
                status, reason = 'no_trade_observed','attested_window_without_qualifying_trade'
        unique_response = response.evidence() if response else None
        required.add(initial.tick)
        if response:
            responses.add(unique_response['id'])
            required.add(response.tick)
        output['results'].append({'status':status,'reason':reason,'initialDeath':initial.evidence(),
                                  'responseDeath':unique_response,
                                  'elapsedTicks':response.tick-initial.tick if response else None,
                                  'responseDeadlineTick':deadline,'intervalAttested':bool(coverage_ok)})
    output['requiredReplayTicks'] = sorted(required)
    output['verifiedInitialDeaths'] = len(output['results'])
    tally = Counter(row['status'] for row in output['results'])
    output['tradedInitialDeaths'] = tally['trade_observed']
    output['noTradeObservedInitialDeaths'] = tally['no_trade_observed']
    output['unknownInitialDeaths'] = tally['unknown']
    output['uniqueResponseFrags'] = len(responses)
    return output
