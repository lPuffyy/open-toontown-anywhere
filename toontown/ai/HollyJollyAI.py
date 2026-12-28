"""Server-owned schedule, activity counts and per-item delivery."""

from datetime import datetime, timezone
import os
import re
import tarfile
import threading
import time

from direct.directnotify.DirectNotifyGlobal import directNotify
from toontown.ai.HollyJollyGlobals import CARDS, TIERS, ItemState, Window
from toontown.racing import RaceGlobals
from toontown.toon import ToonDNA
from toontown.toonbase import GameConfig


notify = directNotify.newCategory('HollyJollyAI')
# Temporary event-1 backfill for solo Toon Battle races missed before solo counting shipped.
# TODO: Remove RACE_BACKFILL_EVENT_ID, _baselineCache, and backfillRaceProgress after event 1 ends (2027-02-01).
RACE_BACKFILL_EVENT_ID = 1
BACKUP_DIR = os.environ.get('OT_BACKUP_DIR', '/ot/data/backups')
BASELINE_RETRY_SECONDS = 300.0
_BACKUP_NAME_RE = re.compile(r'^auto-(\d{8}-\d{4})\.tgz$')
_TOON_YAML_RE = re.compile(r'(?:^|/)astrondb/(\d+)\.yaml$')
_INFO_YAML_RE = re.compile(r'(?:^|/)astrondb/info\.yaml$')
_INFO_NEXT_RE = re.compile(r'^\s*next:\s*(\d+)\s*$')
_HISTORY_LINE_RE = re.compile(r'^\s*setKartingHistory:\s*\(\s*\[([^\]]*)\]\s*\)\s*$')
_baselineLock = threading.Lock()
_baselineCache = {}    # (directory, eventStart) -> ((baseline_dict, nextId)_or_None, loadedAt)
_baselineThreads = {}  # (directory, eventStart) -> active daemon Thread


def resetBaselineCache():
    with _baselineLock:
        _baselineCache.clear()
        _baselineThreads.clear()


def parseSchedule(config):
    """Require a complete, explicit UTC schedule; no date is enabled by default."""
    if not isinstance(config, dict) or config.get('enabled') is not True:
        return None
    try:
        eventId = config['id']
        dates = tuple(int(datetime.strptime(config[key], '%Y-%m-%dT%H:%M:%SZ')
                          .replace(tzinfo=timezone.utc).timestamp())
                      for key in ('starts', 'earning_ends', 'claims_end'))
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    if type(eventId) is not int or not 0 < eventId <= 0xffffffff:
        return None
    start, end, deadline = dates
    if not 0 <= start < end < deadline <= 0xffffffff:
        return None
    return eventId, start, end, deadline


def schedule():
    return parseSchedule(GameConfig.get('holly_jolly_games', None))


def activeIntroduction(config, now):
    if config and config[1] <= now < config[2]:
        return config[0], config[2]
    return 0, 0


def pendingIntroduction(toon, now):
    """The introduction an already-online toon should be offered right now, as (event, earning end), or (0, 0).

    A toon who was in the game before the event began has no introduction recorded for it, so the server offers it
    when the event starts instead of waiting for the next login. Nothing is offered until the toon has finished the
    tutorial, and never twice for the same event.
    """
    event, cutoff = activeIntroduction(schedule(), now)
    if (not event or event == getattr(toon, 'holidayIntroAtArrival', 0) or not toon.getTutorialAck()
            or event in toon.holidayIntroAcknowledgements):
        return 0, 0
    return event, cutoff


def window(now, start, end, deadline):
    if now < start:
        return Window.UPCOMING
    if now < end:
        return Window.EARNING
    if now < deadline:
        return Window.CLAIMING
    return Window.CLOSED


def getProgress(toon, eventId):
    return toon.holidayEventProgress.get(eventId, (0, 0, (), ()))


def _countCompetitiveRaces(history):
    if not isinstance(history, (list, tuple)):
        return 0
    total = 0
    for idx in RaceGlobals.QualsList:
        if idx < len(history):
            val = history[idx]
            if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                total += val
    if RaceGlobals.CircuitQuals < len(history):
        val = history[RaceGlobals.CircuitQuals]
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val * 3
    return total


def historicalCompetitiveRaces(toon):
    """Qualified competitive races recorded on a Toon's persistent kartingHistory."""
    getter = getattr(toon, 'getKartingHistory', None)
    if not callable(getter):
        return 0
    return _countCompetitiveRaces(getter())


