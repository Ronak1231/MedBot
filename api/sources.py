import html
import re
import xml.etree.ElementTree as ET

import requests


USER_AGENT = "OpenHealthAssistant/1.0 (educational health information)"
TIMEOUT_SECONDS = 8


def _text(element):
    return " ".join(part.strip() for part in element.itertext() if part.strip())


def _clean_markup(value):
    return " ".join(re.sub(r"<[^>]*>", " ", html.unescape(value)).split())


def search_pubmed(query, limit=3):
    response = requests.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "pubmed", "term": query, "retmode": "json", "retmax": limit, "sort": "relevance"},
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    ids = response.json().get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []

    response = requests.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
        params={"db": "pubmed", "id": ",".join(ids), "retmode": "xml"},
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    root = ET.fromstring(response.content)
    results = []
    for article in root.findall(".//PubmedArticle"):
        pmid = article.findtext(".//PMID")
        title_element = article.find(".//ArticleTitle")
        abstract_parts = [
            _text(part)
            for part in article.findall(".//Abstract/AbstractText")
            if _text(part)
        ]
        title = _text(title_element) if title_element is not None else "PubMed article"
        abstract = " ".join(abstract_parts)
        if pmid and abstract:
            results.append(
                {
                    "title": title,
                    "content": abstract,
                    "source": "PubMed",
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "page": None,
                }
            )
    return results


def search_medlineplus(query, limit=3):
    response = requests.get(
        "https://wsearch.nlm.nih.gov/ws/query",
        params={"db": "healthTopics", "term": query, "retmax": limit},
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    root = ET.fromstring(response.content)
    results = []
    for document in root.findall(".//document")[:limit]:
        title_element = next(
            (element for element in document.findall("content") if element.get("name") == "title"),
            None,
        )
        summary_element = next(
            (element for element in document.findall("content") if element.get("name") == "FullSummary"),
            None,
        )
        title = _clean_markup(_text(title_element)) if title_element is not None else "MedlinePlus health topic"
        url = document.attrib.get("url")
        content = _clean_markup(_text(summary_element))[:4000] if summary_element is not None else ""
        if url and content:
            results.append(
                {
                    "title": title or "MedlinePlus health topic",
                    "content": content,
                    "source": "MedlinePlus",
                    "url": url,
                    "page": None,
                }
            )
    return results
