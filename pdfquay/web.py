"""用于本机 PDF 操作的 Flask 网页与 API。"""

import io
import json
from pathlib import Path

import pymupdf
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from .duplex_scan import count_pdf_pages, interleave_page_pairs, interleave_pdfs
from .page_numbers import NumberingOptions, number_pages, preview_page
from .outline_editor import read_outline, write_outline

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_REQUEST_BYTES = 2 * MAX_UPLOAD_BYTES + 1024 * 1024


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return jsonify(error="请求超出上传限制；每个 PDF 文件不得超过 50 MiB。"), 413

    @app.get("/")
    def index():
        return render_template("index.html")

    def uploaded_pdf(field: str = "file", side: str = "一个") -> tuple[bytes, str]:
        uploaded = request.files.get(field)
        if uploaded is None or not uploaded.filename:
            raise ValueError(f"请先选择{side} PDF 文件。")
        data = uploaded.stream.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("文件超过 50 MiB 上传限制。")
        return data, uploaded.filename

    def duplex_uploads() -> tuple[bytes, bytes, bool]:
        front_data, front_name = uploaded_pdf("fronts", "正面")
        back_data, _back_name = uploaded_pdf("backs", "背面")
        reverse_value = request.form.get("reverse_back", "false").lower()
        if reverse_value not in {"true", "false"}:
            raise ValueError("背面页序选项无效。")
        return front_data, back_data, reverse_value == "true"

    def options_from_form() -> NumberingOptions:
        try:
            start = int(request.form.get("start", "1"))
            skip = int(request.form.get("skip", "0"))
        except (TypeError, ValueError) as error:
            raise ValueError("起始编号和跳过页数须为整数。") from error
        return NumberingOptions(
            position=request.form.get("position", "center"),
            number_format=request.form.get("format", "number"),
            start=start,
            skip=skip,
        )

    def outline_tree(entries: list[dict]) -> list[dict]:
        roots: list[dict] = []
        current: dict | None = None
        for entry in entries:
            item = {"title": entry["title"], "page": entry["page"], "children": []}
            if entry["level"] == 1 or current is None:
                roots.append(item)
                current = item
            else:
                current["children"].append(item)
        return roots

    def outline_entries(tree: object) -> list[dict]:
        if not isinstance(tree, list):
            raise ValueError("书签目录格式无效。")
        entries: list[dict] = []
        for chapter in tree:
            if not isinstance(chapter, dict):
                raise ValueError("一级书签格式无效。")
            entries.append({"title": chapter.get("title"), "page": chapter.get("page"), "level": 1})
            children = chapter.get("children", [])
            if not isinstance(children, list):
                raise ValueError("二级书签格式无效。")
            for child in children:
                if not isinstance(child, dict):
                    raise ValueError("二级书签格式无效。")
                entries.append({"title": child.get("title"), "page": child.get("page"), "level": 2})
        return entries

    @app.post("/api/info")
    def api_info():
        try:
            data, _name = uploaded_pdf()
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise ValueError("该 PDF 有密码保护，暂不支持处理。")
                return jsonify(pages=document.page_count)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取该 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/preview")
    def api_preview():
        try:
            data, _name = uploaded_pdf()
            options = options_from_form()
            try:
                page_index = int(request.form.get("page", "0"))
            except ValueError as error:
                raise ValueError("预览页码无效。") from error
            png = preview_page(data, options, page_index=page_index, max_width=1200)
            return app.response_class(png, mimetype="image/png")
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法生成预览，请检查 PDF 文件。"), 400

    @app.post("/api/number-pages")
    def api_number_pages():
        try:
            data, original_name = uploaded_pdf()
            result = number_pages(data, options_from_form())
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已编号_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出 PDF，请检查文件并重试。"), 400

    @app.post("/api/outline")
    def api_outline():
        try:
            data, _name = uploaded_pdf()
            return jsonify(outline=outline_tree(read_outline(data)))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取 PDF 书签，请检查文件并重试。"), 400

    @app.post("/api/outline/download")
    def api_outline_download():
        try:
            data, original_name = uploaded_pdf()
            try:
                tree = json.loads(request.form.get("outline", ""))
            except (TypeError, json.JSONDecodeError) as error:
                raise ValueError("书签目录格式无效。") from error
            result = write_outline(data, outline_entries(tree))
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已添加书签_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出带书签的 PDF，请检查文件并重试。"), 400

    @app.post("/api/duplex-scan/info")
    def api_duplex_scan_info():
        try:
            front_data, back_data, _reverse_back = duplex_uploads()
            front_pages = count_pdf_pages(front_data)
            back_pages = count_pdf_pages(back_data)
            try:
                pairs = interleave_page_pairs(front_pages, back_pages)
                reverse_pairs = interleave_page_pairs(
                    front_pages, back_pages, reverse_back=True
                )
            except ValueError as error:
                return jsonify(
                    front_pages=front_pages,
                    back_pages=back_pages,
                    pairs=[],
                    error=str(error),
                )
            return jsonify(
                front_pages=front_pages,
                back_pages=back_pages,
                pairs=pairs,
                reverse_pairs=reverse_pairs,
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取正面或背面 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/duplex-scan/download")
    def api_duplex_scan_download():
        try:
            front_data, back_data, reverse_back = duplex_uploads()
            result = interleave_pdfs(front_data, back_data, reverse_back=reverse_back)
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name="双面扫描整理.pdf",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出双面扫描整理 PDF，请检查文件并重试。"), 400

    return app
