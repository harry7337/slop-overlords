"""B2 native client for one private library. No remote deletes or permission changes."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
from pathlib import Path
import time
from urllib.parse import quote, urlsplit

PART = 100_000_000
BLOCK = 1024 * 1024
ROOT = Path(__file__).resolve().parents[1]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _connection(url):
    u = urlsplit(url)
    require(u.scheme == "https" and u.hostname and u.hostname.endswith((".backblazeb2.com", ".backblaze.com"))
            and not (u.port or u.username or u.password or u.fragment), "Invalid storage host.")
    return http.client.HTTPSConnection(u.hostname, timeout=180), u.path + ("?" + u.query if u.query else "")


def _check(response):
    if response.status != 200:
        if response.status in (408, 429) or response.status >= 500:
            raise OSError(f"B2 temporarily unavailable ({response.status}).")
        raise ValueError(f"B2 request refused ({response.status}).")


def _json(url, token, data=None):
    conn, path = _connection(url)
    try:
        conn.request("GET" if data is None else "POST", path, None if data is None else json.dumps(data).encode(),
                     {"Authorization": token, "Content-Type": "application/json"})
        response = conn.getresponse()
        _check(response)
        return json.loads(response.read())
    finally:
        conn.close()


class Bucket:
    def __init__(self):
        private = ROOT / "backblaze.txt"
        require(private.is_file() and not private.is_symlink(), "Missing local B2 settings.")
        keys = dict(tuple(s.strip() for s in line.split(":", 1))
                    for line in private.read_text(encoding="utf-8").splitlines() if ":" in line)
        auth = base64.b64encode((keys["keyID"] + ":" + keys["applicationKey"]).encode()).decode()
        answer = _json("https://api.backblazeb2.com/b2api/v4/b2_authorize_account", "Basic " + auth)
        storage = answer["apiInfo"]["storageApi"]
        self.url = storage["apiUrl"] + "/b2api/v4/b2_"
        self.download = storage["downloadUrl"] + "/b2api/v4/b2_download_file_by_id?fileId="
        self.token = answer["authorizationToken"]
        allowed = storage["allowed"]
        require(not allowed.get("namePrefix"), "Unexpected B2 scope.")
        buckets = self.api("list_buckets", accountId=answer["accountId"], bucketName=keys["bucketName"])["buckets"]
        require(len(buckets) == 1 and buckets[0]["bucketName"] == keys["bucketName"] and
                buckets[0]["bucketType"] == "allPrivate" and not buckets[0].get("lifecycleRules"),
                "Expected one private bucket without expiry rules.")
        self.id = buckets[0]["bucketId"]

    def api(self, method, **kwargs):
        return _json(self.url + method, self.token, kwargs)

    def check(self, row, obj, action="upload"):
        require(obj["bucketId"] == row["bucket"] == self.id and obj["fileName"] == row["name"]
                and obj["action"] == action and obj["fileId"] and obj["fileId"] == row.get("version", obj["fileId"])
                and obj["fileInfo"]["sha256"] == row["sha256"] and obj["fileInfo"]["large_file_sha1"] == row["sha1"]
                and (action == "start" or obj["contentLength"] == row["size"]), "Unexpected B2 version or checksum.")

    def verify(self, row):
        self.check(row, self.api("get_file_info", fileId=row["version"]))

    def current(self, row):
        finished = self.api("list_file_versions", bucketId=self.id, prefix=row["name"], maxFileCount=2)
        pending = self.api("list_unfinished_large_files", bucketId=self.id, namePrefix=row["name"], maxFileCount=2)
        # A multipart start appears in both B2 listings under the same version ID.
        versions, uploads = finished["files"], pending["files"]
        require(not finished.get("nextFileName") and not pending.get("nextFileId")
                and len(versions) <= 1 and len(uploads) <= 1,
                "Multiple versions for one source.")
        if uploads:
            self.check(row, uploads[0], "start")
            if versions:
                self.check(dict(row, version=uploads[0]["fileId"]), versions[0], "start")
            return uploads[0]
        if versions:
            self.check(row, versions[0])
            return versions[0]
        require(not row.get("version"), "Prior B2 version missing.")
        return None

    def parts(self, row):
        answer = self.api("list_parts", fileId=row["version"], maxPartCount=1000)
        require(not answer.get("nextPartNumber"), "Unexpected extra parts.")
        done = set()
        for part in answer["parts"]:
            n = part["partNumber"]
            require(1 <= n <= len(row["parts"]) and n not in done and part["fileId"] == row["version"]
                    and part["contentSha1"] == row["parts"][n-1]
                    and part["contentLength"] == min(PART, row["size"] - (n-1)*PART), "Invalid B2 part.")
            done.add(n)
        return done

    def send_part(self, row, number):
        size = min(PART, row["size"] - (number-1)*PART)
        sha = row["parts"][number-1]
        for attempt in range(5):
            try:
                endpoint = self.api("get_upload_part_url", fileId=row["version"])
                conn, path = _connection(endpoint["uploadUrl"])
                try:
                    conn.putrequest("POST", path)
                    for k, v in {"Authorization": endpoint["authorizationToken"], "X-Bz-Part-Number": str(number),
                                 "Content-Length": str(size), "X-Bz-Content-Sha1": sha}.items():
                        conn.putheader(k, v)
                    conn.endheaders()
                    with Path(row["path"]).open("rb") as src:
                        src.seek((number-1)*PART)
                        left = size
                        while left:
                            block = src.read(min(left, BLOCK))
                            require(block, "Short source read.")
                            conn.send(block)
                            left -= len(block)
                    response = conn.getresponse()
                    _check(response)
                    part = json.loads(response.read())
                    require(part["partNumber"] == number and part["fileId"] == row["version"]
                            and part["contentSha1"] == sha and part["contentLength"] == size, "Part rejected.")
                    return
                finally:
                    conn.close()
            except (http.client.HTTPException, OSError):
                if attempt == 4:
                    raise
                time.sleep(2**attempt)
                if number in self.parts(row):
                    return

    def upload(self, row, save_version):
        obj = self.current(row)
        if obj is None:
            obj = self.api("start_large_file", bucketId=self.id, fileName=row["name"],
                           contentType="video/mp4" if row["name"].endswith(".mp4") else "video/x-matroska",
                           fileInfo={"sha256": row["sha256"], "large_file_sha1": row["sha1"]})
            self.check(row, obj, "start")
        row["version"] = obj["fileId"]
        save_version(row)
        if obj["action"] == "start":
            wanted = set(range(1, len(row["parts"])+1))
            missing = sorted(wanted - self.parts(row))
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda n: self.send_part(row, n), missing))
            require(self.parts(row) == wanted, "Missing parts.")
            self.api("finish_large_file", fileId=row["version"], partSha1Array=row["parts"])
        self.verify(row)

    def fetch(self, row, target=None):
        """Stream by immutable version, optionally writing to a private temporary file."""
        self.verify(row)
        conn, path = _connection(self.download + quote(row["version"], safe=""))
        try:
            conn.request("GET", path, headers={"Authorization": self.token})
            response = conn.getresponse()
            _check(response)
            require(response.getheader("X-Bz-File-Id") == row["version"] and
                    int(response.getheader("Content-Length", "-1")) == row["size"], "Wrong B2 download.")
            h, total = hashlib.sha256(), 0
            while True:
                data = response.read(BLOCK)
                if not data:
                    break
                total += len(data)
                require(total <= row["size"], "Oversized download.")
                h.update(data)
                if target is not None:
                    target.write(data)
            require(total == row["size"] and h.hexdigest() == row["sha256"], "Downloaded source failed verification.")
        finally:
            conn.close()
