import os
import json
import time
import requests
import re
from datetime import datetime
import xml.etree.ElementTree as ET
from semanticscholar import SemanticScholar
from scholarly import scholarly
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class BaseSource:
    def __init__(self, name):
        self.name = name

    def _prepare_query(self, query, simplify=False):
        """Standard query preprocessing and optional simplification."""
        # 1. Fix wildcards inside quotes (most APIs hate this)
        # Convert "serious game*" to serious game*
        query = re.sub(r'\"([^\"]*\*)\"', r'\1', query)

        if simplify:
            # Naive distillation: split by AND, take the first term of each group
            # Handles groups like (A OR B OR C) AND (D OR E) -> A AND D
            groups = re.split(r'\s+AND\s+', query, flags=re.IGNORECASE)
            distilled = []
            for g in groups:
                g = g.strip().strip('()')
                first_term = re.split(r'\s+OR\s+', g, flags=re.IGNORECASE)[0].strip()
                distilled.append(first_term)
            query = " AND ".join(distilled)
        
        return query

    def search(self, query, limit=50, **kwargs):
        """Yields paper dictionaries one by one."""
        raise NotImplementedError

class SemanticScholarSource(BaseSource):
    def __init__(self):
        super().__init__("Semantic Scholar")
        api_key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
        self.sch = SemanticScholar(api_key=api_key) if api_key else SemanticScholar()

    def search(self, query, limit=50, simplify=False, start_year=2000, end_year=2026, fields=["Computer Science", "Education"], **kwargs):
        clean_query = self._prepare_query(query, simplify=simplify)
        year_range = f"{start_year}-{end_year}"
        is_bulk = os.getenv("SEMANTIC_SCHOLAR_API_KEY") is not None
        
        search_kwargs = {
            "year": year_range,
            "fields_of_study": fields,
            "bulk": is_bulk,
            "fields": ['title', 'authors', 'year', 'abstract', 'url', 'venue', 'citationCount', 'externalIds']
        }
        if not is_bulk:
            search_kwargs["limit"] = limit

        try:
            results = self.sch.search_paper(clean_query, **search_kwargs)
            count = 0
            for paper in results:
                if count >= limit: break
                yield {
                    "source": self.name,
                    "title": getattr(paper, 'title', None),
                    "authors": [a['name'] for a in getattr(paper, 'authors', [])] if hasattr(paper, 'authors') else [],
                    "year": getattr(paper, 'year', None),
                    "abstract": getattr(paper, 'abstract', None),
                    "doi": paper.externalIds.get('DOI') if hasattr(paper, 'externalIds') and paper.externalIds else None,
                    "url": getattr(paper, 'url', None),
                    "venue": getattr(paper, 'venue', None),
                    "citations": getattr(paper, 'citationCount', 0),
                    "raw": paper.raw_data if hasattr(paper, 'raw_data') else {}
                }
                count += 1
        except Exception as e:
            print(f"  [{self.name}] Error: {e}")

class ArXivSource(BaseSource):
    def __init__(self):
        super().__init__("ArXiv")
        self.url = "http://export.arxiv.org/api/query"

    def search(self, query, limit=50, simplify=False, start_year=2000, end_year=2026, **kwargs):
        cat_query = " AND (cat:cs.CY OR cat:cs.AI OR cat:cs.HC)"
        clean_query = self._prepare_query(query, simplify=simplify)
        full_query = f"all:{clean_query}{cat_query}"
        batch_size = 100
        count = 0
        
        for start in range(0, limit, batch_size):
            params = {
                "search_query": full_query,
                "start": start,
                "max_results": min(batch_size, limit - start),
                "sortBy": "submittedDate",
                "sortOrder": "descending"
            }
            try:
                response = requests.get(self.url, params=params)
                if response.status_code != 200: break
                
                root = ET.fromstring(response.content)
                ns = {'atom': 'http://www.w3.org/2005/Atom'}
                entries = root.findall('atom:entry', ns)
                if not entries: break
                
                for entry in entries:
                    if count >= limit: break
                    pub_element = entry.find('atom:published', ns)
                    if pub_element is None: continue
                    pub_year = int(pub_element.text[:4])
                    
                    if start_year <= pub_year <= end_year:
                        title_elem = entry.find('atom:title', ns)
                        summary_elem = entry.find('atom:summary', ns)
                        id_elem = entry.find('atom:id', ns)
                        doi_elem = entry.find('{http://arxiv.org/schemas/atom}doi', ns)
                        
                        yield {
                            "source": self.name,
                            "title": title_elem.text.strip().replace('\n', ' ') if title_elem is not None else "No Title",
                            "authors": [a.find('atom:name', ns).text for a in entry.findall('atom:author', ns)],
                            "year": pub_year,
                            "abstract": summary_elem.text.strip() if summary_elem is not None else "",
                            "doi": doi_elem.text if doi_elem is not None else None,
                            "url": id_elem.text if id_elem is not None else None,
                            "venue": "ArXiv",
                            "citations": 0,
                            "raw": ET.tostring(entry, encoding='unicode')
                        }
                        count += 1
                
                if len(entries) < batch_size or count >= limit: break
                time.sleep(1)
            except Exception as e:
                print(f"  [{self.name}] Error: {e}")
                break