def _parseBackupTimestamp(filename):
    # Match the container's local timezone (same TZ used by `date +%Y%m%d-%H%M` in docker/run.sh);
    # member mtime checks in _readPreEventBaseline also reject any archive written after eventStart.
    match = _BACKUP_NAME_RE.match(filename)
    if not match:
        return None
    try:
        dt = datetime.strptime(match.group(1), '%Y%m%d-%H%M').astimezone(timezone.utc)
        return int(dt.timestamp())
    except (ValueError, OverflowError, OSError):
        return None


def _readPreEventBaseline(eventStart, directory):
    """Stream per-Toon competitive race counts from the latest backup written at or before eventStart.

    Returns (baseline, nextId) where baseline maps DistributedToon doId -> competitive race count
    and nextId is astrondb/info.yaml's `next` value (or None if unavailable). Entries that are
    missing `class:` or have missing/unparseable `setKartingHistory` are omitted (fail-closed).
    """
    try:
        entries = os.listdir(directory)
    except OSError as error:
        notify.warning(f'Holly Jolly race backfill: backup directory {directory} unavailable: {error}')
        return None
    candidates = []
    for name in entries:
        ts = _parseBackupTimestamp(name)
        if ts is not None and ts <= eventStart:
            path = os.path.join(directory, name)
            if os.path.isfile(path):
                candidates.append((ts, path))
    if not candidates:
        notify.warning(f'Holly Jolly race backfill: no pre-event backup found in {directory} at or before {eventStart}')
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    for _, backupPath in candidates:
        baseline = {}
        nextId = None
        sawToon = 0
        unparseableToons = 0
        hasPostEventWrite = False
        try:
            with tarfile.open(backupPath, 'r|gz') as tf:
                for member in tf:
                    if not member.isfile():
                        continue
                    if _INFO_YAML_RE.search(member.name):
                        if member.mtime > eventStart:
                            hasPostEventWrite = True
                            break
                        stream = tf.extractfile(member)
                        if stream is None:
                            continue
                        with stream:
                            text = stream.read().decode('utf-8', errors='replace')
                        for line in text.splitlines():
                            nextMatch = _INFO_NEXT_RE.match(line)
                            if nextMatch:
                                nextId = int(nextMatch.group(1))
                                break
                        continue
                    match = _TOON_YAML_RE.search(member.name)
                    if not match:
                        continue
                    if member.mtime > eventStart:
                        hasPostEventWrite = True
                        break
                    avId = int(match.group(1))
                    stream = tf.extractfile(member)
                    if stream is None:
                        continue
                    with stream:
                        objClass = None
                        sawHistoryField = False
                        history = None
                        for rawLine in stream:
                            line = rawLine.decode('utf-8', errors='replace')
                            if line.startswith('class:'):
                                objClass = line.split(':', 1)[1].strip()
                                if objClass != 'DistributedToon':
                                    break
                                if sawHistoryField:
                                    break
                            elif line.lstrip().startswith('setKartingHistory:'):
                                sawHistoryField = True
                                histMatch = _HISTORY_LINE_RE.match(line)
                                if histMatch:
                                    raw = histMatch.group(1).strip()
                                    if raw:
                                        try:
                                            history = [int(part.strip()) for part in raw.split(',')]
                                        except ValueError:
                                            history = None
                                    else:
                                        history = None
                                if objClass == 'DistributedToon':
                                    break
                    if objClass == 'DistributedToon':
                        sawToon += 1
                        if sawHistoryField and history is not None:
                            baseline[avId] = _countCompetitiveRaces(history)
                        else:
                            unparseableToons += 1
        except (OSError, tarfile.TarError, EOFError) as error:
            notify.warning(f'Could not read pre-event backup {backupPath}: {error}')
            continue
        if hasPostEventWrite:
            notify.warning(f'Holly Jolly race backfill: skipping {os.path.basename(backupPath)} (contains files newer than event start)')
            continue
        if sawToon > 0 and not baseline:
            notify.warning(f'Holly Jolly race backfill: all {sawToon} Toon entries in {os.path.basename(backupPath)} were unparseable')
            return None
        if unparseableToons:
            notify.warning(f'Holly Jolly race backfill: skipped {unparseableToons} unparseable Toon entries in {os.path.basename(backupPath)}')
        notify.info(f'Loaded Holly Jolly race baseline from {os.path.basename(backupPath)} ({len(baseline)} toons, nextId={nextId})')
        return baseline, nextId
    return None


