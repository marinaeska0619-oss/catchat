"""Private per-field LWW preferences. Only ciphertext goes into signed registry profiles.
Device drafts, local queues, read marks and playback positions are deliberately excluded.
"""
import base64
import copy
import hashlib
import json
import math
import time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os

LABEL = b"CatChat personal sync v1"
CHAT_FIELDS = {'alias','folder','note','color','pinned','favorite','archived','muted','font','ttl'}
LOOK_FIELDS = {'density','width','hideAvatars','focus','reduceMotion','theme','accent'}
MAX_RECORDS = 4000


def projection(tools):
    out = {}
    for peer, prefs in tools.get('chats', {}).items():
        if isinstance(prefs, dict):
            for key in CHAT_FIELDS:
                if key in prefs:
                    out['chat/' + peer + '/' + key] = prefs[key]
    for key in LOOK_FIELDS:
        if key in tools.get('appearance', {}):
            out['look/' + key] = tools['appearance'][key]
    for key in ('bookmarks','templates','quiet'):
        if key in tools: out[key] = tools[key]
    return out


def valid_record(key, rec):
    if not isinstance(key,str) or len(key)>120 or not isinstance(rec,dict): return False
    stamp=rec.get('stamp')
    if not (isinstance(stamp,list) and len(stamp)==2 and isinstance(stamp[0],int) and 0<=stamp[0]<=9007199254740991
            and isinstance(stamp[1],str) and len(stamp[1])<=64): return False
    value=rec.get('value')
    try:
        if len(json.dumps(value,ensure_ascii=False).encode())>24000:return False
    except (ValueError,TypeError):return False
    if value is None:
        parts=key.split('/')
        return key in ('bookmarks','templates','quiet') or len(parts)==2 and parts[0]=='look' and parts[1] in LOOK_FIELDS or len(parts)==3 and parts[0]=='chat' and bool(parts[1]) and parts[2] in CHAT_FIELDS
    if key.startswith('chat/'):
        parts=key.split('/')
        if len(parts)!=3 or parts[2] not in CHAT_FIELDS or not parts[1]:return False
        field=parts[2]
        if field in ('pinned','favorite','archived','muted'): return isinstance(value,bool)
        if field=='font':return value in (14,16,18,20)
        if field=='ttl':return value in (0,60,3600,86400,604800)
        return isinstance(value,str) and len(value)<= (4000 if field=='note' else 80)
    if key.startswith('look/'):return key[5:] in LOOK_FIELDS and isinstance(value,(str,int,bool))
    if key in ('bookmarks','templates'):return isinstance(value,list) and len(value)<=1000 and all(isinstance(v,str) and len(v)<=500 for v in value)
    if key=='quiet':return isinstance(value,dict) and all(isinstance(value.get(k),int) and 0<=value[k]<1440 for k in ('start','end')) and isinstance(value.get('enabled'),bool)
    return False


def capture(tools, device, now=None):
    sync=tools.setdefault('_sync',{'records':{},'shadow':{}})
    values=projection(tools); shadow=sync.get('shadow',{})
    records=sync.setdefault('records',{})
    clock=max(int((time.time()*1000) if now is None else now),int(sync.get('clock',0))+1)
    changed=False
    for key in values.keys()|shadow.keys():
        if values.get(key)!=shadow.get(key):
            rec={'stamp':[clock,device],'value':copy.deepcopy(values.get(key))}
            if valid_record(key,rec):records[key]=rec;changed=True
    sync.update(shadow=copy.deepcopy(values),clock=clock)
    return changed


def merge(tools, incoming):
    if not isinstance(incoming,dict) or incoming.get('v')!=1 or not isinstance(incoming.get('records'),dict) or len(incoming['records'])>MAX_RECORDS:
        raise ValueError('Invalid private preferences')
    sync=tools.setdefault('_sync',{'records':{},'shadow':{}});records=sync.setdefault('records',{})
    if not all(valid_record(k,r) for k,r in incoming['records'].items()):
        raise ValueError('Invalid preference record')
    changed=False
    for key,rec in incoming['records'].items():
        old=records.get(key)
        if not old or tuple(rec['stamp'])>tuple(old['stamp']):
            records[key]=copy.deepcopy(rec);changed=True
            value=copy.deepcopy(rec.get('value'))
            if key.startswith('chat/'):
                _,peer,field=key.split('/');target=tools.setdefault('chats',{}).setdefault(peer,{})
            elif key.startswith('look/'):
                target=tools.setdefault('appearance',{});field=key[5:]
            else:target=tools;field=key
            if value is None:target.pop(field,None)
            else:target[field]=value
    sync['shadow']=projection(tools)
    sync['clock']=max([sync.get('clock',0)]+[r['stamp'][0] for r in records.values()])
    return changed


def seal(tools, identity):
    key=hashlib.sha256(base64.b64decode(identity['enc_priv'])+LABEL).digest();nonce=os.urandom(12)
    raw=json.dumps({'v':1,'records':tools.get('_sync',{}).get('records',{})},ensure_ascii=False,separators=(',',':')).encode()
    if len(raw)>180000:raise ValueError('Private settings are too large')
    return {'v':1,'nonce':base64.b64encode(nonce).decode(),'ct':base64.b64encode(AESGCM(key).encrypt(nonce,raw,LABEL)).decode()}


def unseal(blob, identity):
    if not isinstance(blob,dict) or blob.get('v')!=1 or len(blob.get('ct',''))>240024:raise ValueError('Invalid private settings envelope')
    key=hashlib.sha256(base64.b64decode(identity['enc_priv'])+LABEL).digest()
    return json.loads(AESGCM(key).decrypt(base64.b64decode(blob['nonce']),base64.b64decode(blob['ct']),LABEL))


def quiet_now(quiet, minutes=None):
    if not isinstance(quiet,dict) or not quiet.get('enabled'):return False
    if minutes is None:
        t=time.localtime();minutes=t.tm_hour*60+t.tm_min
    start,end=quiet.get('start',0),quiet.get('end',0)
    return start<=minutes<end if start<end else minutes>=start or minutes<end if start>end else False


def verification_payload(own, contact):
    pair=[{k:p[k] for k in ('username','enc_pub','sign_pub')} for p in (own,contact)]
    pair.sort(key=lambda p:p['username'])
    raw=json.dumps(pair,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return 'CCVERIFY1:'+hashlib.sha256(raw).hexdigest()
