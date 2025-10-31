import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from urllib.parse import quote
import webbrowser
import csv
import os
import json
import requests
import re
from collections import defaultdict

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from nltk.tokenize import sent_tokenize

from database import database
from searching_logic import logic
from searching_agent import spider
from searching_agent import crawler

try:
    database.init_db()
except Exception as e:
    tk.Tk().withdraw()
    messagebox.showerror("DB error", f"Ошибка инициализации БД:\n{e}")
    raise SystemExit(e)

index = logic.Index()
index.build_from_db()
searcher = logic.Search(index)

search_history = []

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") 
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

if not GEMINI_API_KEY:
    try:
        GEMINI_API_KEY = simpledialog.askstring("Google AI key", "Введите ваш Google AI Studio API key (или установите API_KEY в окружении):")
    except Exception:
        GEMINI_API_KEY = None

ai_pages_cache = {}
_next_ai_id = -1

root = tk.Tk()
root.title("Информационно-поисковая система")
root.geometry("920x600")
root.minsize(820, 500)

style = ttk.Style()
style.configure("Compact.TButton", padding=(4, 4))
style.configure("Compact.TEntry", padding=(2, 2))
style.configure("Compact.TLabel", padding=(2, 2))
default_font = ("Segoe UI", 9)
style.configure(".", font=default_font)

pw = ttk.Panedwindow(root, orient=tk.HORIZONTAL)
pw.pack(fill="both", expand=True)

frame_left = ttk.Frame(pw, width=220, padding=(6,6))
pw.add(frame_left, weight=0)

ttk.Label(frame_left, text="Документы", style="Compact.TLabel").pack(anchor="w")
listbox_docs = tk.Listbox(frame_left, width=30, height=18)   # компактнее
listbox_docs.pack(fill="both", expand=True, pady=(4,4))

ctrl_left = ttk.Frame(frame_left)
ctrl_left.pack(fill="x")
btn_delete = ttk.Button(ctrl_left, text="Удалить", style="Compact.TButton")
btn_delete.pack(side="left", fill="x", expand=True, padx=2)
btn_refresh = ttk.Button(ctrl_left, text="Обновить", style="Compact.TButton")
btn_refresh.pack(side="left", fill="x", expand=True, padx=2)

frame_center = ttk.Frame(pw, padding=(6,6))
pw.add(frame_center, weight=1)

toolbar = ttk.Frame(frame_center)
toolbar.pack(fill="x", pady=(0,6))

entry_query = ttk.Entry(toolbar, width=40, style="Compact.TEntry")
entry_query.pack(side="left", padx=(8,4))
k_var = tk.IntVar(value=10)
spin_k = ttk.Spinbox(toolbar, from_=1, to=200, textvariable=k_var, width=5)
spin_k.pack(side="left", padx=2)
btn_search = ttk.Button(toolbar, text="Поиск", style="Compact.TButton")
btn_search.pack(side="left", padx=4)

cols = ("id","title","rank","present", "snippet")
tree_results = ttk.Treeview(frame_center, columns=cols, show="headings", height=20)
tree_results.heading("id", text="ID")
tree_results.heading("title", text="Заголовок")
tree_results.heading("rank", text="Релевантность")
tree_results.heading("present", text="Слова в тексте")
tree_results.heading("snippet", text="Сниппеты")
tree_results.column("id", width=50, anchor="center")
tree_results.column("title", width=480, anchor="w")
tree_results.column("rank", width=120, anchor="center")
tree_results.column("present", width=200, anchor="w")
tree_results.column("snippet", width=300, anchor="w")
tree_results.pack(fill="both", expand=True)

frame_right = ttk.Frame(pw, width=260, padding=(6,6))
pw.add(frame_right, weight=0)

notebook = ttk.Notebook(frame_right)
notebook.pack(fill="both", expand=True)

tab_add = ttk.Frame(notebook, padding=(6,6))
notebook.add(tab_add, text="Добавить")

ttk.Label(tab_add, text="Заголовок").pack(anchor="w")
entry_title = ttk.Entry(tab_add, width=30, style="Compact.TEntry")
entry_title.pack(fill="x", pady=2)
ttk.Label(tab_add, text="URL (опц.)").pack(anchor="w", pady=(6,0))
entry_url = ttk.Entry(tab_add, width=30, style="Compact.TEntry")
entry_url.pack(fill="x", pady=2)
ttk.Label(tab_add, text="Текст (короткий)").pack(anchor="w", pady=(6,0))
text_add = tk.Text(tab_add, width=34, height=6, wrap="word")
text_add.pack(fill="both", pady=4)

btn_add_doc = ttk.Button(tab_add, text="Добавить в БД", style="Compact.TButton")
btn_add_doc.pack(fill="x")

tab_crawl = ttk.Frame(notebook, padding=(6,6))
notebook.add(tab_crawl, text="Спайдер")

ttk.Label(tab_crawl, text="Импорт: один URL или список (одна строка = URL)").pack(anchor="w")
btn_import_single_tab = ttk.Button(tab_crawl, text="Импорт URL", style="Compact.TButton")
btn_import_single_tab.pack(fill="x", pady=4)
btn_import_list_tab = ttk.Button(tab_crawl, text="Импорт списка", style="Compact.TButton")
btn_import_list_tab.pack(fill="x", pady=2)

ttk.Separator(tab_crawl, orient="horizontal").pack(fill="x", pady=6)
ttk.Label(tab_crawl, text="Параметры (max workers, delay)").pack(anchor="w")
params_frame = ttk.Frame(tab_crawl)
params_frame.pack(fill="x", pady=4)
ttk.Label(params_frame, text="workers").grid(row=0,column=0,sticky="w")
workers_spin = ttk.Spinbox(params_frame, from_=1, to=20, width=4)
workers_spin.set(4)
workers_spin.grid(row=0,column=1, padx=6, sticky="w")
ttk.Label(params_frame, text="delay").grid(row=1,column=0,sticky="w")
delay_entry = ttk.Entry(params_frame, width=6)
delay_entry.insert(0,"1.0")
delay_entry.grid(row=1,column=1, padx=6, sticky="w")