def _ensureBaselineThread(eventStart, directory, now):
    """Return (baseline, thread); never blocks on disk or tarball decompression."""
    cacheKey = (directory, eventStart)
    with _baselineLock:
        if cacheKey in _baselineCache:
            baseline, loadedAt = _baselineCache[cacheKey]
            if baseline is not None:
                return baseline, None
            if now - loadedAt < BASELINE_RETRY_SECONDS:
                return None, None
        existing = _baselineThreads.get(cacheKey)
        if existing is not None:
            return None, existing

        def _worker():
            loaded = None
            try:
                loaded = _readPreEventBaseline(eventStart, directory)
            except Exception as error:
                notify.warning(f'Unexpected error loading Holly Jolly baseline from {directory}: {error}')
            finally:
                with _baselineLock:
                    _baselineCache[cacheKey] = (loaded, time.time())
                    _baselineThreads.pop(cacheKey, None)

        thread = threading.Thread(target=_worker, name='HollyJollyBaseline', daemon=True)
        _baselineThreads[cacheKey] = thread
    try:
        thread.start()
    except Exception:
        with _baselineLock:
            if _baselineThreads.get(cacheKey) is thread:
                _baselineThreads.pop(cacheKey, None)
        raise
    return None, thread


def preloadRaceBaseline(now=None, backupDir=None):
    """Start loading the pre-event race baseline in a background daemon thread."""
    try:
        config = schedule()
        now = time.time() if now is None else now
        if not config or config[0] != RACE_BACKFILL_EVENT_ID or not config[1] <= now < config[2]:
            return None
        directory = BACKUP_DIR if backupDir is None else backupDir
        _, thread = _ensureBaselineThread(config[1], directory, now)
        return thread
    except Exception as error:
        notify.warning(f'Failed to schedule Holly Jolly baseline preload: {error}')
        return None


def backfillRaceProgress(toon, now=None, backupDir=None):
    """Credit existing Toons for competitive races completed since the pre-event nightly backup."""
    try:
        config = schedule()
        now = time.time() if now is None else now
        if not config or config[0] != RACE_BACKFILL_EVENT_ID or not config[1] <= now < config[2]:
            return False
        eventId, start = config[0], config[1]
        directory = BACKUP_DIR if backupDir is None else backupDir
        result, _ = _ensureBaselineThread(start, directory, now)
        if result is None:
            return False
        baseline, nextId = result
        if toon.doId in baseline:
            before = baseline[toon.doId]
        elif nextId is not None and toon.doId >= nextId:
            before = 0
        else:
            return False
        golf, races, pending, delivered = getProgress(toon, eventId)
        current = historicalCompetitiveRaces(toon)
        eventRaces = max(0, current - before)
        if eventRaces <= races:
            return False
        toon.saveHolidayEventProgress(eventId, golf, eventRaces, pending, delivered)
        toon.air.writeServerEvent('hollyJollyRaceBackfill', toon.doId, f'{eventId}|{races}|{eventRaces}')
        return True
    except Exception as error:
        notify.warning(f'Event race backfill failed for Toon {getattr(toon, "doId", "?")}: {error}')
        return False


def recordCompletion(toon, activity, completedAt):
    """Called only by the accepted activity finish paths, never by a DC request."""
    config = schedule()
    if not config or not config[1] <= completedAt < config[2]:
        return
    eventId = config[0]
    try:
        golf, races, pending, delivered = getProgress(toon, eventId)
        if activity == 'golf':
            golf += 1
        elif activity == 'race':
            races += 1
        else:
            return
        toon.saveHolidayEventProgress(eventId, golf, races, pending, delivered)
        toon.air.writeServerEvent('hollyJollyCompletion', toon.doId, f'{eventId}|{activity}|{golf}|{races}')
        if toon.holidayEventViewRequested:
            sendView(toon)
    except Exception as error:
        notify.warning(f'Event completion failed for Toon {toon.doId}: {error}')


def deliveryUnits(toon, cardId):
    """A top, shorts, and compatible skirt have distinct, immutable delivery IDs."""
    _, _, kind, item = CARDS[cardId]
    base = cardId * 4
    if kind != 'outfit':
        value = item if kind == 'costume' else (getattr(ToonDNA, item), 0, 0)
        return [(base, kind, value)]
    tint = 27
    top = (getattr(ToonDNA, item + '_SHIRT'), tint, getattr(ToonDNA, item + '_SLEEVES'), tint)
    male = toon.getStyle().getGender() == 'm'
    shorts = getattr(ToonDNA, item + ('_BOY_SHORTS' if male else '_GIRL_SHORTS'))
    units = [(base, 'top', top), (base + 1, 'bottom', (shorts, tint))]
    if not male:
        units.append((base + 2, 'bottom', (getattr(ToonDNA, item + '_SKIRT'), tint)))
    return units


def owns(stored, worn, item):
    if item == tuple(worn):
        return True
    step = len(item)
    return any(tuple(stored[index:index + step]) == item for index in range(0, len(stored), step))