class LensSource(BaseSource):
    def __init__(self):
        super().__init__("Lens.org")
        self.api_key = os.getenv("LENS_API_KEY")
        self.url = "https://api.lens.org/scholarly/search"

    def search(self, query, limit=50, simplify=False, start_year=2000, end_year=2026, language="English", **kwargs):
        if not self.api_key: 
            print(f"  [{self.name}] No API key found in .env.")
            return
        
        clean_query = self._prepare_query(query, simplify=simplify)
        headers = {'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json'}
        batch_size = 100
        count = 0
        
        # Less restrictive language filter
        filters = [{"range": {"year_published": {"gte": start_year, "lte": end_year}}}]
        if language.lower() == "english":
            filters.append({"terms": {"languages": ["en"]}})

        for offset in range(0, limit, batch_size):
            payload = {
                "query": {
                    "bool": {
                        "must": [{"query_string": {"query": clean_query}}],
                        "filter": filters
                    }
                },
                "size": min(batch_size, limit - offset),
                "from": offset,
                "include": ["title", "authors", "year_published", "abstract", "external_ids", "source_urls", "source", "citation_count"]
            }
            try:
                response = requests.post(self.url, json=payload, headers=headers)
                if response.status_code != 200:
                    print(f"  [{self.name}] API Error: {response.status_code} - {response.text}")
                    break
                
                data = response.json()
                results = data.get('data', [])
                if not results:
                    print(f"  [{self.name}] No results found for query: {clean_query}")
                    break
                
                for item in results:
                    if count >= limit: break
                    yield {
                        "source": self.name,
                        "title": item.get('title'),
                        "authors": [a.get('display_name') for a in item.get('authors', [])],
                        "year": item.get('year_published'),
                        "abstract": item.get('abstract'),
                        "doi": next((id.get('value') for id in item.get('external_ids', []) if id.get('type') == 'doi'), None),
                        "url": item.get('source_urls', [None])[0],
                        "venue": item.get('source', {}).get('title'),
                        "citations": item.get('citation_count', 0),
                        "raw": item
                    }
                    count += 1
                if len(results) < batch_size or count >= limit: break
                time.sleep(0.5)
            except Exception as e:
                print(f"  [{self.name}] Connection Error: {e}")
                break

class CrossrefSource(BaseSource):
    def __init__(self):
        super().__init__("Crossref")
        self.email = os.getenv("CROSSREF_EMAIL", "test@example.com")
        self.url = "https://api.crossref.org/works"

    def search(self, query, limit=50, simplify=False, start_year=2000, end_year=2026, **kwargs):
        clean_query = self._prepare_query(query, simplify=simplify)
        batch_size = 100
        count = 0
        
        for offset in range(0, limit, batch_size):
            params = {
                "query": clean_query,
                "rows": min(batch_size, limit - offset),
                "offset": offset,
                "mailto": self.email,
                "filter": f"from-pub-date:{start_year}-01-01,until-pub-date:{end_year}-12-31"
            }
            try:
                response = requests.get(self.url, params=params)
                if response.status_code != 200: break
                
                items = response.json().get('message', {}).get('items', [])
                if not items: break
                
                for item in items:
                    if count >= limit: break
                    yield {
                        "source": self.name,
                        "title": item.get('title', [None])[0],
                        "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get('author', [])],
                        "year": item.get('published-print', item.get('published-online', {})).get('date-parts', [[None]])[0][0],
                        "abstract": item.get('abstract'),
                        "doi": item.get('DOI'),
                        "url": item.get('URL'),
                        "venue": item.get('container-title', [None])[0],
                        "citations": item.get('is-referenced-by-count', 0),
                        "raw": item
                    }
                    count += 1
                if len(items) < batch_size or count >= limit: break
            except Exception as e:
                print(f"  [{self.name}] Error: {e}")
                break

class GoogleScholarSource(BaseSource):
    def __init__(self):
        super().__init__("Google Scholar")

    def search(self, query, limit=20, simplify=False, start_year=2000, end_year=2026, **kwargs):
        # Always simplify for GS to avoid huge query strings
        clean_query = self._prepare_query(query, simplify=True)
        try:
            search_query = scholarly.search_pubs(clean_query, year_low=start_year, year_high=end_year)
            count = 0
            for _ in range(min(limit, 20)):
                pub = next(search_query)
                bib = pub.get('bib', {})
                yield {
                    "source": self.name,
                    "title": bib.get('title'),
                    "authors": bib.get('author', []),
                    "year": bib.get('pub_year'),
                    "abstract": bib.get('abstract'),
                    "doi": None,
                    "url": pub.get('pub_url'),
                    "venue": bib.get('venue'),
                    "citations": pub.get('num_citations', 0),
                    "raw": pub
                }
                count += 1
                time.sleep(2) 
        except Exception as e:
            print(f"  [{self.name}] Error: {e}")

