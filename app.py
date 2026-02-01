#!/usr/bin/env python3
"""
Paywall Bypass - Aplikacja webowa
Backend FastAPI + Frontend w jednym pliku
"""

import asyncio
import re
import urllib.parse
from dataclasses import dataclass, asdict
from typing import Optional
from contextlib import asynccontextmanager

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, HttpUrl
import uvicorn


# ============== Modele danych ==============

class FetchRequest(BaseModel):
    url: HttpUrl


@dataclass
class Article:
    title: str
    author: Optional[str]
    date: Optional[str]
    content: str
    source_url: str
    archive_url: str
    service_name: str
    
    def to_dict(self):
        return asdict(self)


@dataclass
class ServiceResult:
    service_name: str
    success: bool
    message: str
    archive_url: Optional[str] = None


# ============== Serwisy archiwizujące ==============

class ArchiveService:
    name: str = "Unknown"
    
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
    
    def get_archive_url(self, original_url: str) -> str:
        raise NotImplementedError
    
    async def fetch(self, original_url: str) -> Optional[str]:
        archive_url = self.get_archive_url(original_url)
        try:
            response = await self.client.get(archive_url, timeout=30.0, follow_redirects=True)
            if response.status_code == 200:
                return response.text
        except httpx.RequestError:
            pass
        return None


class ArchivePh(ArchiveService):
    name = "archive.ph"
    
    def get_archive_url(self, original_url: str) -> str:
        encoded = urllib.parse.quote(original_url, safe='')
        return f"https://archive.ph/newest/{encoded}"
    
    async def fetch(self, original_url: str) -> Optional[str]:
        archive_url = self.get_archive_url(original_url)
        try:
            response = await self.client.get(archive_url, timeout=30.0, follow_redirects=True)
            if response.status_code == 200 and '/newest/' not in str(response.url):
                return response.text
        except httpx.RequestError:
            pass
        return None


class ArchiveOrg(ArchiveService):
    name = "archive.org"
    
    def get_archive_url(self, original_url: str) -> str:
        return f"https://web.archive.org/web/{original_url}"
    
    async def fetch(self, original_url: str) -> Optional[str]:
        api_url = f"https://archive.org/wayback/available?url={urllib.parse.quote(original_url)}"
        try:
            api_response = await self.client.get(api_url, timeout=15.0)
            if api_response.status_code == 200:
                data = api_response.json()
                snapshots = data.get('archived_snapshots', {})
                closest = snapshots.get('closest', {})
                if closest.get('available'):
                    archive_url = closest.get('url', '').replace('http://', 'https://')
                    response = await self.client.get(archive_url, timeout=30.0)
                    if response.status_code == 200:
                        return response.text
        except (httpx.RequestError, ValueError):
            pass
        return None


class JinaReader(ArchiveService):
    name = "Jina Reader"
    
    def get_archive_url(self, original_url: str) -> str:
        return f"https://r.jina.ai/{original_url}"
    
    async def fetch(self, original_url: str) -> Optional[str]:
        try:
            response = await self.client.get(
                self.get_archive_url(original_url),
                timeout=30.0,
                headers={'Accept': 'text/html'}
            )
            if response.status_code == 200:
                content = response.text
                if content and len(content) > 200:
                    return f"<html><body><article>{content}</article></body></html>"
        except httpx.RequestError:
            pass
        return None


class GoogleCache(ArchiveService):
    name = "Google Cache"
    
    def get_archive_url(self, original_url: str) -> str:
        encoded = urllib.parse.quote(original_url, safe='')
        return f"https://webcache.googleusercontent.com/search?q=cache:{encoded}"


class RemovePaywalls(ArchiveService):
    name = "RemovePaywalls"
    
    def get_archive_url(self, original_url: str) -> str:
        encoded = urllib.parse.quote(original_url, safe='')
        return f"https://removepaywalls.com/?url={encoded}"


# ============== Ekstraktor artykułów ==============

