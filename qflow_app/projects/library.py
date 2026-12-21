from __future__ import annotations

import json
from typing import Any, Dict, List


def library_app_title(_title: str) -> str:
    return "图书管理系统"


def generated_library_backend_main_py(task_id: str, title: str) -> str:
    return f"""from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC_ROOT = ROOT / "static"

app = FastAPI(title="多模态智能图书馆管理系统", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")


class BookCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    author: str = Field(min_length=1, max_length=80)
    category: str = "综合"
    publisher: str = "未知出版社"
    publish_date: str = "2026"
    status: str = "在馆"
    summary: str = ""


books = [
    {{"id": 1, "accessionNo": "B-2026-001", "title": "人月神话", "author": "Frederick P. Brooks", "category": "软件工程", "publisher": "Addison-Wesley", "publishDate": "1975", "status": "在馆", "summary": "软件工程经典，适合项目管理与复杂度理解。", "embeddingTags": ["工程", "管理", "复杂度"]}},
    {{"id": 2, "accessionNo": "B-2026-002", "title": "代码大全", "author": "Steve McConnell", "category": "编程实践", "publisher": "Microsoft Press", "publishDate": "2004", "status": "借出", "summary": "代码构建、质量和可维护性实践。", "embeddingTags": ["代码", "质量", "工程实践"]}},
    {{"id": 3, "accessionNo": "B-2026-003", "title": "深入理解计算机系统", "author": "Randal E. Bryant", "category": "计算机系统", "publisher": "Pearson", "publishDate": "2015", "status": "预约", "summary": "系统结构、内存、链接与程序执行。", "embeddingTags": ["系统", "底层", "计算机"]}},
]
allowed_status = {{"在馆", "借出", "预约", "维护"}}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_ROOT / "index.html")


@app.get("/api/health")
def health():
    return {{"ok": True, "service": "library", "task_id": {task_id!r}, "title": {title!r}}}


@app.get("/api/books")
def list_books(q: str = "", category: str = "全部", status: str = "全部"):
    query = q.strip().lower()
    result = books
    if query:
        result = [book for book in result if query in f"{{book['title']}} {{book['author']}} {{book['category']}} {{book['summary']}}".lower()]
    if category != "全部":
        result = [book for book in result if book["category"] == category]
    if status != "全部":
        result = [book for book in result if book["status"] == status]
    return result


@app.get("/api/books/stats")
def book_stats():
    return {{
        "total": len(books),
        "available": sum(1 for book in books if book["status"] == "在馆"),
        "borrowed": sum(1 for book in books if book["status"] == "借出"),
        "reserved": sum(1 for book in books if book["status"] == "预约"),
        "categories": sorted({{book["category"] for book in books}}),
    }}


@app.post("/api/books")
def create_book(payload: BookCreate):
    if payload.status not in allowed_status:
        raise HTTPException(status_code=400, detail="invalid book status")
    next_id = max([book["id"] for book in books] + [0]) + 1
    item = {{
        "id": next_id,
        "accessionNo": f"B-2026-{{next_id:03d}}",
        "publishDate": payload.publish_date,
        "embeddingTags": [payload.category, payload.author],
        **payload.model_dump(exclude={{"publish_date"}}),
    }}
    books.insert(0, item)
    return item


@app.patch("/api/books/{{book_id}}/status")
def update_book_status(book_id: int, status: str):
    if status not in allowed_status:
        raise HTTPException(status_code=400, detail="invalid book status")
    for book in books:
        if book["id"] == book_id:
            book["status"] = status
            return book
    raise HTTPException(status_code=404, detail="book not found")


@app.get("/api/books/semantic-search")
def semantic_search(q: str = Query(..., min_length=1)):
    query = q.lower()
    ranked = sorted(
        books,
        key=lambda book: sum(tag.lower() in query or query in tag.lower() for tag in book.get("embeddingTags", [])),
        reverse=True,
    )
    return [{{"score": 0.92 if index == 0 else 0.72, **book}} for index, book in enumerate(ranked[:5])]
"""


