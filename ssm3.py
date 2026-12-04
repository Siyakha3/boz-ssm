import json, hashlib, hmac, datetime, urllib.parse, urllib.request, urllib.error, base64, sys

T = urllib.request.Request("http://169.254.169.254/latest/api/token", method="PUT",
                           headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"})
TOK = urllib.request.urlopen(T, timeout=5).read().decode()


def imds(p):
    r = urllib.request.Request("http://169.254.169.254/latest/" + p,
                               headers={"X-aws-ec2-metadata-token": TOK})
    return urllib.request.urlopen(r, timeout=5).read().decode()


iid = imds("meta-data/instance-id")
az = imds("meta-data/placement/availability-zone")
region = az[:-1]
role = imds("meta-data/iam/security-credentials/").strip()
c = json.loads(imds("meta-data/iam/security-credentials/" + role))

AK, SK, ST = c["AccessKeyId"], c["SecretAccessKey"], c["Token"]
host = "ssm.%s.amazonaws.com" % region
now = datetime.datetime.utcnow()
amz = now.strftime("%Y%m%dT%H%M%SZ")
day = now.strftime("%Y%m%d")
cmd = sys.argv[1] if len(sys.argv) > 1 else "id; hostname; uname -a"

params = {
    "Action": "SendCommand",
    "DocumentName": "AWS-RunShellScript",
    "InstanceIds.member.1": iid,
    "Parameters.commands.member.1": cmd,
    "Version": "2014-11-06",
}
body = urllib.parse.urlencode(sorted(params.items()))
hdrs = {
    "content-type": "application/x-www-form-urlencoded; charset=utf-8",
    "host": host,
    "x-amz-date": amz,
    "x-amz-security-token": ST,
}
signed = "content-type;host;x-amz-date;x-amz-security-token"
hdrs["x-amz-date"] = amz
canon_h = "".join("%s:%s\n" % (k, hdrs[k]) for k in sorted(hdrs))
canon_r = "\n".join(["POST", "/", "", canon_h, signed, hashlib.sha256(body.encode()).hexdigest()])
scope = "%s/%s/ssm/aws4_request" % (day, region)
sts = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(canon_r.encode()).hexdigest()])
k = ("AWS4" + SK).encode()
for p in (day, region, "ssm", "aws4_request"):
    k = hmac.new(k, p.encode(), hashlib.sha256).digest()
sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
hdrs["Authorization"] = ("AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s"
                         % (AK, scope, signed, sig))
req = urllib.request.Request("https://" + host + "/", data=body.encode(), headers=hdrs, method="POST")
try:
    out = urllib.request.urlopen(req, timeout=15).read().decode()
except urllib.error.HTTPError as e:
    print("HTTP", e.code); print(e.read().decode()[:600]); raise SystemExit(1)
mid = out.split("<CommandId>")[1].split("<")[0] if "<CommandId>" in out else ""
print("instance:", iid, "region:", region)
print("commandId:", mid or out[:200])
if mid:
    import time
    time.sleep(4)
    p2 = urllib.parse.urlencode({"Action": "GetCommandInvocation", "CommandId": mid,
                                 "InstanceId": iid, "Version": "2014-11-06"})
    h2 = dict(hdrs); h2.pop("content-type", None)
    h2["content-type"] = "application/x-www-form-urlencoded; charset=utf-8"
    can2 = "".join("%s:%s\n" % (k2, h2[k2]) for k2 in sorted(h2) if k2 != "Authorization")
    cr2 = "\n".join(["POST", "/", "", can2, signed, hashlib.sha256(p2.encode()).hexdigest()])
    st2 = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(cr2.encode()).hexdigest()])
    sig2 = hmac.new(k, st2.encode(), hashlib.sha256).hexdigest()
    h2["Authorization"] = ("AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s"
                           % (AK, scope, signed, sig2))
    r2 = urllib.request.Request("https://" + host + "/", data=p2.encode(), headers=h2, method="POST")
    print(urllib.request.urlopen(r2, timeout=15).read().decode()[:800])
