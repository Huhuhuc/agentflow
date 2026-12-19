"""Versioned feedback documents. Retire revisions without rewriting past evidence."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
from pathlib import PureWindowsPath

from defusedxml.ElementTree import fromstring
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent_schemas import SearchNotes
from .agent_tools import terms
from .auth import current_user
from .database import get_db
from .models import FeedbackDocument as Doc, FeedbackLibrary as Library, User
from .policy_index import split_text

router = APIRouter(prefix="/api/v1/agent/libraries", tags=["Feedback knowledge"])
LIMIT = 4 * 1024 * 1024


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")


def editor(user: User = Depends(current_user)):
    if user.role not in {"admin", "staff"}:
        raise HTTPException(403, "需要管理员或员工权限")
    return user


def sections(data, suffix):
    if suffix in {".md", ".txt"}:
        yield "正文", data.decode("utf-8-sig")
    elif suffix == ".docx":
        with ZipFile(BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > LIMIT * 4:
                raise ValueError()
            root = fromstring(archive.read("word/document.xml"))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = ["".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p")]
        yield "正文", "\n".join(paragraphs)
    elif suffix == ".pdf":
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 60:
            raise ValueError()
        for i, page in enumerate(reader.pages, 1):
            yield f"第 {i} 页", page.extract_text()
    else:
        raise HTTPException(415, "仅支持 PDF、DOCX、MD、TXT")


def extract(data, suffix):
    chunks = []
    length = 0
    try:
        for section, text in sections(data, suffix):
            length += len(text)
            if length > 100000:
                raise HTTPException(413, "文档超过 10 万字符")
            if "\x00" in text:
                raise ValueError()
            for c in split_text(text):
                chunks.append({"location": f"{section} · 字符 {c['start']+1}–{c['end']}", "text": c["text"]})
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "解析失败，请检查文件格式、UTF-8 编码或 PDF 页数与加密状态") from None
    if not chunks:
        raise HTTPException(422, "未提取到文字，扫描件请先做 OCR")
    return chunks


def owned(db, user, key, lock=False):
    stmt = select(Library).where(Library.id == key, Library.tenant_id == user.tenant_id, Library.active)
    item = db.scalar(stmt.with_for_update() if lock else stmt)
    if not item:
        raise HTTPException(404, "知识库不存在或已下线")
    return item


def active_docs(key):
    return select(Doc).where(Doc.library_id == key, Doc.active).order_by(Doc.created_at.desc(), Doc.id)


def freeze(db, user, key, version):
    library = owned(db, user, key)
    ids = list(db.scalars(active_docs(key).where(Doc.version == version).with_only_columns(Doc.id)))
    return {"knowledge_base_id": key, "knowledge_name": library.name,
            "knowledge_version": sha256("|".join(ids).encode()).hexdigest(),
            "knowledge": {"library": key, "revisions": ids}}


def search(db, tenant, snapshot, version, query):
    tokens = terms(query)
    if not tokens or not snapshot["revisions"]:
        return []
    stmt = select(Doc.id, Doc.filename, Doc.chunks).join(Library).where(
        Library.tenant_id == tenant, Library.id == snapshot["library"],
        Doc.version == version, Doc.id.in_(snapshot["revisions"]))
    hits = []
    for key, title, chunks in db.execute(stmt):
        for i, c in enumerate(chunks):
            matched = tokens & terms(c["text"])
            if not matched:
                continue
            score = len(matched) + int(query.strip().casefold() in c["text"].casefold())
            hits.append({"id": f"note-{key}-{i}", "title": title, "version": version,
                         "source": f"kb://{key}/{i}", "score": score, **c})
    hits.sort(key=lambda h: (-h["score"], h["id"]))
    results = []
    for hit in hits:
        if hit["score"] < hits[0]["score"] * .6 or len(results) == 3:
            break
        if not any(r["text"] == hit["text"] for r in results):
            results.append(hit)
    return results


@router.get("")
def libraries(db: Session = Depends(get_db), user: User = Depends(current_user)):
    items = db.scalars(select(Library).where(Library.tenant_id == user.tenant_id, Library.active)
                       .order_by(Library.name, Library.id))
    return [{"id": item.id, "name": item.name, "documents": [
        {"id": d.id, "filename": d.filename, "version": d.version, "chunks": d.chunk_count,
         "created_at": d.created_at} for d in db.scalars(active_docs(item.id))]} for item in items]


@router.post("", status_code=201)
def create(payload: Name, db: Session = Depends(get_db), user: User = Depends(editor)):
    item = Library(name=payload.name.strip(), tenant_id=user.tenant_id)
    db.add(item)
    db.commit()
    return {"id": item.id}


@router.patch("/{key}")
def rename(key: str, payload: Name, db: Session = Depends(get_db), user: User = Depends(editor)):
    owned(db, user, key, True).name = payload.name.strip()
    db.commit()
    return {"ok": True}


@router.delete("/{key}")
def archive(key: str, db: Session = Depends(get_db), user: User = Depends(editor)):
    owned(db, user, key, True).active = False
    db.commit()
    return {"ok": True}


@router.post("/{key}/documents", status_code=201)
def upload(key: str, file: UploadFile, version: str = Form(..., max_length=80),
           db: Session = Depends(get_db), user: User = Depends(editor)):
    owned(db, user, key)
    title = PureWindowsPath(file.filename or "").name.strip()
    version = version.strip()
    if not version or not title or len(title) > 180 or "\x00" in title + version:
        raise HTTPException(422, "请检查文件名和版本")
    data = file.file.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise HTTPException(413, "文件超过 4 MiB")
    chunks = extract(data, PureWindowsPath(title).suffix.lower())
    digest = sha256(data).hexdigest()
    owned(db, user, key, True)
    docs = list(db.scalars(active_docs(key).where(Doc.version == version)))
    for d in docs:
        if d.digest == digest:
            raise HTTPException(409, "该版本已收录相同文件")
        if d.filename == title:
            d.active = False
    if sum(d.chunk_count for d in docs if d.active) + len(chunks) > 1200:
        raise HTTPException(413, "该版本超过 1200 个片段，请先下线过期资料")
    item = Doc(library_id=key, version=version, filename=title, digest=digest,
               chunks=chunks, chunk_count=len(chunks))
    db.add(item)
    db.commit()
    return {"id": item.id, "chunks": len(chunks)}


@router.delete("/{key}/documents/{doc_id}")
def retire(key: str, doc_id: str, db: Session = Depends(get_db), user: User = Depends(editor)):
    owned(db, user, key, True)
    item = db.scalar(active_docs(key).where(Doc.id == doc_id))
    if not item:
        raise HTTPException(404, "资料不存在")
    item.active = False
    db.commit()
    return {"ok": True}


@router.post("/{key}/search")
def preview(key: str, payload: SearchNotes, db: Session = Depends(get_db), user: User = Depends(current_user)):
    version = payload.version.strip()
    snapshot = freeze(db, user, key, version)
    return search(db, user.tenant_id, snapshot["knowledge"], version, payload.query)
