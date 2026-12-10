"""User-held agreement receipts. No network, identity lookup, timer or game access."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import tempfile
import uuid
import zipfile

METHOD='typed_phrase_and_confirm'
MAX_BYTES=256*1024
ID_PATTERN=re.compile(r'AG-[0-9a-f]{32}\Z')


def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')


def digest(value):return hashlib.sha256(encoded(value)).hexdigest()


def default_directory():
    return Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData/Local'))/'Crownwatch'/'agreements'


def _read(path):
    with path.open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('receipt_too_large')
    value=json.loads(raw)
    if not isinstance(value,dict):raise ValueError('receipt_not_object')
    return value


def _write(path,value,exclusive=False):
    raw=encoded(value)
    if len(raw)>MAX_BYTES:raise ValueError('receipt_too_large')
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.consent-',suffix='.tmp',delete=False) as stream:
            temporary=Path(stream.name);stream.write(raw);stream.flush();os.fsync(stream.fileno())
        if exclusive:
            if os.name=='nt':os.rename(temporary,path)
            else:os.link(temporary,path)
        else:os.replace(temporary,path)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


class ConsentStore:
    def __init__(self,directory=None):self.directory=Path(directory) if directory is not None else default_directory()

    def _installation(self):
        path=self.directory/'installation.json'
        if path.exists():
            value=_read(path).get('installation_id')
            if isinstance(value,str) and re.fullmatch('[0-9a-f]{32}',value):return value
            raise ValueError('installation_record_invalid')
        value=uuid.uuid4().hex
        # Exclusive creation preserves one identifier across concurrent first starts.
        try:
            _write(path,dict(schema=1,installation_id=value),exclusive=True)
        except FileExistsError:return self._installation()
        return value

    def record(self,document,entered,software,presentation):
        if entered.strip()!=document['confirmation_phrase'] or presentation.get('end_reached') is not True:
            raise ValueError('confirmation_incomplete')
        identifier='AG-'+uuid.uuid4().hex;moment=datetime.now(timezone.utc)
        payload=dict(schema=1,record_id=identifier,installation_id=self._installation(),
            accepted_at_utc=moment.isoformat(timespec='milliseconds'),
            accepted_at_local=moment.astimezone().isoformat(timespec='milliseconds'),
            time_source='local_system_clock_not_independent_timestamp',
            software=dict(software),agreement=document,agreement_sha256=digest(document),
            confirmation=dict(method=METHOD,entered_text=entered,normalized_text=entered.strip()),
            presentation=dict(presentation),evidence_scope='local_user_held_record_not_identity_verified',
            automatic_upload=False)
        envelope=dict(payload=payload,payload_sha256=digest(payload))
        _write(self.directory/(identifier+'.json'),envelope)
        return envelope

    def load(self,identifier):
        if not isinstance(identifier,str) or not ID_PATTERN.fullmatch(identifier):raise ValueError('receipt_id_invalid')
        value=_read(self.directory/(identifier+'.json'));payload=value.get('payload')
        if not isinstance(payload,dict) or payload.get('record_id')!=identifier or value.get('payload_sha256')!=digest(payload):
            raise ValueError('receipt_integrity_invalid')
        document=payload.get('agreement')
        if not isinstance(document,dict) or payload.get('agreement_sha256')!=digest(document):raise ValueError('agreement_integrity_invalid')
        confirmation=payload.get('confirmation') or {}
        entered=confirmation.get('entered_text')
        if (confirmation.get('method')!=METHOD or not isinstance(entered,str) or
            entered.strip()!=confirmation.get('normalized_text') or confirmation.get('normalized_text')!=document.get('confirmation_phrase') or
            (payload.get('presentation') or {}).get('end_reached') is not True):
            raise ValueError('receipt_confirmation_invalid')
        return value

    def current(self,prefs,document):
        try:
            envelope=self.load(prefs.get('agreement_receipt_id'))
            payload=envelope['payload']
            return envelope if payload['agreement']==document and payload['agreement_sha256']==prefs.get('agreement_sha256') else None
        except (OSError,ValueError,TypeError,KeyError):return None


def export_bundle(path,document,envelope=None):
    """Only an explicit Save As action calls this. No browser or upload."""
    lines=[document['product'],document['title'],document['author_line'],
           'Agreement version: '+document['version'],'SHA-256: '+digest(document),'']
    for section in document['sections']:
        lines.extend([section['title'],*('• '+p for p in section['paragraphs']),''])
    lines.extend([document['confirmation_label'],document['confirmation_phrase']])
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('agreement.txt','\n'.join(lines).encode('utf8'))
        archive.writestr('agreement.json',json.dumps(document,ensure_ascii=False,indent=2).encode('utf8'))
        if envelope is not None:
            archive.writestr('consent.json',json.dumps(envelope,ensure_ascii=False,indent=2).encode('utf8'))