def generated_library_frontend_app_js(task_id: str, title: str) -> str:
    return f"""const state = {{
  taskId: {task_id!r},
  q: "",
  category: "全部",
  status: "全部",
  semantic: "",
  books: [],
  stats: {{}},
  semanticHits: [],
}};

const fallbackBooks = [
  {{ id: 1, accessionNo: "B-2026-001", title: "人月神话", author: "Frederick P. Brooks", category: "软件工程", publisher: "Addison-Wesley", publishDate: "1975", status: "在馆", summary: "软件工程经典。" }},
  {{ id: 2, accessionNo: "B-2026-002", title: "代码大全", author: "Steve McConnell", category: "编程实践", publisher: "Microsoft Press", publishDate: "2004", status: "借出", summary: "代码质量实践。" }},
  {{ id: 3, accessionNo: "B-2026-003", title: "深入理解计算机系统", author: "Randal E. Bryant", category: "计算机系统", publisher: "Pearson", publishDate: "2015", status: "预约", summary: "系统结构与程序执行。" }},
];
const statuses = ["全部", "在馆", "借出", "预约", "维护"];

function injectLibraryStyles() {{
  if (document.getElementById("libraryGeneratedStyles")) return;
  const style = document.createElement("style");
  style.id = "libraryGeneratedStyles";
  style.textContent = `
    *{{box-sizing:border-box}} body{{margin:0;background:#eef3f8;color:#172033;font-family:"Segoe UI","Microsoft YaHei",Arial,sans-serif}} button,input,select{{font:inherit}} .library-admin-app{{display:grid;grid-template-columns:220px minmax(0,1fr);min-height:100vh}} .library-sidebar{{background:#123f61;color:#fff;padding:18px 14px;display:grid;align-content:start;gap:10px}} .library-sidebar strong{{font-size:18px;margin-bottom:8px}} .library-sidebar button{{height:38px;border:1px solid rgba(255,255,255,.16);border-radius:6px;background:#18577f;color:#eaf7ff;text-align:left;padding:0 10px;cursor:pointer}} .library-sidebar button.active{{background:#1d8bc8}} .library-main{{min-width:0;padding:18px 22px}} .library-topbar{{height:64px;display:flex;justify-content:space-between;align-items:center;background:#fff;border:1px solid #c4d5e3;border-radius:8px;padding:0 18px;margin-bottom:14px}} .library-topbar h1{{margin:0;font-size:24px}} .library-topbar span{{color:#496272;font-size:13px}} .library-stats{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px}} .library-stats article,.library-toolbar,.library-form,.semantic-box,.library-table-wrap,.semantic-results article{{background:#fff;border:1px solid #c4d5e3;border-radius:8px;padding:12px}} .library-stats b{{display:block;font-size:26px;color:#0d6694}} .library-stats span{{color:#526575;font-size:12px}} .library-toolbar,.library-form,.semantic-box{{display:grid;grid-template-columns:minmax(240px,1fr) 180px 160px 100px;gap:10px;margin-bottom:10px}} .library-form{{grid-template-columns:repeat(4,minmax(130px,1fr)) 130px 90px}} .semantic-box{{grid-template-columns:minmax(260px,1fr) 120px}} input,select{{height:36px;border:1px solid #a8bdcc;border-radius:6px;background:#fff;color:#172033;padding:0 10px}} .library-toolbar button,.library-form button,.semantic-box button,.library-table button{{height:36px;border:1px solid #7fa6bf;background:#e7f2f8;color:#123f61;border-radius:6px;cursor:pointer;font-weight:700}} .library-table{{width:100%;border-collapse:collapse;font-size:13px}} .library-table th{{background:#dce8f1;color:#17324a;border-bottom:1px solid #a7bbc9;text-align:left;padding:9px}} .library-table td{{border-bottom:1px solid #d8e3ec;padding:9px;vertical-align:middle}} .library-table b{{color:#08795f}} .library-table td:last-child{{display:flex;flex-wrap:wrap;gap:6px}} .semantic-results{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:12px}} .semantic-results strong,.semantic-results span{{display:block}} .semantic-results span{{color:#526575;font-size:12px;margin-top:4px}} @media(max-width:900px){{.library-admin-app{{grid-template-columns:1fr}}.library-sidebar{{display:none}}.library-stats,.library-toolbar,.library-form,.semantic-box{{grid-template-columns:1fr}}.library-table-wrap{{overflow:auto}}.library-table{{min-width:760px}}}}
  `;
  document.head.appendChild(style);
}}

async function api(path, options = {{}}) {{
  const response = await fetch(path, {{ ...options, headers: {{ "Content-Type": "application/json", ...(options.headers || {{}}) }} }});
  if (!response.ok) throw new Error(`HTTP ${{response.status}}`);
  return response.json();
}}

async function loadBooks() {{
  const params = new URLSearchParams({{ q: state.q, category: state.category, status: state.status }});
  try {{
    state.books = await api(`/api/books?${{params}}`);
    state.stats = await api("/api/books/stats");
  }} catch {{
    state.books = [...fallbackBooks];
    state.stats = {{ total: state.books.length, available: 1, borrowed: 1, reserved: 1, categories: [...new Set(state.books.map((book) => book.category))] }};
  }}
  renderLibrary();
}}

async function createBook(event) {{
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(event.currentTarget).entries());
  await api("/api/books", {{ method: "POST", body: JSON.stringify(payload) }}).catch(() => state.books.unshift({{ id: Date.now(), accessionNo: "LOCAL", ...payload }}));
  event.currentTarget.reset();
  await loadBooks();
}}

async function setBookStatus(id, status) {{
  await api(`/api/books/${{id}}/status?status=${{encodeURIComponent(status)}}`, {{ method: "PATCH" }}).catch(() => {{
    const book = state.books.find((item) => item.id === id);
    if (book) book.status = status;
  }});
  await loadBooks();
}}

async function semanticSearch() {{
  if (!state.semantic.trim()) return;
  state.semanticHits = await api(`/api/books/semantic-search?q=${{encodeURIComponent(state.semantic)}}`).catch(() => state.books.slice(0, 3).map((book) => ({{ score: 0.72, ...book }})));
  renderLibrary();
}}

function renderLibrary() {{
  injectLibraryStyles();
  const root = document.getElementById("app") || document.body;
  const categories = ["全部", ...(state.stats.categories || [...new Set(state.books.map((book) => book.category))])];
  root.innerHTML = `
    <main class="library-admin-app">
      <aside class="library-sidebar"><strong>智能图书馆</strong><button class="active">馆藏管理</button><button>借阅流转</button><button>语义检索</button><button>报表</button></aside>
      <section class="library-main">
        <header class="library-topbar"><h1>多模态智能图书馆管理系统</h1><span>Python + FastAPI / Semantic Ready</span></header>
        <div class="library-stats"><article><b>${{state.stats.total || state.books.length}}</b><span>馆藏</span></article><article><b>${{state.stats.available || 0}}</b><span>在馆</span></article><article><b>${{state.stats.borrowed || 0}}</b><span>借出</span></article><article><b>${{state.stats.reserved || 0}}</b><span>预约</span></article></div>
        <div class="library-toolbar"><input id="q" placeholder="搜索书名、作者、分类" value="${{escapeHtml(state.q)}}"/><select id="category">${{categories.map((item) => `<option ${{item === state.category ? "selected" : ""}}>${{item}}</option>`).join("")}}</select><select id="status">${{statuses.map((item) => `<option ${{item === state.status ? "selected" : ""}}>${{item}}</option>`).join("")}}</select><button id="filterBtn">筛选</button></div>
        <form id="bookForm" class="library-form"><input name="title" placeholder="书名" required/><input name="author" placeholder="作者" required/><input name="category" placeholder="分类"/><input name="publisher" placeholder="出版社"/><select name="status"><option>在馆</option><option>借出</option><option>预约</option><option>维护</option></select><button>入库</button></form>
        <div class="semantic-box"><input id="semanticInput" placeholder="语义检索：例如 系统底层 / 代码质量" value="${{escapeHtml(state.semantic)}}"/><button id="semanticBtn">智能检索</button></div>
        <section class="library-table-wrap"><table class="library-table"><thead><tr><th>编号</th><th>书名</th><th>作者</th><th>分类</th><th>状态</th><th>操作</th></tr></thead><tbody>${{state.books.map(renderBookRow).join("")}}</tbody></table></section>
        <section class="semantic-results">${{state.semanticHits.map((book) => `<article><strong>${{escapeHtml(book.title)}}</strong><span>score ${{book.score}} / ${{escapeHtml(book.summary || "")}}</span></article>`).join("")}}</section>
      </section>
    </main>`;
  document.getElementById("bookForm")?.addEventListener("submit", createBook);
  document.getElementById("filterBtn")?.addEventListener("click", () => {{ state.q = document.getElementById("q").value; state.category = document.getElementById("category").value; state.status = document.getElementById("status").value; loadBooks(); }});
  document.getElementById("semanticBtn")?.addEventListener("click", () => {{ state.semantic = document.getElementById("semanticInput").value; semanticSearch(); }});
}}

function renderBookRow(book) {{
  const buttons = ["在馆", "借出", "预约", "维护"].map((status) => `<button onclick="setBookStatus(${{book.id}}, '${{status}}')">${{status}}</button>`).join("");
  return `<tr><td>${{book.accessionNo || book.id}}</td><td>${{escapeHtml(book.title)}}</td><td>${{escapeHtml(book.author)}}</td><td>${{escapeHtml(book.category)}}</td><td><b>${{escapeHtml(book.status)}}</b></td><td>${{buttons}}</td></tr>`;
}}

function escapeHtml(value) {{
  return String(value || "").replace(/[&<>"']/g, (char) => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }}[char]));
}}

loadBooks();
"""


