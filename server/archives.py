"""Immutable private PDF inspection archives."""

import hashlib
import json
import os
from pathlib import Path
from textwrap import wrap
from datetime import date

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


def licensing_pdf_line(row):
    payload = json.loads(row['payload'])
    if row['record_type'] == 'age_verification':
        detail = (
            f"Challenge 25 {payload['challenge_outcome']} | ID checked {payload['id_checked']}"
            f" | method {payload.get('verification_method') or 'not recorded'}"
            f" | sale {payload['sale_outcome']} | refusal {payload.get('refusal_reason') or 'none'}"
        )
    else:
        detail = (
            f"{payload['category']} | {payload['description']} | action {payload['action_taken']}"
            f" | management notified {payload['management_notified']}"
            f" | follow-up {payload['follow_up']} ({payload['follow_up_status']})"
        )
    lines = [f"{row['occurred_at']} | {row['employee_name']} | {row['record_type']} | {detail}"]
    lines.extend(
        f"{event['created_at']} | {event['actor_name']} | {event['event_type']} {event['status']} | {event['note']}"
        for event in row['events']
    )
    return ' | '.join(lines)


def creamery_makesheet_lines(conn, batch_id, source_version):
    row = conn.execute(
        'SELECT b.batch_number,v.*,u.display_name AS recorded_by_name,r.name AS recipe_name,'
        'c.name AS cheese_type_name,p.name AS process_name FROM creamery_batches b '
        'JOIN creamery_batch_versions v ON v.batch_id=b.id JOIN users u ON u.id=v.recorded_by '
        'LEFT JOIN cf_recipes r ON r.recipe_id=v.recipe_template_id '
        'LEFT JOIN cf_cheese_types c ON c.cheese_type_id=r.cheese_type_id '
        'LEFT JOIN cf_process_templates p ON p.process_template_id=v.process_template_id '
        'WHERE b.id=? AND v.version=?',
        (batch_id, source_version),
    ).fetchone()
    if not row:
        return None
    record = json.loads(row['record_json'])
    lines = [
        'Completed Creamery makesheet',
        f"Batch number: {row['batch_number']}",
        f"Cheese type: {row['cheese_type_name'] or record['product']}",
        f"Recipe template: {row['recipe_name'] or 'Not selected'} | process: {row['process_name'] or 'Not selected'}",
        f"Recipe/template version: {source_version}",
        f"Correction reason: {row['correction_reason'] or 'Original makesheet version'}",
        f"Production date: {record['make_date']} | status: {record['status']}",
        f"Recorded by: {row['recorded_by_name']} | server timestamp: {row['recorded_at']}",
        f"Responsible cheesemaker: {record['responsible_cheesemaker']}",
        f"Milk source: {record['milk_source']} | milk lot: {record.get('milk_lot') or record['milk_intake_reference']}",
        f"Milk volume: {record['milk_quantity']} {record['milk_unit']} | intake reference: {record['milk_intake_reference']}",
    ]
    treatment = record.get('pasteurisation')
    if treatment:
        lines.append(
            f"Milk treatment: {treatment['treatment']} | actual temperature: {treatment['actual_temperature_c']} C | "
            f"start: {treatment['started_at']} | finish: {treatment['completed_at']} | {treatment['notes']}"
        )
    lines.append('Ingredients and additions:')
    lines.extend(
        f"{item['name']} | actual quantity {item['quantity']} {item['unit']} | lot {item.get('lot_number') or 'not recorded'} | "
        f"added {item['observed_at']} | {item.get('category') or ''}"
        for item in record['additions']
    )
    lines.append('Actual process readings:')
    lines.extend(
        f"{item['label']} | {item['kind']} {item['value']} {item['unit']} | observed {item['observed_at']} | {item.get('note') or ''}"
        for item in record['measurements']
    )
    lines.append('Process stages:')
    for stage in record['processing_stages']:
        step = conn.execute('SELECT title FROM cf_process_steps WHERE step_id=?', (stage['stage_id'],)).fetchone()
        lines.append(
            f"{step['title'] if step else stage['stage_id']} | {stage['status']} | started {stage['started_at']} | "
            f"completed {stage['completed_at']} | {stage['notes']}"
        )
    lines.append('Salting:')
    lines.extend(
        f"{item['method']} | {item['quantity']} {item['unit']} | {item['observed_at']}"
        for item in record['salting']
    )
    result = record.get('yield')
    lines.append(f"Yield: {result['quantity']} {result['unit']}" if result else 'Yield: not recorded')
    lines.append(f"Number of cheeses: {record.get('number_of_cheeses') if record.get('number_of_cheeses') is not None else 'not recorded'}")
    lines.append(f"Batch aging location: {record.get('ageing_location') or 'not recorded'}")
    lines.extend(f"Rind treatment: {item['treatment']} | {item['observed_at']} | {item['notes']}" for item in record.get('rind_treatments', []))
    lines.extend(f"Batch loss: {loss['quantity']} {loss['unit']} | {loss['reason']} | {loss['recorded_at']}" for loss in record.get('batch_losses', []))
    lines.extend(f"Maturation observation: {item['observed_at']} | {item['observation']}" for item in record['maturation_observations'])
    lines.extend(f"Deviation: {item['observed_at']} | {item['description']}" for item in record['deviations'])
    lines.extend(f"Corrective action: {item['recorded_at']} | {item['action']}" for item in record['corrective_actions'])
    lines.extend(f"Manager review: {review['outcome']} | {review['reviewer_name']} | {review['created_at']} | {review['comments']}" for review in conn.execute(
        'SELECT * FROM creamery_batch_reviews WHERE batch_id=? ORDER BY created_at,id', (batch_id,),
    ))
    lines.append(f"Makesheet reference: {record.get('makesheet_reference') or 'not recorded'}")
    return lines


