"""Управление HTTP-сессиями с поддержкой cloudscraper для обхода Cloudflare."""

import logging
import random
import time

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
]


class SessionManager:
    """Управляет HTTP-сессией: User-Agent, прокси, задержки, cloudscraper."""

    def __init__(
        self,
        proxies: dict | None = None,
        min_delay: float = 3.0,
        max_delay: float = 5.0,
        use_cloudscraper: bool = False,
    ):
        self.proxies = proxies
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.use_cloudscraper = use_cloudscraper
        self.session = self._create_session()

    def _create_session(self):
        """Создать сессию: обычную requests или cloudscraper."""
        ua = random.choice(USER_AGENTS)
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

        if self.use_cloudscraper:
            try:
                import cloudscraper
            except ImportError:
                logger.warning("cloudscraper не установлен. pip install cloudscraper")
                logger.warning("Падаем на обычный requests")
                self.use_cloudscraper = False

        if self.use_cloudscraper:
            session = cloudscraper.create_scraper(
                browser={"browser": "chrome", "platform": "windows", "desktop": True},
                delay=10,
            )
            session.headers.update(headers)
            if self.proxies:
                session.proxies.update(self.proxies)
            logger.info("Сессия: cloudscraper (обход Cloudflare), UA: %s", ua[:50])
        else:
            import requests

            session = requests.Session()
            session.headers.update(headers)
            if self.proxies:
                session.proxies.update(self.proxies)
            logger.info("Сессия: requests (обычная), UA: %s", ua[:50])

        return session

    def get(self, url: str, params: dict | None = None, timeout: int = 30):
        """GET-запрос с задержкой и обработкой ошибок."""
        self._delay()

        try:
            logger.debug("GET %s", url)
            resp = self.session.get(url, params=params, timeout=timeout)

            if resp.status_code == 200:
                return resp
            elif resp.status_code == 429:
                logger.warning("429 Too Many Requests. Ждём 30 сек...")
                time.sleep(30)
                resp = self.session.get(url, params=params, timeout=timeout)
                if resp.status_code == 200:
                    return resp
            elif resp.status_code == 403:
                logger.error("403 Forbidden — возможно, CIAN заблокировал нас")
                if not self.use_cloudscraper:
                    logger.info("Попробуем переключиться на cloudscraper...")
                    self.session = self._create_session_with_cloudscraper()
                    if self.session:
                        resp = self.session.get(url, params=params, timeout=timeout)
                        if resp.status_code == 200:
                            return resp
            else:
                logger.error("HTTP %s для %s", resp.status_code, url)

            return None

        except Exception as e:
            logger.error("Ошибка запроса: %s", e)
            return None

    def _create_session_with_cloudscraper(self):
        """Попытка создать cloudscraper сессию."""
        try:
            import cloudscraper

            ua = random.choice(USER_AGENTS)
            session = cloudscraper.create_scraper(
                browser={"browser": "chrome", "platform": "windows", "desktop": True},
                delay=10,
            )
            session.headers.update(
                {
                    "User-Agent": ua,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
                }
            )
            if self.proxies:
                session.proxies.update(self.proxies)
            logger.info("Переключились на cloudscraper!")
            return session
        except ImportError:
            logger.error("cloudscraper не установлен. pip install cloudscraper")
            return None

    def _delay(self):
        """Случайная задержка между запросами."""
        delay = random.uniform(self.min_delay, self.max_delay)
        logger.debug("Задержка %.1f сек", delay)
        time.sleep(delay)