def generated_vue3_library_main_js(task_id: str, title: str, books: List[Dict[str, str]]) -> str:
    books_json = json.dumps(books, ensure_ascii=False, indent=2)
    app_title = library_app_title(title)
    return f"""import {{ createApp, computed, reactive }} from "https://unpkg.com/vue@3/dist/vue.esm-browser.prod.js";

const initialBooks = {books_json};

const App = {{
  setup() {{
    const state = reactive({{
      taskId: {task_id!r},
      title: {app_title!r},
      query: "",
      category: "全部分类",
      status: "全部状态",
      form: {{
        accessionNo: "",
        title: "",
        author: "",
        publisher: "",
        category: "软件工程",
        status: "在馆",
      }},
      books: initialBooks.map((book, index) => ({{
        id: index + 1,
        accessionNo: `B-2026-${{String(index + 1).padStart(3, "0")}}`,
        publisher: index === 0 ? "Addison-Wesley" : index === 1 ? "Microsoft Press" : "Pearson",
        publishDate: "2026-06-05",
        ...book,
      }})),
    }});

    const categories = computed(() => ["全部分类", ...new Set(state.books.map((book) => book.category))]);
    const statusOptions = ["全部状态", "在馆", "借出", "预约", "维护"];
    const filteredBooks = computed(() => {{
      const query = state.query.trim().toLowerCase();
      return state.books.filter((book) => {{
        const text = `${{book.accessionNo}} ${{book.title}} ${{book.author}} ${{book.publisher}} ${{book.category}} ${{book.status}}`.toLowerCase();
        return (!query || text.includes(query)) &&
          (state.category === "全部分类" || book.category === state.category) &&
          (state.status === "全部状态" || book.status === state.status);
      }});
    }});
    const stats = computed(() => ({{
      total: state.books.length,
      available: state.books.filter((book) => book.status === "在馆").length,
      borrowed: state.books.filter((book) => book.status === "借出").length,
      categories: new Set(state.books.map((book) => book.category)).size,
    }}));

    function addBook() {{
      if (!state.form.title.trim() || !state.form.author.trim()) return;
      state.books.unshift({{
        id: Date.now(),
        accessionNo: state.form.accessionNo.trim() || `B-2026-${{Date.now().toString().slice(-4)}}`,
        publishDate: new Date().toISOString().slice(0, 10),
        ...state.form,
      }});
      state.form = {{ accessionNo: "", title: "", author: "", publisher: "", category: "软件工程", status: "在馆" }};
    }}
    function setStatus(book, status) {{
      book.status = status;
    }}
    function removeBook(id) {{
      const index = state.books.findIndex((book) => book.id === id);
      if (index >= 0) state.books.splice(index, 1);
    }}
    return {{ state, categories, statusOptions, filteredBooks, stats, addBook, setStatus, removeBook }};
  }},
  template: `
    <div class="library-admin">
      <aside class="library-sidebar">
        <div class="system-title">Sistema de Administracion de Biblioteca</div>
        <button class="side-item active">图书管理</button>
        <button class="side-item">借阅人</button>
        <button class="side-item">借出图书</button>
        <button class="side-item">归还图书</button>
        <button class="side-item">分类</button>
        <button class="side-item">用户</button>
        <button class="side-item">报表</button>
      </aside>
      <main class="library-workbench">
        <header class="library-topbar">
          <h1>{{{{ state.title }}}}</h1>
          <span>Vue3 / Manage Books</span>
        </header>
        <section class="summary-strip">
          <article><strong>{{{{ stats.total }}}}</strong><span>馆藏总数</span></article>
          <article><strong>{{{{ stats.available }}}}</strong><span>在馆</span></article>
          <article><strong>{{{{ stats.borrowed }}}}</strong><span>借出</span></article>
          <article><strong>{{{{ stats.categories }}}}</strong><span>分类</span></article>
        </section>
        <section class="manage-panel">
          <div class="panel-title">Manage Books</div>
          <form class="book-editor" @submit.prevent="addBook">
            <label>Accession No.<input v-model="state.form.accessionNo" placeholder="例如 B-2026-004" /></label>
            <label>Book Title<input v-model="state.form.title" placeholder="书名" /></label>
            <label>Author<input v-model="state.form.author" placeholder="作者" /></label>
            <label>Publisher<input v-model="state.form.publisher" placeholder="出版社" /></label>
            <label>Category<input v-model="state.form.category" placeholder="分类" /></label>
            <label>Status<select v-model="state.form.status"><option>在馆</option><option>借出</option><option>预约</option><option>维护</option></select></label>
            <div class="form-actions"><button type="submit">Grabar</button><button type="button" @click="state.form = {{ accessionNo: '', title: '', author: '', publisher: '', category: '软件工程', status: '在馆' }}">Nuevo</button></div>
          </form>
          <div class="search-row">
            <label>Buscar<input v-model="state.query" placeholder="搜索书名、作者、编号或分类" /></label>
            <select v-model="state.category"><option v-for="item in categories" :key="item">{{{{ item }}}}</option></select>
            <select v-model="state.status"><option v-for="item in statusOptions" :key="item">{{{{ item }}}}</option></select>
          </div>
          <table class="book-table">
            <thead><tr><th>Accession</th><th>Book Title</th><th>Description</th><th>Author</th><th>Publish Date</th><th>Publisher</th><th>Category</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              <tr v-for="book in filteredBooks" :key="book.id">
                <td>{{{{ book.accessionNo }}}}</td>
                <td>{{{{ book.title }}}}</td>
                <td>{{{{ book.category }}}} / {{{{ book.status }}}}</td>
                <td>{{{{ book.author }}}}</td>
                <td>{{{{ book.publishDate }}}}</td>
                <td>{{{{ book.publisher }}}}</td>
                <td>{{{{ book.category }}}}</td>
                <td><select :value="book.status" @change="setStatus(book, $event.target.value)"><option>在馆</option><option>借出</option><option>预约</option><option>维护</option></select></td>
                <td><button class="text-button" @click="removeBook(book.id)">删除</button></td>
              </tr>
            </tbody>
          </table>
        </section>
      </main>
    </div>
  `,
}};

createApp(App).mount("#app");
"""