class ArticleExtractor:
    REMOVE_TAGS = [
        'script', 'style', 'nav', 'header', 'footer', 'aside',
        'iframe', 'noscript', 'svg', 'form', 'button', 'input'
    ]
    
    REMOVE_CLASSES = [
        'ad', 'ads', 'advert', 'advertisement', 'banner', 'popup',
        'social', 'share', 'sharing', 'sidebar', 'widget', 'related',
        'newsletter', 'subscribe', 'subscription', 'paywall', 'modal',
        'cookie', 'gdpr', 'consent', 'promo', 'promotion', 'sponsor',
        'comment', 'comments', 'footer', 'header', 'nav', 'navigation',
        'menu', 'breadcrumb', 'recommended', 'trending', 'popular'
    ]
    
    CONTENT_SELECTORS = [
        'article', '[role="main"]', '.article-content', '.article-body',
        '.post-content', '.entry-content', '.story-body', '.content-body',
        '.article__body', '.article-text', '.story-content', '#article-body',
        '#story-body', '.main-content', 'main',
    ]
    
    TITLE_SELECTORS = [
        'h1.article-title', 'h1.entry-title', 'h1.post-title', 'h1.headline',
        '.article-header h1', 'article h1', 'h1',
    ]
    
    AUTHOR_SELECTORS = [
        '.author-name', '.byline', '[rel="author"]', '.article-author',
        '.author', '[itemprop="author"]',
    ]
    
    DATE_SELECTORS = [
        'time[datetime]', '.publish-date', '.article-date', '.date',
        '[itemprop="datePublished"]',
    ]
    
    def __init__(self, html: str):
        self.soup = BeautifulSoup(html, 'html.parser')
        self._clean_html()
    
    def _clean_html(self):
        for tag in self.REMOVE_TAGS:
            for element in self.soup.find_all(tag):
                element.decompose()
        
        for class_name in self.REMOVE_CLASSES:
            for element in self.soup.find_all(class_=re.compile(class_name, re.I)):
                element.decompose()
            for element in self.soup.find_all(id=re.compile(class_name, re.I)):
                element.decompose()
    
    def get_title(self) -> str:
        for selector in self.TITLE_SELECTORS:
            element = self.soup.select_one(selector)
            if element:
                return element.get_text(strip=True)
        title_tag = self.soup.find('title')
        if title_tag:
            return title_tag.get_text(strip=True)
        return "Nieznany tytuł"
    
    def get_author(self) -> Optional[str]:
        for selector in self.AUTHOR_SELECTORS:
            element = self.soup.select_one(selector)
            if element:
                return element.get_text(strip=True)
        return None
    
    def get_date(self) -> Optional[str]:
        for selector in self.DATE_SELECTORS:
            element = self.soup.select_one(selector)
            if element:
                if element.get('datetime'):
                    return element['datetime']
                return element.get_text(strip=True)
        return None
    
    def get_content(self) -> str:
        content_element = None
        for selector in self.CONTENT_SELECTORS:
            content_element = self.soup.select_one(selector)
            if content_element:
                break
        
        if not content_element:
            content_element = self.soup.body or self.soup
        
        return self._element_to_text(content_element)
    
    def _element_to_text(self, element) -> str:
        lines = []
        
        for child in element.descendants:
            if child.name == 'p':
                text = child.get_text(strip=True)
                if text:
                    lines.append(text)
                    lines.append('')
            elif child.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                text = child.get_text(strip=True)
                if text:
                    level = int(child.name[1])
                    prefix = '#' * level
                    lines.append(f"\n{prefix} {text}\n")
            elif child.name == 'blockquote':
                text = child.get_text(strip=True)
                if text:
                    lines.append(f"> {text}\n")
            elif child.name == 'li':
                text = child.get_text(strip=True)
                if text:
                    lines.append(f"• {text}")
        
        if not lines:
            return element.get_text(separator='\n\n', strip=True)
        
        result = '\n'.join(lines)
        result = re.sub(r'\n{3,}', '\n\n', result)
        return result.strip()


# ============== Główna logika ==============

