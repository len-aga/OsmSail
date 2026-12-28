from urllib.request import Request, urlopen


def get(url, timeout=30):
    request = Request(url, headers={"User-Agent": "SailfishNavigationPreview/0.1"})
    return urlopen(request, timeout=timeout)
