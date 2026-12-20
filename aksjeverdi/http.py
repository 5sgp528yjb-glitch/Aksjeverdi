import os, time, urllib.request, urllib.error

STANDARD_UA = "Aksjeverdi-screener aksjeverdi@example.com"  # sett SEC_USER_AGENT til ditt navn og e-post


def hent(url, headers=None, forsok=4, timeout=60):
    h = {"User-Agent": os.environ.get("SEC_USER_AGENT") or STANDARD_UA,
         "Accept-Encoding": "identity"}
    h.update(headers or {})
    for i in range(forsok):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as s:
                return s.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or i == forsok - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if i == forsok - 1:
                raise
        time.sleep(2 ** i)
