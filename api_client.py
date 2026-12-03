import requests
import os

from dotenv import load_dotenv
from logger import setup_logger

load_dotenv()

URL = os.getenv("URL")
MAXAUTH = os.getenv("MAXAUTH")

FAILURECODE_OS = os.getenv("FAILURECODE_OS")
FAILURELIST_OS = os.getenv("FAILURELIST_OS")

logger = setup_logger()

if not URL:
    raise ValueError("URL is missing from .env")

if not MAXAUTH:
    raise ValueError("MAXAUTH is missing from .env")

if not FAILURELIST_OS:
    raise ValueError("FAILURELIST_OS is missing from .env")

headers = {
    "maxauth" : MAXAUTH,
    "Content-Type" : "application/json",
    "Accept" : "application/json"
}

# Initialising a request session
session = requests.Session()
session.headers.update(headers)

def build_url(objstructure):
    url = URL+objstructure+"?lean=1"
    return url

def post_failurecodes(payloads):
    url = build_url(FAILURECODE_OS)

    for payload in payloads:        
        payload["_action"] = "AddChange"
                
        response = session.post(url, json=payload,
                                headers={
                                    "x-method-override": "SYNC",
                                    "patchtype": "MERGE"}
                                    , timeout=30)
        
        if response.ok:
            logger.info(f"FC OK | {payload['failurecode']} | ORGID={payload.get('orgid')} | {response.status_code}")
        else:
            logger.info(f"FC ERROR | {payload['failurecode']} | ORGID={payload.get('orgid')} | {response.text}")

def post_failurelist(payloads):
    
    if not payloads:
        return
    
    url = build_url(FAILURELIST_OS)
    
    for payload in payloads:
        response = session.post(url, json=payload, timeout=45)

        if response.ok:
            logger.info(f"FL OK | CODE={payload['failurecode']} | TYPE={payload.get('type')} | PARENT={payload.get('parent')} | ORGID={payload.get('orgid')} | {response.status_code}")
        else:
            logger.info(f"FL ERROR | CODE={payload['failurecode']} | TYPE={payload.get('type')} | PARENT={payload.get('parent')} | ORGID={payload.get('orgid')} | {response.text}")