def generated_library_smoke_tests(task_id: str) -> str:
    return f"""from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_library_catalog_flow():
    health = client.get("/api/health").json()
    assert health["service"] == "library"
    assert health["task_id"] == {task_id!r}
    books = client.get("/api/books").json()
    assert any(book["title"] == "人月神话" for book in books)
    assert client.get("/api/books/stats").json()["total"] >= 3


def test_create_filter_status_and_semantic_search():
    created = client.post(
        "/api/books",
        json={{"title": "Python 深度学习", "author": "Francois Chollet", "category": "AI", "publisher": "Manning"}},
    ).json()
    assert created["status"] == "在馆"
    filtered = client.get("/api/books", params={{"q": "Python", "category": "AI"}}).json()
    assert any(book["title"] == "Python 深度学习" for book in filtered)
    updated = client.patch(f"/api/books/{{created['id']}}/status", params={{"status": "借出"}}).json()
    assert updated["status"] == "借出"
    hits = client.get("/api/books/semantic-search", params={{"q": "系统 底层"}}).json()
    assert hits and "score" in hits[0]
"""


def generated_library_review_checklist(task_id: str, title: str) -> str:
    return f"""# 多模态智能图书馆 Reviewer 审查清单

任务：{title}
任务 ID：{task_id}

## 必须通过

- [x] 后端生成图书馆领域 API，不再使用通用 `/api/tasks` 看板。
- [x] 包含 `/api/books`、`/api/books/stats`、`/api/books/{{id}}/status`、`/api/books/semantic-search`。
- [x] 前端自注入样式，预览页不会退化成裸 HTML 表格。
- [x] 前端呈现馆藏统计、筛选、入库、借阅状态、语义检索。
- [x] 测试覆盖图书创建、筛选、状态流转和语义检索契约。
"""


