from urllib.parse import urljoin, urlparse
from collections import deque
from typing import Set
from spider import Spider
from bs4 import BeautifulSoup
from ..database import database
import time
import requests

class Crawler:
    def __init__(self, start_url: str, spider: Spider, max_pages: int = 1000):
        self.start_url = start_url
        self.spider = spider
        self.max_pages = max_pages
        self.visited: Set[str] = set()
        self.queue = deque([start_url])
        self.domain, _ = spider._get_domain_and_scheme(start_url)
        
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

    def extract_links(self, html_text: str, base_url: str) -> Set[str]:
        soup = BeautifulSoup(html_text, "html.parser")
        links = set()
        for a in soup.find_all("a", href=True):
            href = a['href']
            joined = urljoin(base_url, href)
            parsed = urlparse(joined)
            
            if parsed.netloc.endswith('wikipedia.org') and '#' not in joined:
                links.add(joined)
        return links
    
    def fetch_page(self, url: str, timeout: int = 10) -> dict:
        try:
            resp = requests.get(url, timeout=timeout, headers=self.headers)
            final_url = resp.url
            status_code = resp.status_code
            
            print(f"Status: {status_code}, Size: {len(resp.text)}")
            
            if status_code >= 400:
                return {"status": "error", "url": url, "error": f"HTTP status {status_code}"}

            html_content = resp.text
            if len(html_content) < 100:
                return {"status": "error", "url": url, "error": "Empty HTML content"}

            soup = BeautifulSoup(html_content, "html.parser")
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
                "text": full_text,
                "html": html_content
            }

        except Exception as e:
            print(f"Fetch error for {url}: {e}")
            return {"status": "error", "url": url, "error": str(e)}

    def run(self):
        pages_crawled = 0
        print(f"Starting crawler. Max pages: {self.max_pages}")
        print(f"Initial queue: {len(self.queue)}")

        while self.queue and pages_crawled < self.max_pages:
            url = self.queue.popleft()
            if url in self.visited:
                continue
            self.visited.add(url)

            result = self.fetch_page(url)
            if result['status'] == 'ok':
                pages_crawled += 1
                print(f"Crawled ({pages_crawled}/{self.max_pages}): {url}")

                try:
                    database.add_document(title=result['title'], text=result['text'], url=result['final_url'])
                except Exception as e:
                    print("DB error:", e)

                if pages_crawled < self.max_pages and 'html' in result:
                    new_links = self.extract_links(result['html'], result['final_url'])
                    print(f"Found {len(new_links)} links")
                    
                    added_count = 0
                    for link in new_links:
                        if link not in self.visited and link not in self.queue:
                            self.queue.append(link)
                            added_count += 1
                    
                    print(f"Added {added_count} new links to queue. Queue size: {len(self.queue)}")
                    
                    time.sleep(1)
                    
            else:
                print(f"Skipped/Error: {url} -> {result.get('error')}")

        print(f"Crawler finished. Pages crawled: {pages_crawled}")