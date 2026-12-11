import urllib.request
from bs4 import BeautifulSoup

url = "https://sraf.nd.edu/loughranmcdonald-master-dictionary/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=10) as resp:
    soup = BeautifulSoup(resp.read(), "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text().strip()
        if any(w in href.lower() or w in text.lower() for w in ["csv", "zip", "xlsx", "master", "download"]):
            print(f"Text: '{text}' -> Link: {href}")
