"""用于本机 PDF 操作的 Flask 网页与 API。"""

import io
from pathlib import Path

import pymupdf
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from .page_numbers import NumberingOptions, number_pages, preview_page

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

    return app