tab_eval = ttk.Frame(notebook, padding=(6,6))
notebook.add(tab_eval, text="Оценка")
btn_load_qrels_tab = ttk.Button(tab_eval, text="Загрузить qrels", style="Compact.TButton")
btn_load_qrels_tab.pack(fill="x", pady=4)
btn_eval_tab = ttk.Button(tab_eval, text="Оценить", style="Compact.TButton")
btn_eval_tab.pack(fill="x", pady=2)

# --- УПРОЩЕННАЯ ВКЛАДКА ДЛЯ ЭКСПОРТА QRELS ---
tab_qrels = ttk.Frame(notebook, padding=(10, 10))
notebook.add(tab_qrels, text="Export qrels")
ttk.Label(tab_qrels, text="Автоматическое создание qrels\nна основе топ-5 результатов поиска.", justify=tk.CENTER).pack(pady=10)
btn_export_qrels = ttk.Button(tab_qrels, text="Автоматический экспорт qrels", style="Compact.TButton")
btn_export_qrels.pack(fill="x", pady=20)

tab_help = ttk.Frame(notebook, padding=(6,6))
notebook.add(tab_help, text="Help")
txt_help = tk.Text(tab_help, width=34, height=20, wrap="word")
help_text = (
    "Короткая справка:\n"
    "- Добавить: вкладка Добавить или кнопка вверху.\n"
    "- Импорт: вкладка Спайдер (или кнопки сверху). После импорта документ сохраняется в БД и индекс пересобирается.\n"
    "- Поиск: введите запрос и нажмите Поиск. Двойной клик по результату откроет документ или URL.\n"
    "- Оценка: загрузите qrels и нажмите Оценить.\n"
    "- Импорт: вкладка Краулер. После импорта документ сохраняется в БД и индекс пересобирается.\n")
txt_help.insert("1.0", help_text)
txt_help.config(state="disabled")
txt_help.pack(fill="both", expand=True)

tab_spider = ttk.Frame(notebook, padding=(6,6))
notebook.add(tab_spider, text="Краулер")
ttk.Label(tab_spider, text="Начальный URL для обхода:").pack(anchor="w")
entry_spider_url = ttk.Entry(tab_spider, width=40, style="Compact.TEntry")
entry_spider_url.pack(fill="x", pady=2)
ttk.Label(tab_spider, text="Макс. страниц:").pack(anchor="w", pady=(6,0))
spin_spider_max = ttk.Spinbox(tab_spider, from_=1, to=10000, width=6)
spin_spider_max.set(100)
spin_spider_max.pack(anchor="w", pady=2)
ttk.Label(tab_spider, text="Workers:").pack(anchor="w", pady=(6,0))
spin_spider_workers = ttk.Spinbox(tab_spider, from_=1, to=20, width=4)
spin_spider_workers.set(4)
spin_spider_workers.pack(anchor="w", pady=2)
ttk.Label(tab_spider, text="Delay (сек):").pack(anchor="w", pady=(6,0))
entry_spider_delay = ttk.Entry(tab_spider, width=6)
entry_spider_delay.insert(0,"1.0")
entry_spider_delay.pack(anchor="w", pady=2)
btn_run_spider = ttk.Button(tab_spider, text="Запустить Crawler", style="Compact.TButton")
btn_run_spider.pack(fill="x", pady=8)
txt_spider_log = tk.Text(tab_spider, width=60, height=20)
txt_spider_log.pack(fill="both", expand=True, pady=4)
txt_spider_log.config(state="disabled")

def generate_display_title(doc_id, doc_data):
    text = doc_data.get('text', '')
    if not text:
        return ""

    if doc_id < 0:
        period_pos = text.find('.')
        if period_pos != -1:
            return text[:period_pos + 1].strip()
        else:
            return " ".join(text.split()[:15]) + "..."
            
    else:
        lower_text = text.lower()
        start_pos = lower_text.find('html')
        
        if start_pos == -1:
            return doc_data.get('title', 'Untitled')

        content_after_html = text[start_pos + 4:].lstrip()
        match = re.search(r'[-:—–]', content_after_html)
        
        if match:
            end_pos = match.start()
            title = content_after_html[:end_pos].strip()
        else:
            title = " ".join(content_after_html.split()[:12])
        
        return title if title else doc_data.get('title', 'Untitled')

def clean_text(text: str) -> str:
    if not text:
        return ""

    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'\[\s*\d+(?:\s*(?:[,\-]|—)\s*\d+)*\s*\]', '', text)

    text = re.sub(r'(?m)^[\s\[]+\]?\s*$', '', text)
    text = re.sub(r'(?m)^\s*\[\s*$', '', text)

    def fix_letter_runs(paragraph: str) -> str:
        lines = paragraph.splitlines()
        out_lines = []
        i = 0
        n = len(lines)
        while i < n:
            s = lines[i].strip()
            if len(s) == 1 and re.match(r'[\p{L}\p{N}]', s, flags=re.UNICODE) if False else len(s) == 1 and re.match(r'[\wА-Яа-яЁё]', s):
                run = [s]
                j = i + 1
                while j < n:
                    t = lines[j].strip()
                    if len(t) == 1 and re.match(r'[\wА-Яа-яЁё]', t):
                        run.append(t); j += 1
                    else:
                        break
                if len(run) >= 3:
                    out_lines.append(''.join(run))
                else:
                    out_lines.extend(run)
                i = j
            else:
                out_lines.append(lines[i])
                i += 1
        return "\n".join(out_lines)

    paragraphs = re.split(r'\n\s*\n', text)
    paragraphs = [fix_letter_runs(p) for p in paragraphs]
    text = "\n\n".join(paragraphs)

    text = re.sub(r'-\n\s*', '', text)
    text = re.sub(r'(?<!\n)\n(?!\n)', ' ', text)
    text = re.sub(r'[ \t]+', ' ', text)

    text = '\n\n'.join(p.strip() for p in text.split('\n\n'))

    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()