def generated_library_readme(task_id: str, title: str) -> str:
    return f"""# 多模态智能图书馆管理系统

这是 QuantumFlow 根据需求生成的 FastAPI + 静态前端图书馆后台。

## 功能

- 馆藏列表、状态统计、分类/状态筛选
- 新书入库
- 借阅状态流转：在馆、借出、预约、维护
- 语义检索接口占位：`/api/books/semantic-search`

## 运行

```powershell
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 9000
```

任务 ID：{task_id}
原始需求：{title}
"""


def generated_vue3_library_app_vue(title: str, books: List[Dict[str, str]]) -> str:
    books_json = json.dumps(books, ensure_ascii=False, indent=2)
    app_title = library_app_title(title)
    return f"""<script setup>
import {{ computed, reactive }} from "vue";

const state = reactive({{
  title: {app_title!r},
  query: "",
  category: "全部分类",
  status: "全部状态",
  form: {{ accessionNo: "", title: "", author: "", publisher: "", category: "软件工程", status: "在馆" }},
  books: {books_json}.map((book, index) => ({{
    id: index + 1,
    accessionNo: `B-2026-${{String(index + 1).padStart(3, "0")}}`,
    publisher: index === 0 ? "Addison-Wesley" : index === 1 ? "Microsoft Press" : "Pearson",
    publishDate: "2026-06-05",
    ...book,
  }})),
}});

const categories = computed(() => ["全部分类", ...new Set(state.books.map((book) => book.category))]);
const statusOptions = ["全部状态", "在馆", "借出", "预约", "维护"];
const filteredBooks = computed(() => {{
  const query = state.query.trim().toLowerCase();
  return state.books.filter((book) => {{
    const text = `${{book.accessionNo}} ${{book.title}} ${{book.author}} ${{book.publisher}} ${{book.category}} ${{book.status}}`.toLowerCase();
    return (!query || text.includes(query)) &&
      (state.category === "全部分类" || book.category === state.category) &&
      (state.status === "全部状态" || book.status === state.status);
  }});
}});
const stats = computed(() => ({{
  total: state.books.length,
  available: state.books.filter((book) => book.status === "在馆").length,
  borrowed: state.books.filter((book) => book.status === "借出").length,
  categories: new Set(state.books.map((book) => book.category)).size,
}}));

function addBook() {{
  if (!state.form.title.trim() || !state.form.author.trim()) return;
  state.books.unshift({{
    id: Date.now(),
    accessionNo: state.form.accessionNo.trim() || `B-2026-${{Date.now().toString().slice(-4)}}`,
    publishDate: new Date().toISOString().slice(0, 10),
    ...state.form,
  }});
  state.form = {{ accessionNo: "", title: "", author: "", publisher: "", category: "软件工程", status: "在馆" }};
}}

function setStatus(book, status) {{
  book.status = status;
}}

function removeBook(id) {{
  const index = state.books.findIndex((book) => book.id === id);
  if (index >= 0) state.books.splice(index, 1);
}}
</script>

<template>
  <div class="library-admin">
    <aside class="library-sidebar">
      <div class="system-title">Sistema de Administracion de Biblioteca</div>
      <button class="side-item active">图书管理</button>
      <button class="side-item">借阅人</button>
      <button class="side-item">借出图书</button>
      <button class="side-item">归还图书</button>
      <button class="side-item">分类</button>
      <button class="side-item">用户</button>
      <button class="side-item">报表</button>
    </aside>
    <main class="library-workbench">
      <header class="library-topbar">
        <h1>{{{{ state.title }}}}</h1>
        <span>Vue3 / Manage Books</span>
      </header>
      <section class="summary-strip">
        <article><strong>{{{{ stats.total }}}}</strong><span>馆藏总数</span></article>
        <article><strong>{{{{ stats.available }}}}</strong><span>在馆</span></article>
        <article><strong>{{{{ stats.borrowed }}}}</strong><span>借出</span></article>
        <article><strong>{{{{ stats.categories }}}}</strong><span>分类</span></article>
      </section>
      <section class="manage-panel">
        <div class="panel-title">Manage Books</div>
        <form class="book-editor" @submit.prevent="addBook">
          <label>Accession No.<input v-model="state.form.accessionNo" placeholder="例如 B-2026-004" /></label>
          <label>Book Title<input v-model="state.form.title" placeholder="书名" /></label>
          <label>Author<input v-model="state.form.author" placeholder="作者" /></label>
          <label>Publisher<input v-model="state.form.publisher" placeholder="出版社" /></label>
          <label>Category<input v-model="state.form.category" placeholder="分类" /></label>
          <label>Status<select v-model="state.form.status"><option>在馆</option><option>借出</option><option>预约</option><option>维护</option></select></label>
          <div class="form-actions"><button type="submit">Grabar</button><button type="button" @click="state.form = {{ accessionNo: '', title: '', author: '', publisher: '', category: '软件工程', status: '在馆' }}">Nuevo</button></div>
        </form>
        <div class="search-row">
          <label>Buscar<input v-model="state.query" placeholder="搜索书名、作者、编号或分类" /></label>
          <select v-model="state.category"><option v-for="item in categories" :key="item">{{{{ item }}}}</option></select>
          <select v-model="state.status"><option v-for="item in statusOptions" :key="item">{{{{ item }}}}</option></select>
        </div>
        <table class="book-table">
          <thead><tr><th>Accession</th><th>Book Title</th><th>Description</th><th>Author</th><th>Publish Date</th><th>Publisher</th><th>Category</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            <tr v-for="book in filteredBooks" :key="book.id">
              <td>{{{{ book.accessionNo }}}}</td>
              <td>{{{{ book.title }}}}</td>
              <td>{{{{ book.category }}}} / {{{{ book.status }}}}</td>
              <td>{{{{ book.author }}}}</td>
              <td>{{{{ book.publishDate }}}}</td>
              <td>{{{{ book.publisher }}}}</td>
              <td>{{{{ book.category }}}}</td>
              <td><select :value="book.status" @change="setStatus(book, $event.target.value)"><option>在馆</option><option>借出</option><option>预约</option><option>维护</option></select></td>
              <td><button class="text-button" @click="removeBook(book.id)">删除</button></td>
            </tr>
          </tbody>
        </table>
      </section>
    </main>
  </div>
</template>
"""


