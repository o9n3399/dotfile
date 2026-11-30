#!/usr/bin/env python3
"""Minimal Google Sheets client using the service account key at ~/.gsheet-sa.json.
Usage:
  gsheet.py <sheet_id> get <range>                 -> prints JSON values
  gsheet.py <sheet_id> set <range> <json 2D array> -> writes values (RAW)
  gsheet.py <sheet_id> batch <requests.json file>  -> spreadsheets.batchUpdate
Never prints the key or the token.
"""
import base64, json, os, subprocess, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request

KEY = os.path.expanduser("~/.gsheet-sa.json")
SCOPE = "https://www.googleapis.com/auth/spreadsheets"


def b64(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=")


def token():
    k = json.load(open(KEY))
    h = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    now = int(time.time())
    c = b64(json.dumps({"iss": k["client_email"], "scope": SCOPE,
                        "aud": "https://oauth2.googleapis.com/token",
                        "iat": now, "exp": now + 3600}).encode())
    fd, pem = tempfile.mkstemp(suffix=".pem")
    try:
        os.write(fd, k["private_key"].encode())
        os.close(fd)
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", pem],
                             input=h + b"." + c, capture_output=True, check=True).stdout
    finally:
        os.remove(pem)
    jwt = (h + b"." + c + b"." + b64(sig)).decode()
    data = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": jwt}).encode()
    r = urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data))
    return json.load(r)["access_token"]


def call(url, t, body=None, method=None):
    headers = {"Authorization": "Bearer " + t}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, body, headers=headers, method=method)
    try:
        return urllib.request.urlopen(req).read().decode()
    except urllib.error.HTTPError as e:
        sys.exit("ERR %s %s" % (e.code, e.read().decode()[:400]))


def main():
    sid, cmd = sys.argv[1], sys.argv[2]
    t = token()
    base = "https://sheets.googleapis.com/v4/spreadsheets/" + sid
    if cmd == "get":
        rng = urllib.parse.quote(sys.argv[3], safe="")
        print(call(base + "/values/" + rng, t))
    elif cmd == "set":
        rng = urllib.parse.quote(sys.argv[3], safe="")
        body = json.dumps({"values": json.loads(sys.argv[4])}).encode()
        print(call(base + "/values/" + rng + "?valueInputOption=RAW", t, body, "PUT"))
    elif cmd == "batch":
        print(call(base + ":batchUpdate", t, open(sys.argv[3], "rb").read()))
    else:
        sys.exit("unknown command " + cmd)


main()