def generate_snippet(full_text: str, query_tokens: set, max_len: int) -> str:
    if not full_text:
        return ""
    sentences = sent_tokenize(full_text)

    if not sentences:
        return (full_text[:max_len] + "…") if len(full_text) > max_len else full_text

    uncovered_tokens = set(query_tokens)
    found_sentences = {}

    if uncovered_tokens:
        for sentence in sentences:
            if not uncovered_tokens:
                break
            
            sentence_tokens = set(logic.tokenize(sentence))
            matches = uncovered_tokens.intersection(sentence_tokens)
            
            if matches:
                clean_sentence = sentence.strip()
                if clean_sentence.lower().startswith('html '):
                    clean_sentence = clean_sentence[4:].lstrip()
                
                found_sentences[clean_sentence] = True
                uncovered_tokens -= matches

    if found_sentences:
        snippet = " ... ".join(found_sentences.keys())
    else:
        snippet = sentences[0].strip() if sentences else ""

    if len(snippet) > max_len:
        cutoff = snippet.rfind(' ', 0, max_len)
        if cutoff != -1:
            snippet = snippet[:cutoff] + "…"
        else:
            snippet = snippet[:max_len] + "…"
            
    return snippet

def refresh_doc_list():
    listbox_docs.delete(0, tk.END)
    try:
        for row in database.list_documents():
            listbox_docs.insert(tk.END, f"{row['id']}: {row['title']}")
    except Exception as e:
        messagebox.showerror("Ошибка", f"Не удалось получить документы: {e}")

def add_document_action():
    t = entry_title.get().strip()
    txt = text_add.get("1.0", tk.END).strip()
    u = entry_url.get().strip() or None
    if not t or not txt:
        messagebox.showwarning("Ввод", "Заполните заголовок и текст.")
        return
    try:
        database.add_document(t, txt, u)
        index.build_from_db()
        global searcher
        searcher = logic.Search(index)
        refresh_doc_list()
        entry_title.delete(0, tk.END)
        entry_url.delete(0, tk.END)
        text_add.delete("1.0", tk.END)
    except Exception as e:
        messagebox.showerror("Ошибка", str(e))

def edit_selected_document_action():
    selected_indices = listbox_docs.curselection()
    if not selected_indices:
        messagebox.showwarning("No Selection", "Please select a document to edit.")
        return

    item_text = listbox_docs.get(selected_indices[0])
    doc_id = int(item_text.split(":", 1)[0])

    doc_data = database.get_document(doc_id)
    if not doc_data:
        messagebox.showerror("Error", f"Document with ID {doc_id} not found.")
        return

    edit_window = tk.Toplevel(root)
    edit_window.title(f"Edit Document #{doc_id}")
    edit_window.geometry("400x350")

    pad_options = {'padx': 10, 'pady': 5}
    ttk.Label(edit_window, text="Title:").pack(anchor="w", **pad_options)
    edit_title_entry = ttk.Entry(edit_window)
    edit_title_entry.pack(fill="x", **pad_options)
    edit_title_entry.insert(0, doc_data.get('title', ''))

    ttk.Label(edit_window, text="URL:").pack(anchor="w", **pad_options)
    edit_url_entry = ttk.Entry(edit_window)
    edit_url_entry.pack(fill="x", **pad_options)
    edit_url_entry.insert(0, doc_data.get('url', ''))

    ttk.Label(edit_window, text="Text:").pack(anchor="w", **pad_options)
    edit_text_widget = tk.Text(edit_window, wrap="word", height=8)
    edit_text_widget.pack(fill="both", expand=True, **pad_options)
    edit_text_widget.insert("1.0", doc_data.get('text', ''))

    def save_action():
        new_title = edit_title_entry.get().strip()
        new_url = edit_url_entry.get().strip()
        new_text = edit_text_widget.get("1.0", tk.END).strip()

        if not new_title or not new_text:
            messagebox.showwarning("Input Error", "Title and Text cannot be empty.", parent=edit_window)
            return

        if database.update_document(doc_id, new_title, new_text, new_url):
            index.build_from_db()
            global searcher
            searcher = logic.Search(index)
            refresh_doc_list()
            messagebox.showinfo("Success", "Document updated successfully.", parent=edit_window)
            edit_window.destroy()
        else:
            messagebox.showerror("Error", "Failed to update document.", parent=edit_window)

    save_button = ttk.Button(edit_window, text="Save Changes", command=save_action)
    save_button.pack(pady=10)

def delete_selected_action():
    sel = listbox_docs.curselection()
    if not sel: return
    item = listbox_docs.get(sel[0])
    doc_id = int(item.split(":",1)[0])
    if not messagebox.askyesno("Удалить", f"Удалить {doc_id}?"): return
    database.delete_document(doc_id)
    index.build_from_db()
    global searcher
    searcher = logic.Search(index)
    refresh_doc_list()

def _next_ai_doc_id():
    global _next_ai_id
    doc_id = _next_ai_id
    _next_ai_id -= 1
    return doc_id

def list_available_models(api_key: str, version: str = "v1"):
    url = f"https://generativelanguage.googleapis.com/{version}/models?key={api_key}"
    try:
        r = requests.get(url, timeout=10)
    except Exception as e:
        raise RuntimeError(f"Network error when listing models: {e}")
    if r.status_code != 200:
        raise RuntimeError(f"List models failed ({r.status_code}): {r.text}")
    try:
        return r.json()
    except Exception:
        return {"raw": r.text}

