import urllib.request
import re

url = "https://sraf.nd.edu/loughranmcdonald-master-dictionary/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=10) as resp:
    html = resp.read().decode("utf-8")
    links = [l for l in re.findall(r'href=[\'"]([^\'"]+)[\'"]', html) if "csv" in l.lower() or "zip" in l.lower() or "master" in l.lower()]
    print("Found links:", links)
