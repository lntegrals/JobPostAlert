"""
HTTP client with retries, backoff, and timeout handling.

Provides a reliable HTTP client for fetching job data from APIs.
"""

import time
import logging
from typing import Optional, Tuple, Dict, Any
from dataclasses import dataclass

import requests
from requests.exceptions import RequestException, Timeout, ConnectionError

from .config import get_config

logger = logging.getLogger(__name__)


@dataclass
class HttpResponse:
    """HTTP response wrapper."""
    status_code: int
    body: str
    json_data: Optional[Any] = None
    error: Optional[str] = None
    elapsed_seconds: float = 0.0


class HttpClient:
    """HTTP client with retry logic and configurable settings."""
    
    def __init__(
        self,
        timeout_seconds: Optional[int] = None,
        retries: Optional[int] = None,
        backoff_seconds: Optional[int] = None,
        user_agent: Optional[str] = None,
    ):
        config = get_config()
        reliability = config.reliability
        
        self.timeout = timeout_seconds or reliability.http_timeout_seconds
        self.retries = retries or reliability.http_retries
        self.backoff = backoff_seconds or reliability.http_backoff_seconds
        self.user_agent = user_agent or reliability.http_user_agent
        
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        })
    
    def get(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, str]] = None,
    ) -> HttpResponse:
        """
        Perform a GET request with retries.
        
        Returns HttpResponse with status_code, body, and optional error.
        """
        merged_headers = dict(self._session.headers)
        if headers:
            merged_headers.update(headers)
        
        last_error = None
        for attempt in range(self.retries + 1):
            try:
                start_time = time.time()
                response = self._session.get(
                    url,
                    headers=merged_headers,
                    params=params,
                    timeout=self.timeout,
                )
                elapsed = time.time() - start_time
                
                # Try to parse JSON
                json_data = None
                try:
                    json_data = response.json()
                except (ValueError, TypeError):
                    pass
                
                return HttpResponse(
                    status_code=response.status_code,
                    body=response.text,
                    json_data=json_data,
                    elapsed_seconds=elapsed,
                )
                
            except Timeout as e:
                last_error = f"Timeout after {self.timeout}s: {e}"
                logger.warning(f"Attempt {attempt + 1}/{self.retries + 1} timeout for {url}: {e}")
            except ConnectionError as e:
                last_error = f"Connection error: {e}"
                logger.warning(f"Attempt {attempt + 1}/{self.retries + 1} connection error for {url}: {e}")
            except RequestException as e:
                last_error = f"Request error: {e}"
                logger.warning(f"Attempt {attempt + 1}/{self.retries + 1} request error for {url}: {e}")
            
            # Exponential backoff
            if attempt < self.retries:
                sleep_time = self.backoff * (2 ** attempt)
                logger.debug(f"Retrying in {sleep_time}s...")
                time.sleep(sleep_time)
        
        # All retries exhausted
        logger.error(f"All {self.retries + 1} attempts failed for {url}: {last_error}")
        return HttpResponse(
            status_code=0,
            body="",
            error=last_error,
        )
    
    def close(self):
        """Close the HTTP session."""
        self._session.close()


# Global client instance (lazy-loaded)
_client: Optional[HttpClient] = None


def get_http_client() -> HttpClient:
    """Get the global HTTP client instance."""
    global _client
    if _client is None:
        _client = HttpClient()
    return _client