def query_gemini_for_pages(query: str, max_pages: int = 5, api_key: str = None, model: str = None):
    if api_key is None:
        api_key = GEMINI_API_KEY
    if model is None:
        model = GEMINI_MODEL or "gemini-2.5-flash"

    if not api_key:
        raise RuntimeError("API key for Google AI is not set.")

    if model.startswith("models/"):
        model = model.split("/", 1)[1]

    strict_prompt = (
        "You are a strict, concise search assistant. Produce up to {max_pages} short pages that directly answer the user's query.\n"
        "Important: RETURN ONLY a JSON ARRAY and NOTHING ELSE. The array must contain objects with exactly these fields:\n"
        "  - title: short string\n"
        "  - text: string (one or two short paragraphs)\n"
        "  - score: optional float between 0.0 and 1.0\n\n"
        "Return exactly like this example (no comments, no surrounding text):\n"
        '[{{"title":"Example title","text":"Short paragraph answering the query.","score":0.95}}]\n\n'
        "If you cannot produce useful pages, return an empty array: []\n\n"
        "User query: \"{query}\""
    ).format(query=query.replace('"', '\\"'), max_pages=max_pages)

    generation_configs = [
        {"maxOutputTokens": 2048, "temperature": 0.0, "topP": 0.95},
        {"maxOutputTokens": 1024, "temperature": 0.0, "topP": 0.0},
        {"maxOutputTokens": 3072, "temperature": 0.0, "topP": 0.95},
    ]

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    headers = {"Content-Type": "application/json"}

    last_resp = None
    last_data = None

    for cfg in generation_configs:
        payload = {
            "contents": [
                {
                    "parts": [{"text": strict_prompt}],
                    "role": "user"
                }
            ],
            "generationConfig": cfg
        }

        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=60)
            last_resp = resp
        except Exception as e:
            last_data = {"error": f"Network error: {e}"}
            continue

        if resp.status_code != 200:
            try:
                body = resp.text
            except Exception:
                body = "<no body>"
            raise RuntimeError(f"generateContent failed {resp.status_code}: {body}")

        try:
            data = resp.json()
            last_data = data
        except Exception:
            last_data = {"raw": resp.text}

        candidate_text = ""
        finish_reasons = []
        try:
            cands = data.get("candidates") or data.get("outputs") or data.get("predictions") or data.get("responses")
            if isinstance(cands, list) and cands:
                first = cands[0]
                if isinstance(first, dict):
                    fr = first.get("finishReason") or first.get("finish_reason") or first.get("finish")
                    if fr:
                        finish_reasons.append(fr)
                    cont = first.get("content") or first.get("output") or first
                    if isinstance(cont, dict):
                        parts = cont.get("parts") or []
                        if parts and isinstance(parts[0], dict) and parts[0].get("text"):
                            candidate_text = parts[0]["text"]
                        elif isinstance(cont.get("text"), str) and cont.get("text").strip():
                            candidate_text = cont.get("text")
        except Exception:
            candidate_text = ""

        if candidate_text and "[" in candidate_text and "]" in candidate_text:
            start = candidate_text.find('[')
            end = candidate_text.rfind(']')
            if start != -1 and end != -1 and end > start:
                try:
                    parsed = json.loads(candidate_text[start:end+1])
                    if isinstance(parsed, list):
                        # parsed может быть [] — это валидный пустой ответ
                        if parsed == []:
                            return []
                        pages = []
                        for item in parsed[:max_pages]:
                            if not isinstance(item, dict):
                                continue
                            title = item.get("title") or item.get("headline") or item.get("name") or "AI result"
                            text = item.get("text") or item.get("content") or ""
                            score = float(item.get("score") or item.get("rank") or 0.0)
                            pages.append({"title": title.strip(), "text": text.strip(), "rank": score})
                        if pages:
                            return pages
                except Exception:
                    pass

        if candidate_text and candidate_text.strip():
            blocks = [b.strip() for b in candidate_text.split("\n\n") if b.strip()]
            pages = []
            for b in blocks[:max_pages]:
                lines = b.splitlines()
                title = lines[0].strip() if lines else "AI result"
                pages.append({"title": title, "text": b.strip(), "rank": 0.0})
            if pages:
                return pages

    diag = {}
    if last_data:
        try:
            diag['candidates_summary'] = [
                {k: v for k, v in (c.items() if isinstance(c, dict) else []) if k in ("finishReason", "index")}
                for c in (last_data.get("candidates") or [])[:3]
            ]
            diag['usageMetadata'] = last_data.get("usageMetadata") or {}
        except Exception:
            diag['raw'] = str(last_data)[:1000]
    status = getattr(last_resp, "status_code", "<no response>") if last_resp is not None else "<no response>"

    raise RuntimeError(
        "AI returned no usable textual content after retries. "
        f"HTTP status: {status}. Diagnostic info: {json.dumps(diag, ensure_ascii=False)}. "
        "Причины: модель могла генерировать chain-of-thought (internal tokens) или ответ был усечён (MAX_TOKENS). "
        "Попробуйте: сократить prompt или изменить generationConfig."
    )


def open_document_from_list(event=None):
    """Event handler for double-clicking an item in the main document list."""
    selected_indices = listbox_docs.curselection()
    if not selected_indices:
        return
    item_text = listbox_docs.get(selected_indices[0])
    try:
        doc_id = int(item_text.split(":", 1)[0])
        show_document_window(doc_id)
    except (ValueError, IndexError):
        return

