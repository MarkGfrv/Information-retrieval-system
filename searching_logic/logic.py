import math
import re
from collections import defaultdict, Counter
from typing import Dict, List
from dataclasses import dataclass
from ..database import database
from pymorphy2 import MorphAnalyzer

WORD_RE = re.compile(r"[\w\-']+", flags=re.UNICODE)
morph = MorphAnalyzer()

def tokenize(text: str) -> List[str]:
    tokens = [w.lower() for w in WORD_RE.findall(text)]
    lemmas = []
    for t in tokens:
        p = morph.parse(t)[0]
        lem = p.normal_form
        lemmas.append(lem)
    return lemmas

@dataclass
class Document:
    title: str
    text: str
    date: str = ''
    time: str = ''
    documentID: int = -1

    def AddDocumentToBase(self) -> bool:
        self.documentID = database.add_document(self.title, self.text, None)
        return True

    def DeleteDocumentFromBase(self, documentID: int) -> bool:
        return database.delete_document(documentID)


class Index:
    def __init__(self):
        self.inverted = defaultdict(dict)
        self.P = defaultdict(int)
        self.N = 0
        self.doc_term_counts = defaultdict(int)
        self.weights = defaultdict(dict)

    def build_from_db(self):
        self.inverted = defaultdict(dict)
        self.P = defaultdict(int)
        self.N = 0
        self.doc_term_counts = defaultdict(int)
        self.weights = defaultdict(dict)

        docs = database.list_documents()
        self.N = len(docs)

        if self.N == 0:
            return

        for row in docs:
            doc_id = row['id']
            text = row.get('text') or ''
            tokens = tokenize(text)
            self.doc_term_counts[doc_id] = len(tokens)
            freqs = Counter(tokens)
            for term, q in freqs.items():
                self.inverted[term][doc_id] = q

        for term, docdict in self.inverted.items():
            self.P[term] = len(docdict)

        for term, docdict in self.inverted.items():
            pi = self.P.get(term, 0)
            if pi <= 0:
                continue
            ratio = self.N / pi
            if ratio <= 0:
                b = 0.0
            else:
                b = math.log(ratio)
            for doc_id, q in docdict.items():
                self.weights[term][doc_id] = q * b

    def GetDocumentVector(self, documentId: int) -> Dict[int, float]:
        vec = {}
        for term, docdict in self.weights.items():
            if documentId in docdict:
                vec[term] = float(docdict[documentId])
        return vec

    def term_to_hash(self, term: str) -> int:
        return hash(term)

    def get_B(self, term: str) -> float:
        if self.P.get(term, 0) == 0:
            return 0.0
        return math.log(self.N / self.P[term])


@dataclass
class SearchResult:
    documentId: int
    title: str
    snippet: str
    rank: float
    date: str


class Search:
    def __init__(self, index: Index):
        self.index = index
        self.allWordsTogether = False
        self.dateStartsString = ''
        self.dateEndsString = ''
        self.searchQuery = ''

    def GetSearchQueryVector(self, query: str) -> Dict[int, float]:
        tokens = tokenize(query)
        freqs = Counter(tokens)
        vec = {}
        for term, q in freqs.items():
            b = self.index.get_B(term)
            weight = q * b
            if weight == 0:
                continue
            vec[term] = weight
        return vec

    def ScalarProduct(self, a: Dict[int, float], b: Dict[int, float]) -> float:
        if not a or not b:
            return 0.0
        if len(a) > len(b):
            a, b = b, a
        s = 0.0
        for k, v in a.items():
            if k in b:
                s += v * b[k]
        return s

    def EuclideanNorm(self, a: Dict[int, float]) -> float:
        s = 0.0
        for v in a.values():
            s += v * v
        return math.sqrt(s)

    def GetSearchResult(self, query: str, top_k: int = 10) -> List[SearchResult]:
        self.searchQuery = query
        qvec = self.GetSearchQueryVector(query)
        if not qvec:
            return []
        
        scores = {}
        qnorm = self.EuclideanNorm(qvec)

        for term, w_q in qvec.items():
            if term in self.index.weights:
                for doc_id, weight in self.index.weights[term].items():
                    scores.setdefault(doc_id, 0.0)
                    scores[doc_id] += w_q * weight

        results = []
        for doc_id, dot in scores.items():
            dvec = self.index.GetDocumentVector(doc_id)
            dnorm = self.EuclideanNorm(dvec)
            denom = (qnorm * dnorm) if qnorm * dnorm != 0 else 1.0
            sim = dot / denom
            row = database.get_document(doc_id)
            title = row['title'] if row else ''
            snippet = (row['text'][:300] + '...') if row else ''
            date = str(row['date']) if row else ''
            results.append(SearchResult(documentId=doc_id, title=title, snippet=snippet, rank=sim, date=date))
            
        results.sort(key=lambda r: r.rank, reverse=True)
        return results[:top_k]

def precision_at_k(relevant_set: set, retrieved: List[int], k: int) -> float:
    if k == 0:
        return 0.0
    retrieved_k = retrieved[:k]
    tp = sum(1 for d in retrieved_k if d in relevant_set)
    return tp / k


def recall_at_k(relevant_set: set, retrieved: List[int], k: int) -> float:
    if not relevant_set:
        return 0.0
    retrieved_k = retrieved[:k]
    tp = sum(1 for d in retrieved_k if d in relevant_set)
    return tp / len(relevant_set)


def get_classification_matrix(relevant_set: set, retrieved: list, all_docs_ids: set) -> tuple:
    retrieved_set = set(retrieved)
    a = len(relevant_set.intersection(retrieved_set))
    b = len(retrieved_set - relevant_set)
    c = len(relevant_set - retrieved_set)
    d = len(all_docs_ids - relevant_set - retrieved_set)
    return a, b, c, d

def accuracy(a: int, d: int, total: int) -> float:
    if total == 0:
        return 0.0
    return (a + d) / total

def f_measure(precision: float, recall: float) -> float:
    if precision + recall == 0:
        return 0.0
    return 2 * (precision * recall) / (precision + recall)

def average_precision(relevant_set: set, retrieved: List[int]) -> float:
    if not relevant_set:
        return 0.0
    score = 0.0
    hit = 0
    for i, d in enumerate(retrieved, start=1):
        if d in relevant_set:
            hit += 1
            score += hit / i
    return score / len(relevant_set)


def mean_average_precision(qrels: Dict[str, set], results: Dict[str, List[int]]) -> float:
    ap_sum = 0.0
    n = 0
    for q, rel in qrels.items():
        retrieved = results.get(q, [])
        ap_sum += average_precision(rel, retrieved)
        n += 1
    return ap_sum / n if n > 0 else 0.0