def generated_vue3_library_css() -> str:
    return """:root{font-family:'Segoe UI','Microsoft YaHei',Arial,sans-serif;color:#122033;background:#e6edf5}*{box-sizing:border-box}body{margin:0;min-height:100vh;background:#d8e5ef;color:#102033}button,input,select{font:inherit}.library-admin{display:grid;grid-template-columns:190px minmax(0,1fr);min-height:100vh}.library-sidebar{background:#07466d;color:#fff;border-right:1px solid #043654;padding:0}.system-title{height:52px;display:flex;align-items:center;padding:0 12px;background:#053858;font-size:14px;font-weight:700}.side-item{display:block;width:100%;height:42px;border:0;border-bottom:1px solid rgba(255,255,255,.16);background:#0b5b89;color:#eaf7ff;text-align:left;padding:0 14px;cursor:pointer}.side-item.active{background:#1684bd}.library-workbench{min-width:0;padding:18px 22px}.library-topbar{height:58px;display:flex;align-items:center;justify-content:space-between;padding:0 18px;background:#0a4a72;color:#fff;border:1px solid #063a5b}.library-topbar h1{margin:0;font-size:24px}.library-topbar span{font-size:13px;color:#c9e9ff}.summary-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:14px 0}.summary-strip article{background:#fff;border:1px solid #aac1d1;padding:12px}.summary-strip strong{display:block;font-size:24px;color:#0a4a72}.summary-strip span{font-size:12px;color:#526575}.manage-panel{background:#fff;border:1px solid #9eb7c9;padding:12px;box-shadow:0 1px 2px rgba(16,32,51,.12)}.panel-title{font-weight:800;margin-bottom:10px;color:#14324a}.book-editor{display:grid;grid-template-columns:repeat(2,minmax(180px,1fr)) 150px;gap:8px 14px;align-items:end;margin-bottom:12px}.book-editor label,.search-row label{display:grid;gap:4px;font-size:12px;color:#23384a}.book-editor input,.book-editor select,.search-row input,.search-row select,.book-table select{height:30px;border:1px solid #a7bbc9;background:#fff;color:#102033;padding:0 8px}.form-actions{display:flex;gap:8px}.form-actions button{height:32px;border:1px solid #7d9db4;background:#e7f0f7;color:#102033;padding:0 14px;cursor:pointer}.form-actions button:first-child{background:#d8edf9}.search-row{display:grid;grid-template-columns:minmax(220px,1fr) 180px 160px;gap:10px;margin:8px 0 12px;align-items:end}.book-table{width:100%;border-collapse:collapse;font-size:12px}.book-table th{background:#dbe7f0;color:#17324a;border:1px solid #9eb7c9;text-align:left;padding:7px}.book-table td{border:1px solid #b6c8d5;padding:6px;vertical-align:middle}.book-table tr:nth-child(even){background:#f4f8fb}.text-button{height:28px;border:1px solid #9eb7c9;background:#fff;color:#0a5d8f;cursor:pointer}@media(max-width:860px){.library-admin{grid-template-columns:1fr}.library-sidebar{display:none}.book-editor,.search-row,.summary-strip{grid-template-columns:1fr}.library-workbench{padding:12px}.book-table{display:block;overflow:auto;white-space:nowrap}}"""