def do_search_action(event=None):
    q = entry_query.get().strip()
    if not q:
        return
    
    if q and q not in search_history:
        search_history.append(q)

    try:
        results = searcher.GetSearchResult(q, top_k=k_var.get())
    except Exception as e:
        messagebox.showerror("Ошибка поиска", str(e))
        return

    for i in tree_results.get_children():
        tree_results.delete(i)

    tokens = set(logic.tokenize(q))
    max_snippet_len = 1500

    if results:
        for r in results:
            row = database.get_document(r.documentId)
            doc_text_raw = row['text'] if row else ""
            doc_text = clean_text(doc_text_raw)
            doc_tokens = set(logic.tokenize(doc_text))
            present = ", ".join(sorted(w for w in tokens if w in doc_tokens))
            snippet = generate_snippet(doc_text, tokens, max_len=max_snippet_len)
            tree_results.insert("", tk.END, values=(r.documentId, r.title, f"{r.rank:.4f}", present, snippet))
    else:
        try:
            pages = query_gemini_for_pages(q, max_pages=min(5, k_var.get()))
        except Exception as e:
            messagebox.showerror("AI error", f"Ошибка при обращении к Google AI: {e}")
            return

        if not pages:
            messagebox.showinfo("Результат", "Нет результатов и от AI.")
            return

        for p in pages:
            doc_id = _next_ai_doc_id()
            ai_pages_cache[doc_id] = {"title": p.get("title") or "AI result", "text": p.get("text") or "", "rank": p.get("rank") or 0.0}
            text = ai_pages_cache[doc_id]["text"]
            ai_doc_tokens = set(logic.tokenize(text))
            present = ", ".join(sorted(w for w in tokens if w in ai_doc_tokens))
            snippet = generate_snippet(text, tokens, max_len=max_snippet_len)
            title = ai_pages_cache[doc_id]["title"]
            tree_results.insert("", tk.END, values=(doc_id, title, f"{ai_pages_cache[doc_id]['rank']:.4f}", present, snippet))

        messagebox.showinfo("AI", f"Показаны результаты от Google AI ({len(pages)}).")

# --- НОВАЯ ФУНКЦИЯ ДЛЯ АВТОМАТИЧЕСКОГО ЭКСПОРТА ---
def auto_export_qrels_action():
    """
    Автоматически генерирует и экспортирует qrels файл.
    Для каждого запроса в истории, топ-5 результатов поиска считаются релевантными.
    """
    if not search_history:
        messagebox.showwarning("Нет данных", "История поисковых запросов пуста. Сначала выполните несколько поисков.")
        return

    qrels_data = defaultdict(set)
    
    # Для каждого запроса в истории, находим топ-5 результатов
    for query in search_history:
        results = searcher.GetSearchResult(query, top_k=5)
        if results:
            for r in results:
                qrels_data[query].add(r.documentId)

    if not qrels_data:
        messagebox.showwarning("Нет данных", "Не удалось найти релевантные документы для запросов из истории.")
        return

    filename = filedialog.asksaveasfilename(
        title="Сохранить qrels файл",
        defaultextension=".csv",
        filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
    )
    
    if not filename:
        return
        
    try:
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f, delimiter=';')
            for query, ids_set in sorted(qrels_data.items()):
                id_string = " ".join(sorted(str(i) for i in ids_set))
                writer.writerow([query, id_string])
        messagebox.showinfo("Успех", f"Файл qrels успешно сохранен в {filename}")
    except Exception as e:
        messagebox.showerror("Ошибка сохранения", f"Не удалось сохранить файл:\n{e}")

def highlight_text(widget: tk.Text, text_content: str, query_tokens: set):
    widget.config(state="normal")
    widget.delete("1.0", tk.END)
    widget.tag_configure("highlight", background="yellow")
    
    words_to_highlight = set()
    if query_tokens:
        all_words_in_text = logic.WORD_RE.findall(text_content)
        for word in all_words_in_text:
            p = logic.morph.parse(word.lower())[0]
            if p.normal_form in query_tokens:
                words_to_highlight.add(word)

    widget.insert("1.0", text_content)

    if words_to_highlight:
        for word in words_to_highlight:
            pos = "1.0"
            while True:
                pos = widget.search(rf'\m{re.escape(word)}\M', pos, stopindex=tk.END, regexp=True)
                if not pos:
                    break
                end_pos = f"{pos}+{len(word)}c"
                widget.tag_add("highlight", pos, end_pos)
                pos = end_pos

    widget.config(state="disabled")

