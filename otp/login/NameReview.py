"""Typed toon names waiting for a moderator. The sign-in service (docker/auth_service.py) shows them in the moderator panel and leaves
the decision next to them; the UberDOG (AstronLoginManagerUD) applies it to the toon. One small file per toon:
    waiting/<avId>.json    {"avId", "name", "account", "time"}
    decided/<avId>.json    {"avId", "name", "ok", "by"}
"""
import json
import os
import time

FOLDER = '/ot/data/mod/names'
CHECK_SECONDS = 3.0


def _path(kind, avId):
    return os.path.join(FOLDER, kind, '%d.json' % avId)


def addWaiting(avId, name, account):
    os.makedirs(os.path.join(FOLDER, 'waiting'), exist_ok=True)
    os.makedirs(os.path.join(FOLDER, 'decided'), exist_ok=True)
    path = _path('waiting', avId)
    with open(path + '.new', 'w', encoding='utf-8') as f:
        json.dump({'avId': avId, 'name': name, 'account': account, 'time': int(time.time())}, f)
    os.replace(path + '.new', path)


def takeDecisions():
    """The decisions made since the last look. Their files (and the matching waiting entries) are removed."""
    try:
        files = sorted(f for f in os.listdir(os.path.join(FOLDER, 'decided')) if f.endswith('.json'))
    except OSError:
        return []
    decisions = []
    for f in files:
        path = os.path.join(FOLDER, 'decided', f)
        try:
            with open(path, encoding='utf-8') as fh:
                d = json.load(fh)
            decision = {'avId': int(d['avId']), 'name': str(d['name']), 'ok': d['ok'] is True}
        except (OSError, ValueError, KeyError, TypeError):
            decision = None
        os.remove(path)
        if decision is None:
            continue
        waiting = _path('waiting', decision['avId'])
        try:
            with open(waiting, encoding='utf-8') as fh:
                asked = json.load(fh).get('name')
            if asked == decision['name']:                               # not a newer name the toon has asked for since
                os.remove(waiting)
        except (OSError, ValueError):
            pass
        decisions.append(decision)
    return decisions
