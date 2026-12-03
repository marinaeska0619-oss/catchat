"""Wire-compatible additions: poll metadata, authenticated feature controls and expiry."""
import hashlib
import json
import math

TTLS = (0, 60, 3600, 86400, 604800)


def metadata(meta, sent_at):
    out = {}
    if meta.get('circle') is True: out['circle'] = True
    ttl=meta.get('ttl',0)
    if type(ttl) is int and ttl in TTLS and ttl:
        out.update(ttl=ttl, expires_at=int(sent_at)+ttl)
    poll=meta.get('poll')
    if isinstance(poll,dict):
        q=poll.get('question');options=poll.get('options')
        if isinstance(q,str) and 0<len(q)<=200 and isinstance(options,list) and 2<=len(options)<=10 and all(isinstance(o,str) and 0<len(o)<=100 for o in options):
            out['poll']={'question':q,'options':options[:], 'votes':{}}
    return out


def apply_vote(poll, voter, option, stamp):
    if not isinstance(poll,dict) or type(option) is not int or not 0<=option<len(poll.get('options',[])):
        return False
    votes=poll.setdefault('votes',{});old=votes.get(voter)
    if old and tuple(old['stamp'])>=tuple(stamp):return False
    votes[voter]={'option':option,'stamp':list(stamp)}
    return True


def pin_change(pins, ref, enabled, stamp):
    old=pins.get(ref)
    if old and tuple(old['stamp'])>=tuple(stamp):return False
    pins[ref]={'enabled':bool(enabled),'stamp':list(stamp)}
    return True


def expired(meta, now):
    at=meta.get('expires_at')
    return isinstance(at,(int,float)) and math.isfinite(at) and at<=now