def open_result_action(event=None):
    sel = tree_results.selection()
    if not sel:
        return
    item = tree_results.item(sel[0])
    try:
        doc_id = int(item["values"][0])
    except Exception:
        messagebox.showwarning("Документ", "Неверный ID результата.")
        return
    
    last_query = searcher.searchQuery
    query_tokens = set(logic.tokenize(last_query)) if last_query else set()

    if doc_id < 0:
        if doc_id in ai_pages_cache:
            row = ai_pages_cache[doc_id]
            w = tk.Toplevel(root)
            w.title(row.get("title", f"AI Document {doc_id}"))
            meta = ttk.Frame(w)
            meta.pack(fill="x", padx=6, pady=4)
            ttk.Label(meta, text=f"AI result (ID: {doc_id})").pack(side="left")

            ai_full_text = row.get('text','')
            query_tokens = set(logic.tokenize(searcher.searchQuery)) if searcher.searchQuery else set()

            title_frame = ttk.LabelFrame(w, text="Заголовок")
            title_frame.pack(fill="x", padx=6, pady=4)
            display_title = row.get("title", "AI Result")
            lbl = tk.Text(title_frame, height=3, wrap="word")
            lbl.insert("1.0", display_title)
            lbl.config(state="disabled")
            lbl.pack(fill="both", expand=True, padx=4, pady=4)

            text_frame = ttk.LabelFrame(w, text="Полный текст (AI)")
            text_frame.pack(fill="both", expand=True, padx=6, pady=4)
            txt = tk.Text(text_frame, wrap="word")
            highlight_text(txt, ai_full_text, query_tokens)
            txt.pack(fill="both", expand=True)

        return

    row = database.get_document(doc_id)
    if not row:
        messagebox.showwarning("Документ", "Документ не найден.")
        return
    w = tk.Toplevel(root)
    w.title(row.get("title", f"Документ {doc_id}"))
    meta = ttk.Frame(w)
    meta.pack(fill="x", padx=6, pady=4)
    ttk.Label(meta, text=f"ID: {doc_id}").pack(side="left")
    if row.get("url"):
        def open_url():
            base_url = row.get("url")
            last_query = searcher.searchQuery
            URL_LENGTH_LIMIT = 2048
            
            if last_query:
                clean_query = last_query.strip()
                words = clean_query.split()
                
                powerful_terms = set()
                if words:
                    for word in words:
                        try:
                            p = logic.morph.parse(word.lower())[0]
                            searched_number = p.tag.number
                            if searched_number is None:
                                powerful_terms.add(p.word)
                                continue
                            for form in p.lexeme:
                                powerful_terms.add(form.word)
                        except IndexError:
                            powerful_terms.add(word)
                
                if powerful_terms:
                    fragments = [f"text={quote(term)}" for term in powerful_terms]
                    final_fragment = "&".join(fragments)
                    powerful_url = f"{base_url}#:~:{final_fragment}"
                    
                    if len(powerful_url) <= URL_LENGTH_LIMIT:
                        webbrowser.open(powerful_url)
                        return

                safe_terms = []
                if len(words) > 1:
                    safe_terms.append(clean_query)
                safe_terms.extend(words)
                
                if safe_terms:
                    safe_fragments = [f"text={quote(term)}" for term in safe_terms]
                    safe_final_fragment = "&".join(safe_fragments)
                    safe_url = f"{base_url}#:~:{safe_final_fragment}"
                    webbrowser.open(safe_url)
                else:
                    webbrowser.open(base_url)
            else:
                webbrowser.open(base_url)

        btn = ttk.Button(meta, text="Открыть URL", command=open_url)
        btn.pack(side="right")

    correct_title = row.get('title', '')
    if correct_title:
        title_frame = ttk.LabelFrame(w, text="Заголовок")
        title_frame.pack(fill="x", padx=6, pady=4)
        
        title_widget = tk.Text(title_frame, height=2, wrap="word", font=("Segoe UI", 9, "bold"))
        title_widget.insert("1.0", correct_title)
        title_widget.config(state="disabled")
        title_widget.pack(fill="both", expand=True, padx=4, pady=4)

    db_full_text = clean_text(row.get("text",""))
    if db_full_text:
        snippet_frame = ttk.LabelFrame(w, text="Сниппет")
        snippet_frame.pack(fill="x", padx=6, pady=4)
        sn = generate_snippet(db_full_text, query_tokens, max_len=600)
        lbl = tk.Text(snippet_frame, height=6, wrap="word")
        highlight_text(lbl, sn, query_tokens)
        lbl.insert("1.0", sn)
        lbl.config(state="disabled")
        lbl.pack(fill="both", expand=True, padx=4, pady=4)

    text_frame = ttk.LabelFrame(w, text="Полный текст документа")
    text_frame.pack(fill="both", expand=True, padx=6, pady=4)
    txt = tk.Text(text_frame, wrap="word")
    full_text = clean_text(row.get("text",""))
    highlight_text(txt, db_full_text, query_tokens)
    txt.insert("1.0", full_text)
    txt.config(state="disabled")
    txt.pack(fill="both", expand=True)

def show_document_window(doc_id):
    """Creates and shows a detailed view window for a given document ID."""
    last_query = searcher.searchQuery
    query_tokens = set(logic.tokenize(last_query)) if last_query else set()

    row = database.get_document(doc_id)
    if not row:
        messagebox.showwarning("Документ", "Документ не найден.")
        return

    w = tk.Toplevel(root)
    w.title(row.get("title", f"Документ {doc_id}"))
    meta = ttk.Frame(w)
    meta.pack(fill="x", padx=6, pady=4)
    ttk.Label(meta, text=f"ID: {doc_id}").pack(side="left")

    if row.get("url"):
        def open_url():
            base_url = row.get("url")
            URL_LENGTH_LIMIT = 2048
            
            if last_query:
                clean_query = last_query.strip()
                words = clean_query.split()
                
                powerful_terms = set()
                if words:
                    for word in words:
                        try:
                            p = logic.morph.parse(word.lower())[0]
                            for form in p.lexeme:
                                powerful_terms.add(form.word)
                        except IndexError:
                            powerful_terms.add(word)
                
                if powerful_terms:
                    fragments = [f"text={quote(term)}" for term in powerful_terms]
                    final_fragment = "&".join(fragments)
                    powerful_url = f"{base_url}#:~:{final_fragment}"
                    
                    if len(powerful_url) <= URL_LENGTH_LIMIT:
                        webbrowser.open(powerful_url)
                        return

                safe_terms = []
                if len(words) > 1:
                    safe_terms.append(clean_query)
                safe_terms.extend(words)
                
                if safe_terms:
                    safe_fragments = [f"text={quote(term)}" for term in safe_terms]
                    safe_final_fragment = "&".join(safe_fragments)
                    safe_url = f"{base_url}#:~:{safe_final_fragment}"
                    webbrowser.open(safe_url)
                else:
                    webbrowser.open(base_url)
            else:
                webbrowser.open(base_url)

        btn = ttk.Button(meta, text="Открыть URL", command=open_url)
        btn.pack(side="right")

    db_full_text = clean_text(row.get("text",""))
    if db_full_text:
        title_frame = ttk.LabelFrame(w, text="Заголовок") # Relabeled from "Сниппет"
        title_frame.pack(fill="x", padx=6, pady=4)
        
        display_title = generate_display_title(doc_id, row)
        
        lbl = tk.Text(title_frame, height=3, wrap="word")
        lbl.insert("1.0", display_title)
        lbl.config(state="disabled")
        lbl.pack(fill="both", expand=True, padx=4, pady=4)

    text_frame = ttk.LabelFrame(w, text="Полный текст документа")
    text_frame.pack(fill="both", expand=True, padx=6, pady=4)
    txt = tk.Text(text_frame, wrap="word")
    highlight_text(txt, db_full_text, query_tokens)
    txt.pack(fill="both", expand=True)

