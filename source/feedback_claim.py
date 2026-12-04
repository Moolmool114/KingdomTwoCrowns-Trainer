"""Optional per-report receipts. Secrets stay in local metadata, never in ZIPs."""
import hashlib
import re
import secrets

PUBLIC_BOARD='https://moolmool114.github.io/kingdomtrainer-feedback-board/'
PROGRESS_BOARD='https://docs.qq.com/smartsheet/DVk9pa0xzS0p0bkFm'
DOMAIN='KingdomTrainerClaim/v1:'

def generate_claim():
    payload=secrets.token_hex(16).upper()
    digest=hashlib.sha256((DOMAIN+payload).encode('ascii')).hexdigest()
    raw=payload+digest[:4].upper()
    return 'KTF-'+'-'.join(raw[i:i+4] for i in range(0,len(raw),4)),digest

def claim_verifier(code):
    raw=re.sub(r'[\s-]','',str(code)).upper()
    if not re.fullmatch(r'KTF[0-9A-F]{36}',raw):raise ValueError('认领码格式不正确')
    payload,check=raw[3:35],raw[35:]
    digest=hashlib.sha256((DOMAIN+payload).encode('ascii')).hexdigest()
    if not secrets.compare_digest(check,digest[:4].upper()):raise ValueError('认领码校验未通过')
    return digest
