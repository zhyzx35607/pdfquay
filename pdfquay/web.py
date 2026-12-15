"""用于本机 PDF 操作的 Flask 网页与 API。"""

import io
import json
import tempfile
from pathlib import Path

import pymupdf
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from .core import parse_page_ranges, rotate_pdf
from .page_numbers import NumberingOptions, number_pages, preview_page
from .outline_editor import read_outline, write_outline

MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return jsonify(error="文件超过 50 MiB 上传限制。"), 413

    @app.get("/")
    def index():
        return render_template("index.html")

    def uploaded_pdf() -> tuple[bytes, str]:
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            raise ValueError("请先选择一个 PDF 文件。")
        data = uploaded.stream.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("文件超过 50 MiB 上传限制。")
        return data, uploaded.filename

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
            try:
                page_index = int(request.form.get("page", "0"))
            except ValueError as error:
                raise ValueError("预览页码无效。") from error

            if request.form.get("mode") == "rotate":
                try:
                    angle = int(request.form.get("angle", ""))
                except (TypeError, ValueError) as error:
                    raise ValueError("旋转角度仅支持 90、180 或 270 度。") from error
                with pymupdf.open(stream=data, filetype="pdf") as document:
                    if document.needs_pass:
                        raise ValueError("该 PDF 有密码保护，暂不支持处理。")
                    pages = parse_page_ranges(request.form.get("pages", ""), document.page_count)
                    if not 0 <= page_index < document.page_count:
                        raise ValueError("预览页码超出 PDF 页面范围。")
                    if page_index in pages:
                        page = document[page_index]
                        page.set_rotation((page.rotation + angle) % 360)
                    page = document[page_index]
                    scale = 1200 / page.rect.width
                    png = page.get_pixmap(
                        matrix=pymupdf.Matrix(scale, scale), alpha=False
                    ).tobytes("png")
                return app.response_class(png, mimetype="image/png")

            options = options_from_form()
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

    @app.post("/api/rotate")
    def api_rotate():
        try:
            data, original_name = uploaded_pdf()
            try:
                angle = int(request.form.get("angle", ""))
            except (TypeError, ValueError) as error:
                raise ValueError("旋转角度仅支持 90、180 或 270 度。") from error

            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise ValueError("该 PDF 有密码保护，暂不支持处理。")
                pages = parse_page_ranges(request.form.get("pages", ""), document.page_count)

            with tempfile.TemporaryDirectory(prefix="pdfquay-rotate-") as temporary:
                directory = Path(temporary)
                source = directory / "source.pdf"
                output = directory / "rotated.pdf"
                source.write_bytes(data)
                rotate_pdf(source, output, pages, angle)
                result = output.read_bytes()

            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已旋转_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法旋转 PDF，请检查文件并重试。"), 400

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

    return app