def import_single_url_action():
    url = simpledialog.askstring("Импорт URL", "Введите URL:")
    if not url: return
    workers = int(workers_spin.get())
    delay = float(delay_entry.get())
    polite = spider.Spider(max_workers=workers, default_delay=delay, respect_robots=True)

    progress = tk.Toplevel(root)
    progress.title("Импорт...")
    txt = tk.Text(progress, width=80, height=12)
    txt.pack(fill="both", expand=True)
    txt.insert("end", f"Запущен импорт {url}\n")
    txt.config(state="disabled")

    def cb(u, res):
        txt.config(state="normal")
        st = res.get("status")
        if st=="ok":
            txt.insert("end", f"[OK] {u}\n")
        else:
            txt.insert("end", f"[{st.upper()}] {u} {res.get('error')}\n")
        txt.see("end")
        txt.config(state="disabled")

    def worker():
        polite.fetch_urls([url], save_to_db=True, progress_callback=cb)
        index.build_from_db()
        global searcher
        searcher = logic.Search(index)
        refresh_doc_list()
        messagebox.showinfo("Готово", "Импорт завершён")
        progress.destroy()

    threading.Thread(target=worker, daemon=True).start()

def import_list_action():
    fname = filedialog.askopenfilename(title="Файл со списком URL")
    if not fname: return
    with open(fname, encoding="utf-8") as f:
        urls = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
    if not urls:
        messagebox.showinfo("Импорт", "Файл пуст.")
        return
    workers = int(workers_spin.get())
    delay = float(delay_entry.get())
    polite = spider.Spider(max_workers=workers, default_delay=delay, respect_robots=True)

    progress = tk.Toplevel(root)
    progress.title("Импорт списка")
    txt = tk.Text(progress, width=80, height=20)
    txt.pack(fill="both", expand=True)
    txt.config(state="disabled")

    def cb(u,res):
        txt.config(state="normal")
        st = res.get("status")
        if st=="ok":
            txt.insert("end", f"[OK] {u}\n")
        else:
            txt.insert("end", f"[{st.upper()}] {u} {res.get('error')}\n")
        txt.see("end"); txt.config(state="disabled")

    def worker():
        polite.fetch_urls(urls, save_to_db=True, progress_callback=cb)
        index.build_from_db()
        global searcher
        searcher = logic.Search(index)
        refresh_doc_list()
        messagebox.showinfo("Готово", "Пакетный импорт завершён")
        progress.destroy()

    threading.Thread(target=worker, daemon=True).start()

qrels = {}
def load_qrels_action():
    fname = filedialog.askopenfilename(title="Загрузить qrels", filetypes=[("CSV","*.csv"),("All","*.*")])
    if not fname: return
    qrels.clear()
    with open(fname, newline="", encoding="utf-8") as f:
        reader = csv.reader(f, delimiter=';')
        for row in reader:
            if not row: continue
            q = row[0].strip()
            ids = set()
            if len(row)>=2:
                for tok in row[1].replace(",", " ").split():
                    try: ids.add(int(tok))
                    except: pass
            qrels[q] = ids
    messagebox.showinfo("OK", f"Загружено {len(qrels)} запросов")