def make_pdf(title, body_lines):
    source_lines = ["SFBB-aligned digital document - not an official FSA-issued document", title]
    source_lines.extend(str(line) for line in body_lines)
    lines = [part for line in source_lines for part in (wrap(line, 92, break_long_words=True, break_on_hyphens=False) or [""])]
    page_lines = [lines[index:index+50] for index in range(0, len(lines), 50)] or [[]]
    objects = [
        "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        f"2 0 obj\n<< /Type /Pages /Kids [{' '.join(f'{4+2*index} 0 R' for index in range(len(page_lines)))}] /Count {len(page_lines)} >>\nendobj\n",
        "3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    for index, page in enumerate(page_lines):
        page_id = 4+2*index
        content_id = page_id+1
        stream = "BT\n/F1 10 Tf\n50 790 Td\n"
        for line_index, line in enumerate(page):
            if line_index:
                stream += "0 -14 Td\n"
            stream += f"({pdf_escape(line)}) Tj\n"
        stream += "ET\n"
        encoded = stream.encode("latin-1", "replace")
        objects.extend([
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n",
            f"{content_id} 0 obj\n<< /Length {len(encoded)} >>\nstream\n".encode("latin-1") + encoded + b"\nendstream\nendobj\n",
        ])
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
    licensing_document = document_type in ("licensing_age_register", "licensing_incident_register")
    makesheet_document = document_type == "creamery_makesheet"
    if licensing_document and area != "bistro-foh":
        return fail("Licensing archives are available only for Bistro Front of House", 404)
    if makesheet_document and area != "creamery":
        return fail("Makesheet archives are available only for the Creamery", 404)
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
    if makesheet_document:
        source_version = data.get('source_version')
        if not isinstance(source_record_id, str) or not isinstance(source_version, int) or isinstance(source_version, bool) or source_version < 1:
            return fail('A batch ID and immutable version are required')
        batch_lines = creamery_makesheet_lines(conn, source_record_id, source_version)
        if batch_lines is None:
            return fail('Makesheet version not found', 404)
        lines.extend(batch_lines)
    elif licensing_document:
        try:
            valid_period = (isinstance(period_start, str) and isinstance(period_end, str)
                            and date.fromisoformat(period_start) <= date.fromisoformat(period_end))
        except ValueError:
            valid_period = False
        if not valid_period:
            return fail("A valid date range is required")
        record_type = "age_verification" if document_type == "licensing_age_register" else "licensing_incident"
        rows = conn.execute(
            "SELECT * FROM licensing_records WHERE area_id=? AND record_type=? AND occurred_at>=? AND occurred_at<=? ORDER BY occurred_at,id",
            ("bistro-foh", record_type, period_start+"T00:00:00.000Z", period_end+"T23:59:59.999Z"),
        ).fetchall()
        lines.append("Licensing register entries:")
        for row in rows:
            events = conn.execute(
                "SELECT actor_name,event_type,status,note,created_at FROM licensing_record_events WHERE record_id=? ORDER BY created_at,id",
                (row["id"],),
            ).fetchall()
            lines.append(licensing_pdf_line({**dict(row), "events": [dict(event) for event in events]}))
    elif period_start or period_end:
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