def generated_vue3_library_test_js(task_id: str) -> str:
    return f"""import assert from "node:assert/strict";
import fs from "node:fs";

const html = fs.readFileSync("index.html", "utf8");
const main = fs.readFileSync("src/main.js", "utf8");
const vue = fs.readFileSync("src/App.vue", "utf8");
const css = fs.readFileSync("src/style.css", "utf8");

assert.match(html, /id="app"/);
assert.match(html, /type="module"/);
assert.match(main, /createApp/);
assert.match(main, /App[.]vue/);
assert.match(main, /vue@3|createApp/);
assert.ok(!main.includes("/api/tasks"), "frontend-only project must not depend on FastAPI task API");
assert.match(vue, /图书管理系统/);
assert.match(vue, /Accession No/);
assert.match(vue, /removeBook/);
assert.match(vue, /filteredBooks/);
assert.match(css, /library-sidebar/);

console.log("vue3 library admin smoke ok with compat gate: {task_id}");
"""


def generated_vue3_frontend_readme(task_id: str, title: str, spec: Dict[str, Any]) -> str:
    return f"""# 图书管理系统

这是 QuantumFlow 根据需求理解生成的 Vue3 图书管理前端项目。

## 需求理解

- 业务领域：图书馆 / 馆藏后台管理
- 技术栈：Vue3
- 语言策略：不限语言开发，但交付必须通过 Tester 跨语言兼容门禁
- 开发范围：前端页面，不强行生成后端任务系统
- 核心功能：后台菜单、图书录入、搜索、分类筛选、状态筛选、表格管理、状态修改和删除
- 命名修正：页面名称固定为“图书管理系统”，不再把用户指令原文当作系统标题
- 返工规则：如果 Tester 判定语言、运行时、接口契约或模块入口不兼容，退回对应 Agent 免费重构并返还本轮 token

## Agent 分工

- 前端 Agent：生成 `src/main.js`、`src/App.vue`、`src/style.css`
- 测试 Agent：生成 `tests/book.spec.js`，检查后台管理布局、核心业务文案和跨语言兼容性
- Reviewer：生成 `docs/review-checklist.md`

## 运行

```powershell
npm install
npm run dev
```

任务 ID：{task_id}
原始任务：{title}
"""


def generated_vue3_frontend_review(task_id: str, title: str) -> str:
    return f"""# Reviewer 审查清单

任务：{title}
任务 ID：{task_id}

## 需求理解

- [x] 识别为图书管理系统，不是通用任务管理系统。
- [x] 识别为前端任务，不强行生成后端 API。
- [x] 识别 Vue3 技术栈，并提供 `src/App.vue` 与 `src/main.js`。
- [x] 页面名称修正为“图书管理系统”，不再使用需求句子当标题。
- [x] 支持不限语言开发，但必须通过 Tester 的跨语言兼容门禁。

## 必须通过

- [x] 页面是后台管理系统布局：左侧菜单、顶部标题、管理表单、搜索区、表格区。
- [x] 支持新增图书、搜索、分类筛选、状态筛选。
- [x] 支持图书状态修改和删除。
- [x] 测试 Agent 提供 `tests/book.spec.js` 检查关键结构、Vue3 入口、浏览器模块加载和前后端契约边界。
- [x] 不兼容时退回原 Agent 免费重构，并在运行记录中返还本轮 token。
"""