def evaluate_action():
    if not qrels:
        messagebox.showwarning("Нет qrels", "Загрузите qrels сначала")
        return

    all_docs_ids = {row['id'] for row in database.list_documents()}
    total_docs = len(all_docs_ids)
    
    query_data = {}
    system_totals = {'a': 0, 'b': 0, 'c': 0, 'd': 0}

    for q, rel in qrels.items():
        res = searcher.GetSearchResult(q, top_k=100)
        retrieved = [r.documentId for r in res]
        
        a, b, c, d = logic.get_classification_matrix(rel, retrieved, all_docs_ids)
        system_totals['a'] += a
        system_totals['b'] += b
        system_totals['c'] += c
        system_totals['d'] += d

        p = logic.precision_at_k(rel, retrieved, k=len(retrieved)) if retrieved else 0.0
        r = logic.recall_at_k(rel, retrieved, k=len(retrieved)) if retrieved else 0.0
        ap = logic.average_precision(rel, retrieved)
        f_meas = logic.f_measure(p, r)

        query_data[q] = {
            'matrix': (a, b, c, d), 'precision': p, 'recall': r, 'ap': ap, 'f_measure': f_meas
        }

    eval_window = tk.Toplevel(root)
    eval_window.title("Результаты оценки качества")
    eval_window.geometry("800x650")

    notebook = ttk.Notebook(eval_window)
    notebook.pack(fill="both", expand=True, padx=10, pady=10)

    def create_table(parent, columns, headings):
        tv = ttk.Treeview(parent, columns=columns, show="headings", height=5)
        for col, head in zip(columns, headings):
            tv.heading(col, text=head)
            tv.column(col, width=100, anchor="center")
        return tv

    p_tab = ttk.Frame(notebook)
    notebook.add(p_tab, text="Precision")
    p_table = create_table(p_tab, ('q', 'a', 'b', 'prec'), ('Query', 'a', 'b', 'Precision'))
    p_table.pack(fill="x", padx=10, pady=5)
    for q, data in query_data.items():
        p_table.insert("", tk.END, values=(q, data['matrix'][0], data['matrix'][1], f"{data['precision']:.3f}"))
    
    fig_p = plt.Figure(figsize=(7, 4), dpi=100)
    ax_p = fig_p.add_subplot(111)
    ax_p.bar(query_data.keys(), [d['precision'] for d in query_data.values()])
    ax_p.set_title("Точность (Precision) по запросам")
    ax_p.set_ylabel("Precision")
    ax_p.tick_params(axis='x', rotation=25)
    fig_p.tight_layout()
    canvas_p = FigureCanvasTkAgg(fig_p, master=p_tab)
    canvas_p.draw()
    canvas_p.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=5)

    r_tab = ttk.Frame(notebook)
    notebook.add(r_tab, text="Recall")
    r_table = create_table(r_tab, ('q', 'a', 'c', 'rec'), ('Query', 'a', 'c', 'Recall'))
    r_table.pack(fill="x", padx=10, pady=5)
    for q, data in query_data.items():
        r_table.insert("", tk.END, values=(q, data['matrix'][0], data['matrix'][2], f"{data['recall']:.3f}"))
    
    fig_r = plt.Figure(figsize=(7, 4), dpi=100)
    ax_r = fig_r.add_subplot(111)
    ax_r.bar(query_data.keys(), [d['recall'] for d in query_data.values()])
    ax_r.set_title("Полнота (Recall) по запросам")
    ax_r.set_ylabel("Recall")
    ax_r.tick_params(axis='x', rotation=25)
    fig_r.tight_layout()
    canvas_r = FigureCanvasTkAgg(fig_r, master=r_tab)
    canvas_r.draw()
    canvas_r.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=5)

    ap_tab = ttk.Frame(notebook)
    notebook.add(ap_tab, text="Average Precision")
    map_score = sum([d['ap'] for d in query_data.values()]) / len(query_data)
    ttk.Label(ap_tab, text=f"Mean Average Precision (MAP) = {map_score:.4f}", font=("Segoe UI", 12, "bold")).pack(pady=5)
    
    ap_table = create_table(ap_tab, ('q', 'ap'), ('Query', 'Average Precision'))
    ap_table.pack(fill="x", padx=10, pady=5)
    for q, data in query_data.items():
        ap_table.insert("", tk.END, values=(q, f"{data['ap']:.3f}"))

    fig_ap = plt.Figure(figsize=(7, 4), dpi=100)
    ax_ap = fig_ap.add_subplot(111)
    ax_ap.bar(query_data.keys(), [d['ap'] for d in query_data.values()])
    ax_ap.set_title("Средняя точность (Average Precision) по запросам")
    ax_ap.set_ylabel("AP Score")
    ax_ap.tick_params(axis='x', rotation=25)
    fig_ap.tight_layout()
    canvas_ap = FigureCanvasTkAgg(fig_ap, master=ap_tab)
    canvas_ap.draw()
    canvas_ap.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=5)

    f_tab = ttk.Frame(notebook)
    notebook.add(f_tab, text="F-Measure")
    f_table = create_table(f_tab, ('q', 'p', 'r', 'f'), ('Query', 'Precision', 'Recall', 'F-Measure'))
    f_table.pack(fill="x", padx=10, pady=5)
    for q, data in query_data.items():
        f_table.insert("", tk.END, values=(q, f"{data['precision']:.3f}", f"{data['recall']:.3f}", f"{data['f_measure']:.3f}"))
    
    fig_f = plt.Figure(figsize=(7, 4), dpi=100)
    ax_f = fig_f.add_subplot(111)
    precisions = [d['precision'] for d in query_data.values()]
    recalls = [d['recall'] for d in query_data.values()]
    ax_f.scatter(recalls, precisions)
    for i, q in enumerate(query_data.keys()):
        ax_f.annotate(q, (recalls[i], precisions[i]))
    ax_f.set_title("Precision vs. Recall")
    ax_f.set_xlabel("Recall")
    ax_f.set_ylabel("Precision")
    ax_f.set_xlim([0, 1.05])
    ax_f.set_ylim([0, 1.05])
    ax_f.grid(True)
    fig_f.tight_layout()
    canvas_f = FigureCanvasTkAgg(fig_f, master=f_tab)
    canvas_f.draw()
    canvas_f.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=5)

def run_spider_action():
    start_url = entry_spider_url.get().strip()
    if not start_url:
        messagebox.showwarning("Ошибка", "Введите начальный URL.")
        return

    max_pages = int(spin_spider_max.get())
    workers = int(spin_spider_workers.get())
    delay = float(entry_spider_delay.get())

    polite_crawler = spider.Spider(max_workers=workers, default_delay=delay, same_domain_only=True, respect_robots=True)
    sp = crawler.Crawler(start_url=start_url, spider=polite_crawler, max_pages=max_pages)

    txt_spider_log.config(state="normal")
    txt_spider_log.delete("1.0", tk.END)
    txt_spider_log.insert("end", f"Старт Crawler с {start_url}\n")
    txt_spider_log.config(state="disabled")

    def log(msg: str):
        txt_spider_log.config(state="normal")
        txt_spider_log.insert("end", msg + "\n")
        txt_spider_log.see("end")
        txt_spider_log.config(state="disabled")

    def worker():
        pages_crawled = 0
        while sp.queue and pages_crawled < sp.max_pages:
            url = sp.queue.popleft()
            if url in sp.visited:
                continue
            sp.visited.add(url)

            result = sp.fetch_page(url)
            if result['status'] == 'ok':
                pages_crawled += 1
                log(f"Crawled ({pages_crawled}): {url}")
                try:
                    database.add_document(title=result['title'], text=result['text'], url=result['final_url'])
                except Exception as e:
                    log(f"DB error: {e}")
                new_links = sp.extract_links(result['html'], result['final_url'])
                for link in new_links:
                    if link not in sp.visited:
                        sp.queue.append(link)
            else:
                log(f"Skipped/Error: {url} -> {result.get('error')}")

        index.build_from_db()
        global searcher
        searcher = logic.Search(index)
        refresh_doc_list()
        log("Crawler завершил работу.")

    threading.Thread(target=worker, daemon=True).start()

btn_refresh.config(command=edit_selected_document_action)
btn_delete.config(command=delete_selected_action)
btn_add_doc.config(command=add_document_action)
btn_search.config(command=do_search_action)
entry_query.bind("<Return>", do_search_action)
tree_results.bind("<Double-1>", open_result_action)
btn_import_single_tab.config(command=import_single_url_action)
btn_import_list_tab.config(command=import_list_action)
btn_load_qrels_tab.config(command=load_qrels_action)
btn_eval_tab.config(command=evaluate_action)
btn_run_spider.config(command=run_spider_action)
listbox_docs.bind("<Double-1>", open_document_from_list)
btn_export_qrels.config(command=auto_export_qrels_action)

refresh_doc_list()

root.mainloop()
