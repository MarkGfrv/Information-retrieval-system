from urllib.parse import urlparse
import time
import threading
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional, Dict, Callable, Iterable
import requests
from bs4 import BeautifulSoup
from ..database import database

DEFAULT_HEADERS = {
    "User-Agent": "MySpider/1.0 (+https://example.local/; contact@example.local)"
}

class Spider:
    def __init__(self,
                 user_agent: str = DEFAULT_HEADERS["User-Agent"],
                 max_workers: int = 4,
                 default_delay: float = 1.0,
                 max_retries: int = 2,
                 backoff_factor: float = 1.5,
                 allowed_domains: Optional[Iterable[str]] = None,
                 same_domain_only: bool = False,
                 respect_robots: bool = True):
        self.user_agent = user_agent
        self.headers = {"User-Agent": user_agent}
        self.max_workers = max_workers
        self.default_delay = float(default_delay)
        self.max_retries = int(max_retries)
        self.backoff_factor = float(backoff_factor)
        self.allowed_domains = set(allowed_domains) if allowed_domains else None
        self.same_domain_only = same_domain_only
        self.respect_robots = respect_robots
        self._robots_cache: Dict[str, Dict] = {} 
        self._last_access: Dict[str, float] = {}
        self._locks: Dict[str, threading.Lock] = {}
        self._global_lock = threading.Lock()

    @staticmethod
    def _get_domain_and_scheme(url: str):
        p = urlparse(url)
        domain = p.netloc.lower()
        scheme = p.scheme or "http"
        return domain, scheme

    def _get_lock_for_domain(self, domain: str) -> threading.Lock:
        with self._global_lock:
            if domain not in self._locks:
                self._locks[domain] = threading.Lock()
            return self._locks[domain]

    def _fetch_robots_txt(self, domain: str, scheme: str) -> str:
        robots_url = f"{scheme}://{domain}/robots.txt"
        try:
            resp = requests.get(robots_url, headers=self.headers, timeout=8)
            if resp.status_code == 200:
                return resp.text
        except Exception:
            pass
        return ""

    def _parse_crawl_delay(self, robots_txt: str, user_agent: str) -> Optional[float]:
        lines = [ln.strip() for ln in robots_txt.splitlines()]
        ua = None
        crawl_delay = None
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line or line.startswith("#"):
                i += 1
                continue
            m = re.match(r'(?i)User-agent\s*:\s*(.+)', line)
            if m:
                ua = m.group(1).strip()
                # start block: collect until next User-agent
                j = i + 1
                block_lines = []
                while j < len(lines):
                    if re.match(r'(?i)User-agent\s*:', lines[j]):
                        break
                    block_lines.append(lines[j])
                    j += 1
                if ua == "*" or ua.lower() == user_agent.lower():
                    for bl in block_lines:
                        mcd = re.match(r'(?i)Crawl-delay\s*:\s*([0-9]+(?:\.[0-9]+)?)', bl)
                        if mcd:
                            try:
                                crawl_delay = float(mcd.group(1))
                                return crawl_delay
                            except:
                                pass
                i = j
            else:
                i += 1
        return None

    def _is_allowed_by_robots(self, robots_txt: str, url: str) -> bool:
        if not robots_txt:
            return True
        try:
            from urllib.robotparser import RobotFileParser
            rp = RobotFileParser()
            rp.parse(robots_txt.splitlines())
            return rp.can_fetch(self.user_agent, url) or rp.can_fetch("*", url)
        except Exception:
            return True

    def _wait_for_domain(self, domain: str, delay: float):
        lock = self._get_lock_for_domain(domain)
        with lock:
            last = self._last_access.get(domain)
            now = time.time()
            if last:
                elapsed = now - last
                need = delay - elapsed
                if need > 0:
                    time.sleep(need)
            # update last access
            self._last_access[domain] = time.time()

    def fetch_page(self, url: str, timeout: int = 10) -> Dict:
        domain, scheme = self._get_domain_and_scheme(url)
        if self.allowed_domains is not None and domain not in self.allowed_domains:
            return {"status": "skipped", "url": url, "error": f"domain {domain} not in allowed_domains"}

        robots_info = self._robots_cache.get(domain)
        if robots_info is None:
            robots_text = ""
            if self.respect_robots:
                robots_text = self._fetch_robots_txt(domain, scheme)
            crawl_delay = self._parse_crawl_delay(robots_text, self.user_agent) if robots_text else None
            robots_info = {"text": robots_text, "crawl_delay": crawl_delay}
            self._robots_cache[domain] = robots_info
        else:
            robots_text = robots_info.get("text", "")
            crawl_delay = robots_info.get("crawl_delay")

        if self.respect_robots:
            allowed = self._is_allowed_by_robots(robots_text, url)
            if not allowed:
                return {"status": "skipped", "url": url, "error": "disallowed by robots.txt"}

        delay = crawl_delay if (crawl_delay is not None) else self.default_delay

        self._wait_for_domain(domain, delay)

        tries = 0
        backoff = 1.0
        while tries <= self.max_retries:
            try:
                resp = requests.get(url, headers=self.headers, timeout=timeout)
                final_url = resp.url
                status_code = resp.status_code
                if status_code >= 400:
                    raise RuntimeError(f"HTTP status {status_code}")

                soup = BeautifulSoup(resp.content, "html.parser")
                for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "form"]):
                    tag.decompose()
                title_tag = soup.find("title")
                title = title_tag.get_text(strip=True) if title_tag else final_url
                texts = []
                for elem in soup.find_all(string=True):
                    parent = elem.parent.name if elem.parent else ""
                    if parent in ("script", "style"):
                        continue
                    text = elem.strip()
                    if text:
                        texts.append(text)
                full_text = "\n".join(texts)
                return {
                    "status": "ok",
                    "url": url,
                    "final_url": final_url,
                    "title": title,
                    "text": full_text
                }
            except Exception as e:
                err = e
                tries += 1
                if tries > self.max_retries:
                    return {"status": "error", "url": url, "error": str(err)}
                time.sleep(backoff)
                backoff *= self.backoff_factor

    def fetch_urls(self,
                   urls: Iterable[str],
                   save_to_db: bool = False,
                   rebuild_index: bool = True,
                   progress_callback: Optional[Callable[[str, Dict], None]] = None,
                   same_domain_root: Optional[str] = None) -> List[Dict]:

        url_list = list(urls)
        results = []

        same_domain = None
        if same_domain_root:
            same_domain, _ = self._get_domain_and_scheme(same_domain_root)

        with ThreadPoolExecutor(max_workers=self.max_workers) as ex:
            futures = {ex.submit(self.fetch_page, u): u for u in url_list}
            for fut in as_completed(futures):
                u = futures[fut]
                try:
                    res = fut.result()
                except Exception as e:
                    res = {"status": "error", "url": u, "error": str(e)}
                if same_domain is not None:
                    dom, _ = self._get_domain_and_scheme(u)
                    if dom != same_domain:
                        res = {"status": "skipped", "url": u, "error": "different domain (same_domain_only)"}
                if save_to_db and res.get("status") == "ok":
                    try:
                        database.add_document(title=res.get("title", u), text=res.get("text", ""), url=res.get("final_url", u))
                    except Exception as e:
                        res["db_error"] = str(e)
                if progress_callback:
                    try:
                        progress_callback(u, res)
                    except Exception:
                        pass
                results.append(res)

        return results