class WebOfScienceSource(BaseSource):
    def __init__(self):
        super().__init__("Web of Science")
        self.api_key = os.getenv("WOS_API_KEY")
        self.url = "https://api.clarivate.com/api/woslite"

    def search(self, query, limit=50, simplify=False, start_year=2000, end_year=2026, fields=None, **kwargs):
        if not self.api_key: 
            print(f"  [{self.name}] No API key found in .env.")
            return
        
        clean_query = self._prepare_query(query, simplify=simplify)
        # TS (Topic) is the most broad search in WoS
        wos_query = f"TS=({clean_query}) AND PY=({start_year}-{end_year})"
        
        headers = {'X-ApiKey': self.api_key, 'Accept': 'application/json'}
        batch_size = 50 
        count = 0
        
        for first_record in range(1, limit + 1, batch_size):
            params = {
                'databaseId': 'WOS',
                'usrQuery': wos_query,
                'count': min(batch_size, limit - first_record + 1),
                'firstRecord': first_record
            }
            try:
                response = requests.get(self.url, params=params, headers=headers)
                if response.status_code != 200:
                    print(f"  [{self.name}] API Error: {response.status_code} - {response.text}")
                    break
                
                data = response.json()
                records = data.get('Data', {}).get('Records', {}).get('records', {}).get('REC', [])
                if not records:
                    print(f"  [{self.name}] No records found.")
                    break
                
                for item in records:
                    if count >= limit: break
                    summary = item.get('static_data', {}).get('summary', {})
                    titles = summary.get('titles', {}).get('title', [])
                    title = next((t.get('content') for t in titles if t.get('type') == 'item'), "No Title")
                    authors = summary.get('names', {}).get('name', [])
                    author_names = [a.get('display_name') for a in (authors if isinstance(authors, list) else [authors])]
                    year = summary.get('pub_info', {}).get('pubyear')
                    
                    yield {
                        "source": self.name,
                        "title": title, "authors": author_names, "year": year,
                        "abstract": None, "doi": None, "url": None,
                        "venue": next((t.get('content') for t in titles if t.get('type') == 'source'), None),
                        "citations": 0, "raw": item
                    }
                    count += 1
                if len(records) < batch_size or count >= limit: break
                time.sleep(1)
            except Exception as e:
                print(f"  [{self.name}] Connection Error: {e}")
                break

class ScopusSource(BaseSource):
    def __init__(self):
        super().__init__("Scopus")
        self.api_key = os.getenv("SCOPUS_API_KEY")
        self.inst_token = os.getenv("SCOPUS_INST_TOKEN")
        self.url = "https://api.elsevier.com/content/search/scopus"

    def search(self, query, limit=50, simplify=False, start_year=2000, end_year=2026, **kwargs):
        if not self.api_key: 
            print(f"  [{self.name}] No API key found in .env.")
            return
        
        clean_query = self._prepare_query(query, simplify=simplify)
        scopus_query = f"({clean_query}) AND PUBYEAR > {start_year-1} AND PUBYEAR < {end_year+1}"
        headers = {'X-ELS-APIKey': self.api_key, 'Accept': 'application/json'}
        if self.inst_token and "your_token" not in self.inst_token: 
            headers['X-ELS-Insttoken'] = self.inst_token
            
        batch_size = 25 
        count = 0
        
        for start in range(0, limit, batch_size):
            params = {'query': scopus_query, 'count': min(batch_size, limit - start), 'start': start}
            try:
                response = requests.get(self.url, params=params, headers=headers)
                if response.status_code != 200:
                    print(f"  [{self.name}] API Error: {response.status_code} - {response.text}")
                    break
                
                data = response.json()
                entries = data.get('search-results', {}).get('entry', [])
                if not entries or "error" in entries[0]:
                    if entries and "error" in entries[0]:
                        print(f"  [{self.name}] API Entry Error: {entries[0].get('error')}")
                    break
                
                for item in entries:
                    if count >= limit: break
                    yield {
                        "source": self.name,
                        "title": item.get('dc:title'),
                        "authors": item.get('dc:creator', "").split(','),
                        "year": item.get('coverDate', "")[:4],
                        "abstract": None,
                        "doi": item.get('prism:doi'),
                        "url": item.get('link', [{}])[0].get('@href'),
                        "venue": item.get('prism:publicationName'),
                        "citations": int(item.get('citedby-count', 0)),
                        "raw": item
                    }
                    count += 1
                if len(entries) < batch_size or count >= limit: break
                time.sleep(1)
            except Exception as e:
                print(f"  [{self.name}] Connection Error: {e}")
                break

class SearchManager:
    def __init__(self, sources):
        self.sources = sources

    def run_search(self, query, limit=50, **kwargs):
        """Runs search across all configured sources."""
        for source in self.sources:
            try:
                # Yield results from each source
                yield from source.search(query, limit=limit, **kwargs)
            except Exception as e:
                print(f"Error in source {source.name}: {e}")