class PaywallBypass:
    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None
    
    async def init_client(self):
        self.client = httpx.AsyncClient(
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
            },
            follow_redirects=True
        )
    
    async def close_client(self):
        if self.client:
            await self.client.aclose()
    
    def get_services(self):
        return [
            ArchivePh(self.client),
            ArchiveOrg(self.client),
            JinaReader(self.client),
            GoogleCache(self.client),
            RemovePaywalls(self.client),
        ]
    
    async def fetch_article(self, url: str):
        """Generator zwracający postęp i wynik"""
        services = self.get_services()
        
        for i, service in enumerate(services):
            yield {
                "type": "progress",
                "service": service.name,
                "index": i,
                "total": len(services)
            }
            
            try:
                html = await service.fetch(url)
                
                if html:
                    extractor = ArticleExtractor(html)
                    article = Article(
                        title=extractor.get_title(),
                        author=extractor.get_author(),
                        date=extractor.get_date(),
                        content=extractor.get_content(),
                        source_url=url,
                        archive_url=service.get_archive_url(url),
                        service_name=service.name
                    )
                    
                    yield {
                        "type": "success",
                        "article": article.to_dict()
                    }
                    return
                    
            except Exception as e:
                yield {
                    "type": "error",
                    "service": service.name,
                    "message": str(e)
                }
        
        yield {
            "type": "not_found",
            "message": "Nie znaleziono artykułu w żadnym z serwisów"
        }


# ============== FastAPI App ==============

bypass = PaywallBypass()

@asynccontextmanager
async def lifespan(app: FastAPI):
    await bypass.init_client()
    yield
    await bypass.close_client()

app = FastAPI(
    title="Paywall Bypass",
    description="Aplikacja do pobierania artykułów z serwisów archiwizujących",
    version="2.0",
    lifespan=lifespan
)