def deliver(toon, kind, item):
    if kind == 'costume':
        if toon.holidayDoodleEntitlements & item:
            return ItemState.ALREADY_OWNED
        toon.b_setHolidayDoodleEntitlements(toon.holidayDoodleEntitlements | item)
        return ItemState.DELIVERED
    if kind in ('top', 'bottom'):
        dna = toon.getStyle()
        if kind == 'top':
            get, save, add = toon.getClothesTopsList, toon.b_setClothesTopsList, toon.addToClothesTopsList
            worn = (dna.topTex, dna.topTexColor, dna.sleeveTex, dna.sleeveTexColor)
        else:
            get, save, add = toon.getClothesBottomsList, toon.b_setClothesBottomsList, toon.addToClothesBottomsList
            worn = (dna.botTex, dna.botTexColor)
        if owns(get(), worn, item):
            return ItemState.ALREADY_OWNED
        if toon.isClosetFull():
            return ItemState.CLOSET_FULL
        added = add(*item)
    else:
        if kind == 'hat':
            slot, worn, get, save = ToonDNA.HAT, toon.getHat(), toon.getHatList, toon.b_setHatList
        else:
            slot, worn, get, save = ToonDNA.BACKPACK, toon.getBackpack(), toon.getBackpackList, toon.b_setBackpackList
        if owns(get(), worn, item):
            return ItemState.ALREADY_OWNED
        if not toon.checkAccessorySanity(slot, *item):
            return ItemState.UNAVAILABLE
        if not toon.getMaxAccessories():
            return ItemState.NO_TRUNK
        if toon.isTrunkFull():
            return ItemState.TRUNK_FULL
        added = toon.addToAccessoriesList(slot, *item)
    if not added:
        return ItemState.UNAVAILABLE
    save(get())
    return ItemState.DELIVERED


def sendView(toon):
    config = schedule()
    if not config:
        toon.sendUpdate('setHolidayEventView', [0, 0, 0, 0, 0, 0, 0, []])
        return
    eventId, start, end, deadline = config
    now = time.time()
    backfillRaceProgress(toon, now)
    state = window(now, start, end, deadline)
    golf, races, pending, delivered = getProgress(toon, eventId)
    tiers = []
    for tierId, threshold, cardIds in TIERS:
        eligible = golf + races >= threshold and state != Window.UPCOMING
        units = []
        for cardId in cardIds:
            for unitId, _, _ in deliveryUnits(toon, cardId):
                status = ItemState.LOCKED
                if unitId in delivered:
                    status = ItemState.DELIVERED
                elif unitId in pending:
                    status = ItemState.PENDING
                elif eligible:
                    status = ItemState.AVAILABLE
                units.append((unitId, cardId, status))
        statuses = {row[2] for row in units}
        canClaim = eligible and state in (Window.EARNING, Window.CLAIMING) and statuses != {ItemState.DELIVERED}
        tiers.append((tierId, threshold, canClaim, units))
    toon.sendUpdate('setHolidayEventView', [eventId, state, start, end, deadline, golf, races, tiers])


def claim(toon, eventId, tierId, requestId):
    config = schedule()
    tier = next((spec for spec in TIERS if spec[0] == tierId), None)
    golf, races, pending, delivered = getProgress(toon, eventId)
    outcomes = []
    if (config and config[0] == eventId and tier and golf + races >= tier[1]
            and window(time.time(), *config[1:]) in (Window.EARNING, Window.CLAIMING)):
        delivered = set(delivered)
        pending = set(pending)
        units = [(cardId, unit) for cardId in tier[2] for unit in deliveryUnits(toon, cardId)]
        pending.update(unitId for _, (unitId, _, _) in units if unitId not in delivered)
        toon.saveHolidayEventProgress(eventId, golf, races, pending, delivered)
        for cardId, (unitId, kind, item) in units:
            if unitId in delivered:
                status = ItemState.ALREADY_OWNED
            else:
                try:
                    status = deliver(toon, kind, item)
                except Exception as error:
                    notify.warning(f'Event item {unitId} could not be delivered to Toon {toon.doId}: {error}')
                    status = ItemState.UNAVAILABLE
                if status in (ItemState.DELIVERED, ItemState.ALREADY_OWNED):
                    delivered.add(unitId)
                    pending.discard(unitId)
                    toon.saveHolidayEventProgress(eventId, golf, races, pending, delivered)
            outcomes.append((unitId, cardId, status))
        toon.air.writeServerEvent('hollyJollyClaim', toon.doId, f'{eventId}|{tierId}|{outcomes}')
    toon.sendUpdate('setHolidayClaimResult', [eventId, tierId, requestId, outcomes])
    sendView(toon)
