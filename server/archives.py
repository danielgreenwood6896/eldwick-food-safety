"""Immutable private PDF inspection archives."""

import hashlib
import json
import os
from pathlib import Path

from flask import Blueprint, g, jsonify, request, send_file

from .core import audit, auth, can_area, db, dump, fail, now, uid


archives = Blueprint("archives", __name__)


def archive_directory():
    configured = os.environ.get("FOOD_HUB_ARCHIVE_DIR")
    if configured:
        path = Path(configured).resolve()
    else:
        path = Path(g.app_db).resolve().parent / "inspection-archives"
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def pdf_escape(text):
    return str(text).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def record_pdf_line(row, conn=None):
    payload = json.loads(row["data"])
    data = payload if isinstance(payload, dict) else {}
    activity = row["activity"]
    if activity == "temperature":
        equipment = data.get("equipment_name_at_reading")
        if not equipment and data.get("equipment_id") and conn is not None:
            item = conn.execute("SELECT name FROM equipment WHERE id=?", (data['equipment_id'],)).fetchone()
            equipment = item['name'] if item else data.get("equipment_id")
        equipment = equipment or "Equipment"
        limits = data.get("limits_at_reading") or {}
        limit_text = f"limits {limits.get('min_c', 'none')} to {limits.get('max_c', 'none')} C"
        exception = data.get("exception") or {}
        detail = f"{equipment} | temperature {data.get('temperature_c')} C | {limit_text}"
        if exception:
            detail += f" | problem: {exception.get('problem')} | affected: {exception.get('affected')} | follow-up: {exception.get('follow_up')} ({exception.get('follow_up_status')})"
    elif activity in ("opening", "closing"):
        detail = " | ".join(
            f"{question_id}: {answer.get('answer', 'No answer')}"
            for question_id, answer in (data.get("answers") or {}).items()
        )
    else:
        detail = json.dumps(data, ensure_ascii=False)
    return (
        f"{activity} | {row['submitted_at']} | {row['display_name']} | "
        f"{'satisfactory' if row['passed'] else 'problem'} | "
        f"corrective action: {row['corrective_action'] or 'none'} | {detail}"
    )


def make_pdf(title, body_lines):
    lines = ["SFBB-aligned digital document - not an official FSA-issued document", title]
    lines.extend(str(line) for line in body_lines)
    lines = [line[:180] for line in lines]
    stream = "BT\n/F1 10 Tf\n50 790 Td\n"
    for index, line in enumerate(lines):
        if index:
            stream += "0 -14 Td\n"
        stream += f"({pdf_escape(line)}) Tj\n"
    stream += "ET\n"
    encoded = stream.encode("latin-1", "replace")
    objects = [
        "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        "2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        "3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        "4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(encoded)} >>\nstream\n".encode("latin-1") + encoded + b"\nendstream\nendobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        if isinstance(obj, bytes):
            pdf.extend(obj)
        else:
            pdf.extend(obj.encode("latin-1"))
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def archive_allowed(area, g_user):
    conn = db()
    if g_user["role"] == "eho":
        return conn.execute(
            "SELECT 1 FROM user_areas WHERE user_id=? AND area_id=?",
            (g_user["id"], area),
        ).fetchone() is not None
    if g_user["role"] == "admin":
        return True
    return conn.execute(
        "SELECT 1 FROM user_areas WHERE user_id=? AND area_id=?",
        (g_user["id"], area),
    ).fetchone() is not None