# ============== Frontend HTML ==============

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="pl" data-theme="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Paywall Bypass</title>
    <style>
        :root {
            --bg-primary: #0f0f1a;
            --bg-secondary: #1a1a2e;
            --bg-tertiary: #16213e;
            --accent: #e94560;
            --accent-hover: #ff6b6b;
            --text-primary: #eaeaea;
            --text-secondary: #8a8aaa;
            --border: #0f3460;
            --success: #00d26a;
            --warning: #ffbe0b;
            --error: #ff006e;
        }
        
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            min-height: 100vh;
            line-height: 1.6;
        }
        
        .container {
            max-width: 900px;
            margin: 0 auto;
            padding: 2rem;
        }
        
        /* Header */
        .header {
            text-align: center;
            margin-bottom: 3rem;
        }
        
        .header h1 {
            font-size: 2.5rem;
            background: linear-gradient(135deg, var(--accent), var(--accent-hover));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin-bottom: 0.5rem;
        }
        
        .header p {
            color: var(--text-secondary);
            font-size: 1.1rem;
        }
        
        /* Search Box */
        .search-box {
            background: var(--bg-secondary);
            border-radius: 16px;
            padding: 2rem;
            margin-bottom: 2rem;
            border: 1px solid var(--border);
        }
        
        .input-group {
            display: flex;
            gap: 1rem;
        }
        
        .url-input {
            flex: 1;
            background: var(--bg-tertiary);
            border: 2px solid var(--border);
            border-radius: 12px;
            padding: 1rem 1.5rem;
            font-size: 1rem;
            color: var(--text-primary);
            outline: none;
            transition: all 0.3s ease;
        }
        
        .url-input:focus {
            border-color: var(--accent);
            box-shadow: 0 0 0 3px rgba(233, 69, 96, 0.2);
        }
        
        .url-input::placeholder {
            color: var(--text-secondary);
        }
        
        .fetch-btn {
            background: linear-gradient(135deg, var(--accent), #c73e54);
            color: white;
            border: none;
            border-radius: 12px;
            padding: 1rem 2rem;
            font-size: 1rem;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s ease;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        
        .fetch-btn:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 8px 25px rgba(233, 69, 96, 0.4);
        }
        
        .fetch-btn:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }
        
        /* Progress */
        .progress-container {
            display: none;
            margin-top: 1.5rem;
        }
        
        .progress-container.active {
            display: block;
        }
        
        .progress-bar {
            height: 6px;
            background: var(--bg-tertiary);
            border-radius: 3px;
            overflow: hidden;
            margin-bottom: 1rem;
        }
        
        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, var(--accent), var(--accent-hover));
            border-radius: 3px;
            transition: width 0.3s ease;
            width: 0%;
        }
        
        .progress-text {
            color: var(--text-secondary);
            font-size: 0.9rem;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        
        .spinner {
            width: 16px;
            height: 16px;
            border: 2px solid var(--border);
            border-top-color: var(--accent);
            border-radius: 50%;
            animation: spin 1s linear infinite;
        }
        
        @keyframes spin {
            to { transform: rotate(360deg); }
        }
        
        /* Services List */
        .services-info {
            background: var(--bg-secondary);
            border-radius: 16px;
            padding: 1.5rem;
            margin-bottom: 2rem;
            border: 1px solid var(--border);
        }
        
        .services-info h3 {
            color: var(--text-secondary);
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 1px;
            margin-bottom: 1rem;
        }
        
        .services-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 0.75rem;
        }
        
        .service-tag {
            background: var(--bg-tertiary);
            padding: 0.5rem 1rem;
            border-radius: 8px;
            font-size: 0.85rem;
            color: var(--text-secondary);
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        
        .service-tag .dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--border);
        }
        
        .service-tag.checking .dot {
            background: var(--warning);
            animation: pulse 1s infinite;
        }
        
        .service-tag.found .dot {
            background: var(--success);
        }
        
        .service-tag.not-found .dot {
            background: var(--error);
        }
        
        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }
        
        /* Article */
        .article-container {
            display: none;
            background: var(--bg-secondary);
            border-radius: 16px;
            overflow: hidden;
            border: 1px solid var(--border);
        }
        
        .article-container.active {
            display: block;
            animation: fadeIn 0.5s ease;
        }
        
        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(20px); }
            to { opacity: 1; transform: translateY(0); }
        }
        
        .article-header {
            background: var(--bg-tertiary);
            padding: 2rem;
            border-bottom: 1px solid var(--border);
        }
        
        .article-title {
            font-size: 1.75rem;
            margin-bottom: 1rem;
            line-height: 1.3;
        }
        
        .article-meta {
            display: flex;
            flex-wrap: wrap;
            gap: 1.5rem;
            color: var(--text-secondary);
            font-size: 0.9rem;
        }
        
        .article-meta span {
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        
        .article-content {
            padding: 2rem;
            max-height: 600px;
            overflow-y: auto;
            white-space: pre-wrap;
            font-size: 1.05rem;
            line-height: 1.8;
        }
        
        .article-content::-webkit-scrollbar {
            width: 8px;
        }
        
        .article-content::-webkit-scrollbar-track {
            background: var(--bg-tertiary);
        }
        
        .article-content::-webkit-scrollbar-thumb {
            background: var(--border);
            border-radius: 4px;
        }
        
        .article-content::-webkit-scrollbar-thumb:hover {
            background: var(--accent);
        }
        
        .article-actions {
            padding: 1.5rem 2rem;
            background: var(--bg-tertiary);
            border-top: 1px solid var(--border);
            display: flex;
            gap: 1rem;
            flex-wrap: wrap;
        }
        
        .action-btn {
            background: var(--bg-secondary);
            color: var(--text-primary);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 0.75rem 1.25rem;
            font-size: 0.9rem;
            cursor: pointer;
            transition: all 0.2s ease;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        
        .action-btn:hover {
            background: var(--border);
            border-color: var(--accent);
        }
        
        /* Error */
        .error-box {
            display: none;
            background: rgba(255, 0, 110, 0.1);
            border: 1px solid var(--error);
            border-radius: 12px;
            padding: 1.5rem;
            margin-top: 1.5rem;
            color: var(--error);
        }
        
        .error-box.active {
            display: block;
        }
        
        .error-box h4 {
            margin-bottom: 0.5rem;
        }
        
        /* Toast */
        .toast {
            position: fixed;
            bottom: 2rem;
            right: 2rem;
            background: var(--bg-secondary);
            border: 1px solid var(--success);
            color: var(--text-primary);
            padding: 1rem 1.5rem;
            border-radius: 12px;
            transform: translateY(100px);
            opacity: 0;
            transition: all 0.3s ease;
            z-index: 1000;
        }
        
        .toast.show {
            transform: translateY(0);
            opacity: 1;
        }
        
        /* Responsive */
        @media (max-width: 600px) {
            .container {
                padding: 1rem;
            }
            
            .header h1 {
                font-size: 1.75rem;
            }
            
            .input-group {
                flex-direction: column;
            }
            
            .fetch-btn {
                width: 100%;
                justify-content: center;
            }
            
            .article-title {
                font-size: 1.35rem;
            }
            
            .article-meta {
                flex-direction: column;
                gap: 0.75rem;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <h1>🔓 Paywall Bypass</h1>
            <p>Pobierz artykuły zza paywalla z serwisów archiwizujących</p>
        </header>
        
        <div class="search-box">
            <div class="input-group">
                <input 
                    type="url" 
                    class="url-input" 
                    id="urlInput"
                    placeholder="https://example.com/premium-article..."
                    autocomplete="off"
                >
                <button class="fetch-btn" id="fetchBtn" onclick="fetchArticle()">
                    <span>🔍</span>
                    <span>Pobierz</span>
                </button>
            </div>
            
            <div class="progress-container" id="progressContainer">
                <div class="progress-bar">
                    <div class="progress-fill" id="progressFill"></div>
                </div>
                <div class="progress-text">
                    <div class="spinner"></div>
                    <span id="progressText">Rozpoczynam wyszukiwanie...</span>
                </div>
            </div>
            
            <div class="error-box" id="errorBox">
                <h4>❌ Nie znaleziono artykułu</h4>
                <p id="errorText"></p>
            </div>
        </div>
        
        <div class="services-info">
            <h3>Sprawdzane serwisy (stan na 2026)</h3>
            <div class="services-grid" id="servicesGrid">
                <div class="service-tag" data-service="archive.ph">
                    <span class="dot"></span>
                    archive.ph
                </div>
                <div class="service-tag" data-service="archive.org">
                    <span class="dot"></span>
                    archive.org
                </div>
                <div class="service-tag" data-service="Jina Reader">
                    <span class="dot"></span>
                    Jina Reader
                </div>
                <div class="service-tag" data-service="Google Cache">
                    <span class="dot"></span>
                    Google Cache
                </div>
                <div class="service-tag" data-service="RemovePaywalls">
                    <span class="dot"></span>
                    RemovePaywalls
                </div>
            </div>
        </div>
        
        <div class="article-container" id="articleContainer">
            <div class="article-header">
                <h1 class="article-title" id="articleTitle"></h1>
                <div class="article-meta">
                    <span id="articleAuthor"></span>
                    <span id="articleDate"></span>
                    <span id="articleSource"></span>
                </div>
            </div>
            <div class="article-content" id="articleContent"></div>
            <div class="article-actions">
                <button class="action-btn" onclick="copyContent()">
                    📋 Kopiuj treść
                </button>
                <button class="action-btn" onclick="downloadArticle()">
                    💾 Pobierz jako TXT
                </button>
                <button class="action-btn" onclick="openArchive()">
                    🌐 Otwórz archiwum
                </button>
            </div>
        </div>
    </div>
    
    <div class="toast" id="toast"></div>
    
    <script>
        let currentArticle = null;
        
        // Enter key support
        document.getElementById('urlInput').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') fetchArticle();
        });
        
        function resetUI() {
            document.getElementById('progressContainer').classList.remove('active');
            document.getElementById('errorBox').classList.remove('active');
            document.getElementById('articleContainer').classList.remove('active');
            document.querySelectorAll('.service-tag').forEach(tag => {
                tag.classList.remove('checking', 'found', 'not-found');
            });
        }
        
        function updateServiceStatus(serviceName, status) {
            const tag = document.querySelector(`[data-service="${serviceName}"]`);
            if (tag) {
                tag.classList.remove('checking', 'found', 'not-found');
                tag.classList.add(status);
            }
        }
        
        function showToast(message) {
            const toast = document.getElementById('toast');
            toast.textContent = message;
            toast.classList.add('show');
            setTimeout(() => toast.classList.remove('show'), 3000);
        }
        
        async function fetchArticle() {
            const urlInput = document.getElementById('urlInput');
            const fetchBtn = document.getElementById('fetchBtn');
            let url = urlInput.value.trim();
            
            if (!url) {
                showToast('Wprowadź URL artykułu');
                return;
            }
            
            // Add https if missing
            if (!url.startsWith('http://') && !url.startsWith('https://')) {
                url = 'https://' + url;
                urlInput.value = url;
            }
            
            resetUI();
            fetchBtn.disabled = true;
            document.getElementById('progressContainer').classList.add('active');
            
            try {
                const response = await fetch('/api/fetch', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ url: url })
                });
                
                const data = await response.json();
                
                if (data.success && data.article) {
                    currentArticle = data.article;
                    displayArticle(data.article);
                    
                    // Mark successful service
                    updateServiceStatus(data.article.service_name, 'found');
                } else {
                    showError(data.message || 'Nie znaleziono artykułu');
                    document.querySelectorAll('.service-tag').forEach(tag => {
                        tag.classList.add('not-found');
                    });
                }
                
            } catch (error) {
                showError('Błąd połączenia: ' + error.message);
            } finally {
                fetchBtn.disabled = false;
                document.getElementById('progressContainer').classList.remove('active');
            }
        }
        
        function displayArticle(article) {
            document.getElementById('articleTitle').textContent = article.title;
            document.getElementById('articleContent').textContent = article.content;
            
            const authorEl = document.getElementById('articleAuthor');
            const dateEl = document.getElementById('articleDate');
            const sourceEl = document.getElementById('articleSource');
            
            authorEl.innerHTML = article.author ? `👤 ${article.author}` : '';
            dateEl.innerHTML = article.date ? `📅 ${article.date}` : '';
            sourceEl.innerHTML = `📦 ${article.service_name}`;
            
            document.getElementById('articleContainer').classList.add('active');
            
            // Scroll to article
            document.getElementById('articleContainer').scrollIntoView({ 
                behavior: 'smooth',
                block: 'start'
            });
        }
        
        function showError(message) {
            const errorBox = document.getElementById('errorBox');
            document.getElementById('errorText').textContent = message + 
                '\\n\\nMożliwe przyczyny:\\n• Artykuł nie został jeszcze zarchiwizowany\\n• Strona używa "hard paywall"\\n• Nieprawidłowy URL';
            errorBox.classList.add('active');
        }
        
        function copyContent() {
            if (!currentArticle) return;
            navigator.clipboard.writeText(currentArticle.content);
            showToast('✓ Treść skopiowana do schowka');
        }
        
        function downloadArticle() {
            if (!currentArticle) return;
            
            const content = `# ${currentArticle.title}

Autor: ${currentArticle.author || 'Nieznany'}
Data: ${currentArticle.date || 'Nieznana'}
Źródło: ${currentArticle.source_url}
Archiwum: ${currentArticle.archive_url}

---

${currentArticle.content}`;
            
            const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `${currentArticle.title.slice(0, 50)}.txt`;
            a.click();
            URL.revokeObjectURL(url);
            
            showToast('✓ Artykuł pobrany');
        }
        
        function openArchive() {
            if (!currentArticle) return;
            window.open(currentArticle.archive_url, '_blank');
        }
    </script>
</body>
</html>
"""


# ============== Endpointy ==============

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTML_TEMPLATE


@app.post("/api/fetch")
async def fetch_article(request: FetchRequest):
    url = str(request.url)
    
    async for result in bypass.fetch_article(url):
        if result["type"] == "success":
            return JSONResponse({
                "success": True,
                "article": result["article"]
            })
    
    return JSONResponse({
        "success": False,
        "message": "Nie znaleziono artykułu w żadnym z serwisów archiwizujących"
    })


@app.get("/api/services")
async def get_services():
    """Zwraca listę dostępnych serwisów"""
    return {
        "services": [
            {"name": "archive.ph", "description": "Archive.today - główne archiwum"},
            {"name": "archive.org", "description": "Wayback Machine"},
            {"name": "Jina Reader", "description": "AI extraction"},
            {"name": "Google Cache", "description": "Cache Google"},
            {"name": "RemovePaywalls", "description": "Agregator archiwów"},
        ],
        "note": "12ft.io został zamknięty w lipcu 2025"
    }


# ============== Uruchomienie ==============

if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