@archives.route("/areas/<area>/archives/generate", methods=["POST"])
@archives.route("/areas/<area>/pdf/generate", methods=["POST"])
@auth
def generate_archive(area):
    conn = db()
    if not archive_allowed(area, g.user):
        return fail("Forbidden", 403)
    if g.user["role"] == "eho":
        return fail("EHO access is read-only", 403)
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    document_type = data.get("document_type") or data.get("record_type") or "daily_diary"
    if not isinstance(document_type, str) or len(document_type) > 100:
        return fail("Invalid document type")
    period_start = data.get("period_start") or data.get("from")
    period_end = data.get("period_end") or data.get("to")
    source_record_id = data.get("source_record_id")
    source_version = data.get("source_version")
    ident = uid()
    stamp = now()
    title = f"{document_type.replace('_', ' ').title()} - {area}"
    lines = [
        f"Business: Eldwick Creamery",
        f"Area: {area}",
        f"Date or period: {period_start or 'not specified'} to {period_end or 'not specified'}",
        f"Recorded by/created by: {g.user['display_name']}",
        f"Generated: {stamp}",
        f"Source record: {source_record_id or 'area records'}",
        f"Source version: {source_version or 'current'}",
    ]
    if period_start or period_end:
        from_value = period_start or period_end
        to_value = period_end or period_start
        rows = conn.execute(
            "SELECT * FROM records WHERE area_id=? AND submitted_at>=? AND submitted_at<? ORDER BY submitted_at,id",
            (area, from_value + "T00:00:00.000Z", to_value + "T23:59:59.999Z"),
        ).fetchall()
        lines.append("Record details:")
        for row in rows:
            lines.append(record_pdf_line(row, conn))
    pdf = make_pdf(title, lines)
    directory = archive_directory()
    file_path = directory / f"{ident}.pdf"
    file_path.write_bytes(pdf)
    os.chmod(file_path, 0o600)
    digest = hashlib.sha256(pdf).hexdigest()
    conn.execute("BEGIN IMMEDIATE")
    try:
        corrected_from = data.get("corrected_from")
        version = 1
        if corrected_from:
            previous = conn.execute("SELECT version FROM pdf_archives WHERE id=?", (corrected_from,)).fetchone()
            if previous:
                version = previous["version"] + 1
        conn.execute(
            "INSERT INTO pdf_archives(id,area_id,document_type,title,period_start,period_end,source_record_id,source_version,generated_at,created_by,file_path,sha256,version,corrected_from)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ident, area, document_type, title, period_start, period_end, source_record_id,
             source_version, stamp, g.user["id"], str(file_path), digest, version, corrected_from),
        )
        audit(conn, g.user["id"], "pdf_archive_generated", ident, area,
              {"document_type": document_type, "sha256": digest, "version": version})
        conn.commit()
    except Exception:
        conn.rollback()
        file_path.unlink(missing_ok=True)
        raise
    return jsonify({"id": ident, "generated_at": stamp, "sha256": digest, "version": version}), 201


@archives.get("/archives")
@auth
def list_archives():
    conn = db()
    rows = conn.execute("SELECT * FROM pdf_archives ORDER BY generated_at DESC,id DESC").fetchall()
    allowed = []
    for row in rows:
        if g.user["role"] == "eho":
            permitted = archive_allowed(row["area_id"], g.user)
        elif g.user["role"] == "admin":
            permitted = True
        else:
            permitted = archive_allowed(row["area_id"], g.user)
        if permitted:
            item = dict(row)
            item.pop("file_path", None)
            allowed.append(item)
    return jsonify(allowed)


@archives.get("/archives/<ident>")
@auth
def archive_metadata(ident):
    conn = db()
    row = conn.execute("SELECT * FROM pdf_archives WHERE id=?", (ident,)).fetchone()
    if not row:
        return fail("Not found", 404)
    if not archive_allowed(row["area_id"], g.user):
        return fail("Forbidden", 403)
    item = dict(row)
    item.pop("file_path", None)
    return jsonify(item)


@archives.get("/archives/<ident>/download")
@auth
def archive_download(ident):
    conn = db()
    row = conn.execute("SELECT * FROM pdf_archives WHERE id=?", (ident,)).fetchone()
    if not row:
        return fail("Not found", 404)
    if not archive_allowed(row["area_id"], g.user):
        return fail("Forbidden", 403)
    path = Path(row["file_path"])
    if not path.is_file():
        return fail("Archived PDF is missing", 410)
    return send_file(path, mimetype="application/pdf", as_attachment=True,
                     download_name=f"{ident}.pdf", conditional=False)
